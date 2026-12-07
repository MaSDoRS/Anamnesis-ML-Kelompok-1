"""Speech-to-text lokal dengan faster-whisper (Whisper versi CTranslate2).

Audio pasien diproses di komputer sendiri (tidak dikirim ke cloud). Model diunduh
sekali dari HuggingFace saat pertama dijalankan, lalu tersimpan di models/whisper/.

Streaming: browser mengirim potongan PCM 16 kHz. Selama pasien/dokter berbicara,
potongan yang sedang berjalan ditranskripsi ulang (hasil 'sementara', abu-abu);
setelah jeda hening, potongan difinalkan dengan beam search + VAD (hasil 'final').
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
import traceback
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
MEDICAL_PROMPT = ("Percakapan anamnesis dokter dan pasien di puskesmas, Bahasa Indonesia. "
                  "Keluhan: demam, batuk berdahak, pilek, sesak napas, nyeri ulu hati, mual, muntah, diare, "
                  "pusing, sakit kepala, tensi 120/80, suhu 38,5 derajat, alergi obat, paracetamol.")
_HALLUCINATION_RE = re.compile(
    r"(terima kasih (telah|sudah|udah) menonton|jangan lupa (like|subscribe)|subscribe|sampai jumpa di video|"
    r"sub(title)? ?(indo|by)|diterjemahkan oleh|amara\.org|terjemahan oleh|selamat menonton)", re.I)


def _register_nvidia_dlls():
    """Windows: DLL CUDA dari paket pip nvidia-cublas-cu12 / nvidia-cudnn-cu12 ada di
    site-packages/nvidia/*/bin dan tidak otomatis ditemukan. Tambahkan ke jalur pencarian DLL."""
    if os.name != "nt":
        return []
    found = []
    for base in sys.path:
        nv = Path(base) / "nvidia"
        if not nv.is_dir():
            continue
        for bin_dir in nv.glob("*/bin"):
            try:
                os.add_dll_directory(str(bin_dir))
            except (OSError, AttributeError):
                pass
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
            found.append(str(bin_dir))
    return found


class WhisperSTT:
    def __init__(self, model_size: str = "small", device: str = "auto", download_root: Path | None = None,
                 language: str = "id"):
        self.model_size = model_size
        self.requested_device = device
        self.download_root = str(download_root) if download_root else None
        self.language = language
        self.model = None
        self.device = None
        self.compute_type = None
        self.error = None
        self.loading = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ pemuatan
    def load_async(self):
        self.loading = True
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        """Muat model lalu UJI dengan transkripsi singkat (warm-up).

        Di Windows, model sering berhasil dimuat ke GPU tetapi gagal/macet saat dipakai
        (DLL cuBLAS/cuDNN tidak lengkap). Karena itu GPU baru dianggap siap bila warm-up
        lolos; bila gagal atau macet, otomatis pindah ke CPU.
        """
        t0 = time.time()
        dll_dirs = _register_nvidia_dlls()
        if dll_dirs:
            print(f"[STT] DLL NVIDIA dari pip ditemukan: {len(dll_dirs)} folder", flush=True)
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            self.error = "faster-whisper belum terpasang (pip install faster-whisper)"
            self.loading = False
            print("[STT]", self.error, flush=True)
            return
        candidates = []
        if self.requested_device in ("auto", "cuda"):
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count() > 0:
                    candidates.append(("cuda", "float16"))
            except Exception:
                pass
        if self.requested_device != "cuda" or not candidates:
            candidates.append(("cpu", "int8"))
        last_err = None
        for device, compute in candidates:
            try:
                print(f"[STT] memuat Whisper '{self.model_size}' di {device} ({compute}) ... "
                      "(pertama kali: mengunduh model, mohon tunggu)", flush=True)
                model = WhisperModel(self.model_size, device=device, compute_type=compute,
                                     download_root=self.download_root, cpu_threads=self._cpu_threads())
                print(f"[STT] uji coba transkripsi di {device} ...", flush=True)
                self._warmup(model, timeout=120 if device == "cuda" else 300)
                self.model, self.device, self.compute_type = model, device, compute
                self.error = None
                print(f"[STT] siap di {device} dalam {time.time() - t0:.1f} detik", flush=True)
                break
            except Exception as exc:
                last_err = exc
                print(f"[STT] GAGAL di {device}: {exc}", flush=True)
                traceback.print_exc()
        if self.model is None:
            self.error = f"Gagal memuat/menjalankan Whisper: {last_err}"
            print("[STT]", self.error, flush=True)
        self.loading = False

    def _warmup(self, model, timeout: float):
        box = {}

        def run():
            try:
                audio = (0.01 * np.random.default_rng(0).standard_normal(SAMPLE_RATE)).astype(np.float32)
                segs, _ = model.transcribe(audio, language=self.language, beam_size=1, without_timestamps=True)
                list(segs)
                box["ok"] = True
            except Exception as exc:  # diteruskan ke pemanggil
                box["err"] = exc

        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():
            raise TimeoutError(f"uji coba transkripsi macet > {timeout:.0f} detik")
        if "err" in box:
            raise box["err"]

    def _fallback_cpu(self, reason: Exception):
        if self.device == "cpu":
            return False
        print(f"[STT] error di {self.device} ({reason}); pindah ke CPU ...", flush=True)
        from faster_whisper import WhisperModel
        self.model = WhisperModel(self.model_size, device="cpu", compute_type="int8",
                                  download_root=self.download_root, cpu_threads=self._cpu_threads())
        self.device, self.compute_type = "cpu", "int8"
        return True

    @staticmethod
    def _cpu_threads() -> int:
        # default faster-whisper hanya 4 thread; pakai semua core logis (maks 16)
        return max(4, min(os.cpu_count() or 4, 16))

    @property
    def ready(self) -> bool:
        return self.model is not None

    def status(self) -> dict:
        return {"ready": self.ready, "loading": self.loading, "error": self.error, "model": self.model_size,
                "device": self.device, "compute_type": self.compute_type}

    # ------------------------------------------------------------------ transkripsi
    def transcribe(self, audio: np.ndarray, final: bool = True, context: str = "") -> dict:
        if not self.ready:
            raise RuntimeError(self.error or "Model Whisper masih dimuat")
        audio = np.asarray(audio, dtype=np.float32)
        dur = len(audio) / SAMPLE_RATE
        if dur < 0.3:
            return {"text": "", "duration": dur, "elapsed": 0.0, "segments": []}
        prompt = MEDICAL_PROMPT
        if context:
            prompt = prompt + " " + context[-200:]
        t_req = time.perf_counter()
        # Hasil sementara tidak boleh antre di belakang hasil final: bila model sibuk, lewati saja.
        if not self._lock.acquire(timeout=120 if final else 0.5):
            if not final:
                return {"text": "", "duration": round(dur, 2), "elapsed": 0.0, "segments": [], "skipped": True}
            raise RuntimeError("Whisper sibuk/macet > 120 detik (lihat jendela server)")
        t0 = time.perf_counter()  # waktu proses dihitung SETELAH antre selesai
        wait = t0 - t_req
        try:
            try:
                segs = self._run(audio, final, prompt)
            except Exception as exc:
                if not self._fallback_cpu(exc):
                    raise
                segs = self._run(audio, final, prompt)
        finally:
            self._lock.release()
        text = " ".join(s["text"] for s in segs).strip()
        return {"text": text, "duration": round(dur, 2), "elapsed": round(time.perf_counter() - t0, 2),
                "wait": round(wait, 2), "segments": segs}

    def _run(self, audio, final, prompt):
        # beam search lebar mahal di CPU; 3 vs 5 hampir tidak beda akurasi untuk kalimat pendek
        beam = (5 if self.device == "cuda" else 3) if final else 1
        kw = dict(language=self.language, task="transcribe", beam_size=beam, best_of=beam, temperature=0.0, initial_prompt=prompt,
                  condition_on_previous_text=False, without_timestamps=not final, no_speech_threshold=0.6)
        if final:
            kw.update(vad_filter=True, vad_parameters={"min_silence_duration_ms": 400})
        segments, _info = self.model.transcribe(audio, **kw)
        segs = []
        for s in segments:
            txt = s.text.strip()
            if not txt:
                continue
            if s.no_speech_prob > 0.6 and s.avg_logprob < -1.0:
                continue
            if _HALLUCINATION_RE.search(txt):
                continue
            if s.compression_ratio > 2.6:  # pengulangan khas halusinasi
                continue
            segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": txt})
        return segs

    def transcribe_file(self, path: str) -> dict:
        from faster_whisper import decode_audio  # memakai PyAV, tidak perlu ffmpeg terpisah
        audio = decode_audio(path, sampling_rate=SAMPLE_RATE)
        return self.transcribe(audio, final=True)
