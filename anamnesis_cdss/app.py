"""Smart RME & CDSS Anamnesis - server web (Flask).

Jalankan lewat run.bat, atau manual:
    python app.py --port 5000 --model small
Lalu buka http://localhost:5000 di Chrome/Edge.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import numpy as np
from flask import Flask, jsonify, render_template, request, send_from_directory

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from cdss.clinical import TherapyEngine, bmi, red_flags, vitals_to_features  # noqa: E402
from cdss.knowledge import load_kb  # noqa: E402
from cdss.model import CDSSModel  # noqa: E402
from cdss.nlp import ClinicalNLP  # noqa: E402
from cdss.storage import Storage, age_from  # noqa: E402
from cdss.stt import SAMPLE_RATE, WhisperSTT  # noqa: E402

MODEL_PATH = BASE / "models" / "cdss_models.pkl"
NER_DIR = BASE / "models" / "indobert-ner"

app = Flask(__name__, template_folder=str(BASE / "templates"), static_folder=str(BASE / "static"))
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
app.config["JSON_SORT_KEYS"] = False

STATE: dict = {}


def init_state(args):
    kb = load_kb()
    ner = None
    if NER_DIR.exists() and not args.no_ner:
        try:
            from cdss.ner_indobert import IndoBertNER
            ner = IndoBertNER(NER_DIR)
            print(f"[NER] IndoBERT dimuat dari {NER_DIR}")
        except Exception as exc:
            print(f"[NER] IndoBERT tidak dipakai ({exc}); memakai kamus + NegEx")
    if not MODEL_PATH.exists():
        print("[ML] models/cdss_models.pkl belum ada -> menjalankan train_model.py ...")
        import subprocess
        subprocess.run([sys.executable, str(BASE / "train_model.py")], check=True)
    STATE.update(
        kb=kb,
        nlp=ClinicalNLP(kb, ner),
        model=CDSSModel.load(MODEL_PATH, kb),
        therapy=TherapyEngine(kb),
        db=Storage(BASE / "data" / "rme.sqlite3"),
        stt=WhisperSTT(args.model, args.device, BASE / "models" / "whisper"),
        default_model=args.ml_model,
    )
    if not args.no_stt:
        STATE["stt"].load_async()
    else:
        STATE["stt"].error = "STT dimatikan (--no-stt)"


def err(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


# ----------------------------------------------------------------------------- halaman
@app.get("/")
def index():
    return render_template("index.html")


@app.get("/simrs")
def simrs():
    return render_template("simrs.html")


@app.get("/models/<path:name>")
def model_files(name):
    if not name.endswith((".png", ".md", ".json")):
        return err("tidak diizinkan", 403)
    return send_from_directory(BASE / "models", name)


# ----------------------------------------------------------------------------- status & master data
@app.get("/api/status")
def status():
    m: CDSSModel = STATE["model"]
    return jsonify({"ok": True, "stt": STATE["stt"].status(), "ml": {"version": m.version, "models": m.available(),
                    "default": STATE["default_model"]}, "nlp_engine": "IndoBERT-NER + kamus + NegEx"
                    if STATE["nlp"].ner is not None else "Kamus + NegEx (baseline)"})


@app.get("/api/kb")
def kb_info():
    kb = STATE["kb"]
    return jsonify({"symptoms": [{"id": s, **kb.symptoms[s]} for s in kb.feature_ids],
                    "diseases": [{"id": d, "nama": kb.diseases[d]["nama"], "icd10": kb.diseases[d]["icd10"]}
                                 for d in kb.disease_ids]})


@app.get("/api/patients")
def patients():
    return jsonify(STATE["db"].list_patients())


@app.post("/api/patients")
def add_patient():
    b = request.get_json(force=True)
    try:
        return jsonify({"ok": True, "patient": STATE["db"].add_patient(
            b.get("nama"), b.get("jk"), b.get("tgl_lahir") or None,
            b.get("alamat"), b.get("pekerjaan"), b.get("no_hp"))})
    except ValueError as exc:
        return err(str(exc))


@app.get("/api/patients/<int:pid>")
def get_patient(pid):
    p = STATE["db"].get_patient(pid)
    return jsonify(p) if p else err("pasien tidak ditemukan", 404)


@app.put("/api/patients/<int:pid>")
def update_patient(pid):
    try:
        return jsonify({"ok": True, "patient": STATE["db"].update_patient(pid, request.get_json(force=True))})
    except ValueError as exc:
        return err(str(exc))


@app.get("/api/stats")
def stats():
    return jsonify(STATE["db"].stats())


@app.get("/api/doctors")
def doctors():
    return jsonify(STATE["db"].list_doctors())


@app.post("/api/doctors")
def add_doctor():
    b = request.get_json(force=True)
    try:
        return jsonify({"ok": True, "doctor": STATE["db"].add_doctor(b.get("nama"))})
    except ValueError as exc:
        return err(str(exc))


@app.get("/api/model_report")
def model_report():
    return jsonify(STATE["model"].bundle.get("report", {}))


# ----------------------------------------------------------------------------- speech-to-text
@app.post("/api/transcribe")
def transcribe_chunk():
    stt: WhisperSTT = STATE["stt"]
    if not stt.ready:
        return err(stt.error or "Model Whisper masih dimuat, tunggu sebentar", 503)
    raw = request.get_data()
    if len(raw) < 2:
        return err("audio kosong")
    if len(raw) > SAMPLE_RATE * 2 * 60:
        return err("potongan audio terlalu panjang (> 60 detik)")
    audio = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    final = request.args.get("final", "1") == "1"
    try:
        res = stt.transcribe(audio, final=final, context=request.args.get("ctx", ""))
    except Exception as exc:
        traceback.print_exc()
        return err(f"STT gagal: {exc}", 500)
    if final:  # log di jendela server untuk memudahkan diagnosis
        print(f"[STT] potongan {res['duration']:.1f} dtk -> proses {res['elapsed']:.2f} dtk "
              f"(antre {res.get('wait', 0):.1f} dtk): {res['text'][:80]!r}", flush=True)
    res.update(ok=True, seq=request.args.get("seq"), seg=request.args.get("seg"), final=final)
    return jsonify(res)


@app.post("/api/transcribe_file")
def transcribe_file():
    stt: WhisperSTT = STATE["stt"]
    if not stt.ready:
        return err(stt.error or "Model Whisper masih dimuat", 503)
    f = request.files.get("file")
    if not f or not f.filename:
        return err("file audio tidak ada")
    suffix = Path(f.filename).suffix.lower() or ".wav"
    fd, tmp = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        f.save(tmp)
        res = stt.transcribe_file(tmp)
    except Exception as exc:
        traceback.print_exc()
        return err(f"Gagal memproses audio: {exc}", 500)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    res["ok"] = True
    return jsonify(res)


# ----------------------------------------------------------------------------- NLP
@app.post("/api/analyze")
def analyze():
    b = request.get_json(force=True)
    t0 = time.perf_counter()
    res = STATE["nlp"].analyze(b.get("text", ""))
    res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return jsonify(res)


# ----------------------------------------------------------------------------- prediksi + tatalaksana
@app.post("/api/predict")
def predict():
    b = request.get_json(force=True)
    kb = STATE["kb"]
    symptoms = {k: (1 if int(v) > 0 else -1) for k, v in (b.get("symptoms") or {}).items()
                if k in kb.symptoms and int(v) != 0}
    vitals = b.get("vitals") or {}
    vfeat, vnotes = vitals_to_features(vitals)
    for k, v in vfeat.items():
        if k not in symptoms or (v > 0 and symptoms[k] < 0):
            symptoms[k] = v
    n_pos = sum(1 for v in symptoms.values() if v > 0)
    if n_pos == 0:
        return err("Belum ada gejala positif yang dikonfirmasi dokter.")
    age = b.get("umur")
    if age in (None, "") and b.get("pasien_id"):
        p = next((p for p in STATE["db"].list_patients() if p["id"] == int(b["pasien_id"])), None)
        age = p["umur"] if p else None
    age = int(age) if age not in (None, "") else None

    res = STATE["model"].predict(symptoms, b.get("model") or STATE["default_model"],
                                 use_prior=bool(b.get("use_prior", True)))
    warnings = []
    if n_pos < 2:
        warnings.append("Hanya 1 gejala positif: prediksi sangat tidak pasti, lengkapi anamnesis.")
    if res["top"] and res["top"][0]["prob"] < 0.4:
        warnings.append("Probabilitas tertinggi < 40%: pola gejala tidak khas, pertimbangkan diagnosis lain.")
    allergies = b.get("alergi") or []
    for t in res["top"]:
        t["tatalaksana"] = STATE["therapy"].therapy(t["id"], allergies, age)
    res.update(ok=True, fitur=symptoms, catatan_vital=vnotes, peringatan=warnings,
               red_flags=red_flags(symptoms, vitals), imt=bmi(vitals), umur=age)
    return jsonify(res)


@app.post("/api/therapy")
def therapy():
    b = request.get_json(force=True)
    t = STATE["therapy"].therapy(b.get("id"), b.get("alergi") or [], b.get("umur"))
    return jsonify({"ok": t is not None, "tatalaksana": t})


# ----------------------------------------------------------------------------- RME
@app.post("/api/records")
def save_record():
    try:
        res = STATE["db"].save_record(request.get_json(force=True))
    except (ValueError, KeyError) as exc:
        return err(str(exc))
    return jsonify({"ok": True, **res})


@app.get("/api/records")
def list_records():
    return jsonify(STATE["db"].list_records(
        request.args.get("pasien_id", type=int), limit=request.args.get("limit", 200, type=int),
        q=(request.args.get("q") or "").strip() or None, tanggal=request.args.get("tanggal") or None))


@app.get("/api/records/<int:rid>")
def get_record(rid):
    r = STATE["db"].get_record(rid)
    if r:
        r["umur"] = age_from(r.get("tgl_lahir"))
    return jsonify(r) if r else err("tidak ditemukan", 404)


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Smart RME & CDSS Anamnesis")
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 agar bisa diakses perangkat lain di LAN")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--model", default="small", help="ukuran Whisper: tiny/base/small/medium/large-v3")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--ml-model", default="logistic_regression",
                    choices=["naive_bayes", "logistic_regression", "random_forest", "xgboost"])
    ap.add_argument("--https", action="store_true", help="sertifikat self-signed (mikrofon dari HP via LAN)")
    ap.add_argument("--no-stt", action="store_true", help="tanpa Whisper (mode browser / input manual saja)")
    ap.add_argument("--no-ner", action="store_true", help="abaikan model IndoBERT walau ada")
    args = ap.parse_args()
    init_state(args)
    ssl = None
    if args.https:
        try:
            import cryptography  # noqa: F401
            ssl = "adhoc"
        except ImportError:
            print("[!] --https butuh paket 'cryptography' (pip install cryptography). Lanjut tanpa HTTPS.")
    scheme = "https" if ssl else "http"
    shown = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host
    print(f"\n  >>> Buka {scheme}://{shown}:{args.port} di Chrome/Edge  (Ctrl+C untuk berhenti)\n")
    app.run(host=args.host, port=args.port, threaded=True, ssl_context=ssl, debug=False)


if __name__ == "__main__":
    main()
