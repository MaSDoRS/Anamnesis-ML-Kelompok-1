'use strict';
/* Smart RME & CDSS Anamnesis - front-end (vanilla JS, tanpa CDN agar bisa offline). */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pct = (p) => (p * 100).toFixed(1) + '%';

const SVG = (p) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
const ICONS = {
  brain: SVG('<path d="M9.5 2A2.5 2.5 0 0 0 7 4.5v.5a3 3 0 0 0-3 3v1a3 3 0 0 0 0 6v1a3 3 0 0 0 3 3h.5A2.5 2.5 0 0 0 12 19.5V4.5A2.5 2.5 0 0 0 9.5 2z"/><path d="M14.5 2A2.5 2.5 0 0 1 17 4.5v.5a3 3 0 0 1 3 3v1a3 3 0 0 1 0 6v1a3 3 0 0 1-3 3h-.5a2.5 2.5 0 0 1-4.5-1.5"/>'),
  mic: SVG('<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8"/>'),
  stop: SVG('<rect x="6" y="6" width="12" height="12" rx="2"/>'),
  history: SVG('<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>'),
  info: SVG('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'),
  refresh: SVG('<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'),
  user: SVG('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>'),
  usercheck: SVG('<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M16 11l2 2 4-4"/>'),
  upload: SVG('<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>'),
  bolt: SVG('<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>'),
  list: SVG('<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>'),
  check: SVG('<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>'),
  help: SVG('<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7M12 17h.01"/>'),
  ban: SVG('<circle cx="12" cy="12" r="9"/><path d="m5.6 5.6 12.8 12.8"/>'),
  plus: SVG('<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>'),
  arrow: SVG('<path d="M5 12h14M13 6l6 6-6 6"/>'),
  back: SVG('<path d="M19 12H5M11 6l-6 6 6 6"/>'),
  heart: SVG('<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/><path d="M3.5 12h4l2-3 3 6 2-3h6"/>'),
  chart: SVG('<path d="M21 12A9 9 0 1 1 12 3v9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>'),
  pill: SVG('<rect x="3" y="8" width="18" height="8" rx="4" transform="rotate(-45 12 12)"/><path d="m8.5 8.5 7 7"/>'),
  save: SVG('<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>'),
};
function paintIcons(root = document) {
  $$('[data-ico]', root).forEach((el) => { el.innerHTML = ICONS[el.dataset.ico] || ''; });
}

// ----------------------------------------------------------------------------- state
const S = {
  kb: null, status: null, patients: [], doctors: [], engine: 'whisper',
  finalText: '', interim: {}, browserInterim: '', fullText: '', finalLen: 0,
  analysis: null, override: {}, manual: [], removed: new Set(),
  prediction: null, selectedDx: null, therapy: null,
};

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let data;
  try { data = await r.json(); } catch { data = { ok: false, error: `HTTP ${r.status}` }; }
  if (!r.ok || (data && data.ok === false)) throw new Error((data && data.error) || `HTTP ${r.status}`);
  return data;
}
const postJSON = (p, b) => api(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });

let toastTimer = null;
function toast(msg, kind = '') {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast ' + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), kind === 'err' ? 6000 : 3500);
}

// "klik dua kali untuk konfirmasi" tanpa dialog browser
const armed = {};
function confirmTwice(key, msg) {
  if (armed[key] && Date.now() - armed[key] < 3500) { delete armed[key]; return true; }
  armed[key] = Date.now();
  toast(msg + ' Klik sekali lagi untuk melanjutkan.');
  return false;
}

// ----------------------------------------------------------------------------- status & master data
let statusTimer = null;
async function refreshStatus() {
  try {
    const st = await api('/api/status');
    S.status = st;
    const pe = $('#pillEngine');
    pe.className = 'pill pill-ok';
    pe.innerHTML = '<span class="dot"></span>Python ML Engine: Online';
    const ps = $('#pillStt');
    if (st.stt.ready) {
      ps.className = 'pill pill-ok';
      ps.innerHTML = `<span class="dot"></span>Whisper ${esc(st.stt.model)} · ${esc(st.stt.device)}`;
    } else if (st.stt.loading) {
      ps.className = 'pill pill-warn';
      ps.innerHTML = '<span class="dot"></span>Whisper: memuat model…';
    } else {
      ps.className = 'pill pill-err';
      ps.innerHTML = '<span class="dot"></span>Whisper tidak aktif';
      ps.title = st.stt.error || '';
    }
    $('#sttTag').textContent = S.engine === 'whisper' ? `Whisper ${st.stt.model} (ID)` : 'Web Speech (id-ID)';
    const sel = $('#selModel');
    if (!sel.options.length) {
      st.ml.models.forEach((m) => {
        const o = new Option(`${m.name} (${st.ml.version})`, m.key);
        if (m.key === st.ml.default) o.selected = true;
        sel.add(o);
      });
    }
    $('#nlpEngine').textContent = 'NLP: ' + st.nlp_engine;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(refreshStatus, st.stt.loading ? 3000 : 20000);
  } catch {
    const pe = $('#pillEngine');
    pe.className = 'pill pill-err';
    pe.innerHTML = '<span class="dot"></span>Python ML Engine: Offline';
    clearTimeout(statusTimer);
    statusTimer = setTimeout(refreshStatus, 5000);
  }
}

function fillPatients(selectId) {
  const sel = $('#selPatient');
  sel.innerHTML = '';
  S.patients.forEach((p) => {
    const age = p.umur != null ? ` · ${p.umur} th` : '';
    sel.add(new Option(`[${p.no_rm}] ${p.nama} (${p.jk})${age}`, p.id));
  });
  if (selectId) sel.value = selectId;
}
function fillDoctors() {
  const sel = $('#selDoctor');
  sel.innerHTML = '';
  S.doctors.forEach((d) => sel.add(new Option(`${d.nama} (${d.spesialisasi || 'Umum'})`, d.id)));
}
function fillSymptomSelect() {
  const sel = $('#selAddSymptom');
  sel.innerHTML = '<option value="">Pilih gejala…</option>';
  const groups = {};
  S.kb.symptoms.forEach((s) => { (groups[s.sistem] = groups[s.sistem] || []).push(s); });
  Object.entries(groups).forEach(([g, list]) => {
    const og = document.createElement('optgroup');
    og.label = g;
    list.forEach((s) => og.appendChild(new Option(s.label, s.id)));
    sel.appendChild(og);
  });
}
function fillManualDx() {
  const sel = $('#selManualDx');
  sel.innerHTML = '<option value="">— gunakan hasil CDSS —</option>';
  S.kb.diseases.forEach((d) => sel.add(new Option(`${d.nama} [${d.icd10}]`, d.id)));
  sel.add(new Option('Lainnya (ketik manual)…', '__other'));
}
const currentPatient = () => S.patients.find((p) => String(p.id) === $('#selPatient').value);
const symptomLabel = (id) => (S.kb.symptoms.find((s) => s.id === id) || {}).label || id;

function startClock() {
  const tick = () => {
    $('#clock').value = new Date().toLocaleString('id-ID', { day: '2-digit', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  };
  tick();
  setInterval(tick, 30000);
}

// ----------------------------------------------------------------------------- perekaman (Whisper streaming)
const SR16 = 16000, FRAME = 480; // 30 ms @16 kHz
const SEG_CFG = {
  minSec: 4,          // potongan minimal 4 dtk sebelum boleh difinalkan oleh jeda biasa
  silLongMs: 1200,    // jeda yang dianggap akhir kalimat
  silAnyMs: 2500,     // jeda sangat panjang: finalkan walau potongan masih pendek
  maxSec: 20,         // batas atas satu potongan
  partialCpuMs: 3000, // interval teks sementara di CPU (setiap panggilan = satu kali kerja penuh Whisper)
  partialGpuMs: 1100,
};
const REC = {
  running: false, ctx: null, stream: null, node: null, src: null, sr: null, t0: 0, timer: null,
  ds: null, fb: new Float32Array(FRAME), fbN: 0, noise: null, calib: [], seg: null, segId: 0,
  preroll: [], consec: 0, partialBusy: false, seq: 0, nextApply: 0, results: new Map(), done: new Set(), inflight: 0,
  framesSeen: 0, watchdog: null,
};
// Naik setiap transkrip dihapus / sesi baru: hasil STT yang masih "di jalan" dari sesi lama diabaikan.
let EPOCH = 0;

class Downsampler {
  constructor(inRate) { this.r = inRate / SR16; this.pos = 0; this.buf = new Float32Array(0); }
  push(input) {
    const b = new Float32Array(this.buf.length + input.length);
    b.set(this.buf); b.set(input, this.buf.length);
    if (this.r === 1) { this.buf = new Float32Array(0); return b; }
    const outLen = Math.max(0, Math.floor((b.length - this.pos) / this.r) - 1);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const s0 = this.pos + i * this.r, s1 = s0 + this.r;
      let sum = 0, n = 0;
      for (let j = Math.floor(s0); j < Math.floor(s1) && j < b.length; j++) { sum += b[j]; n++; }
      out[i] = n ? sum / n : 0;
    }
    const consumed = this.pos + outLen * this.r;
    const keep = Math.floor(consumed);
    this.pos = consumed - keep;
    this.buf = b.slice(keep);
    return out;
  }
}

function concatFrames(frames) {
  const n = frames.reduce((a, f) => a + f.length, 0);
  const out = new Float32Array(n);
  let o = 0;
  frames.forEach((f) => { out.set(f, o); o += f.length; });
  return out;
}
function toInt16(f32) {
  const out = new Int16Array(f32.length);
  for (let i = 0; i < f32.length; i++) { const v = Math.max(-1, Math.min(1, f32[i])); out[i] = v < 0 ? v * 0x8000 : v * 0x7fff; }
  return out.buffer;
}
// fetch dengan batas waktu, agar UI tidak menunggu selamanya bila server macet
function fetchT(url, opts, ms) {
  const ac = new AbortController();
  const t = setTimeout(() => ac.abort(), ms);
  return fetch(url, { ...opts, signal: ac.signal })
    .then(async (r) => {
      let d;
      try { d = await r.json(); } catch { d = { ok: false, error: `HTTP ${r.status}` }; }
      if (!r.ok || d.ok === false) throw new Error(d.error || `HTTP ${r.status}`);
      return d;
    })
    .catch((e) => { throw new Error(e.name === 'AbortError' ? `tidak ada jawaban server > ${ms / 1000} dtk` : e.message); })
    .finally(() => clearTimeout(t));
}
let partialErrShown = false;
function setRecStatus(t) { $('#recStatus').textContent = t; }

function onAudio(chunk) {
  REC.framesSeen++;
  const x = REC.ds.push(chunk);
  for (let i = 0; i < x.length; i++) {
    REC.fb[REC.fbN++] = x[i];
    if (REC.fbN === FRAME) { processFrame(REC.fb.slice(0)); REC.fbN = 0; }
  }
}

function processFrame(frame) {
  let s = 0;
  for (let i = 0; i < frame.length; i++) s += frame[i] * frame[i];
  const rms = Math.sqrt(s / frame.length);
  $('#meterBar').style.width = Math.min(100, rms * 500) + '%';
  if (REC.noise === null) {
    REC.calib.push(rms);
    REC.preroll.push(frame);
    if (REC.preroll.length > 10) REC.preroll.shift();
    if (REC.calib.length >= 12) {
      // kuartil bawah (bukan median) agar tidak rusak bila pengguna langsung bicara saat kalibrasi
      REC.noise = Math.min(0.015, Math.max(0.0015, REC.calib.sort((a, b) => a - b)[3]));
      setRecStatus('Siap — silakan mulai bicara.');
    }
    return;
  }
  const thr = Math.max(REC.noise * 3, 0.005);
  const speech = rms > thr;
  if (!speech && !REC.seg) REC.noise = REC.noise * 0.95 + rms * 0.05;
  if (REC.seg) {
    const seg = REC.seg;
    seg.frames.push(frame);
    seg.len += FRAME;
    if (speech) { seg.sil = 0; seg.speech += 30; } else seg.sil += 30;
    // Whisper selalu memproses jendela 30 dtk: potongan pendek = waktu proses sama tapi tanpa konteks kalimat.
    // Maka potongan baru difinalkan bila jeda panjang DAN audio sudah cukup panjang.
    const secs = seg.len / SR16;
    const onCpu = !S.status || S.status.stt.device !== 'cuda';
    if (seg.speech < 250 && seg.sil >= 1500) dropSeg();
    else if (seg.speech >= 250 && ((seg.sil >= SEG_CFG.silLongMs && secs >= SEG_CFG.minSec) || seg.sil >= SEG_CFG.silAnyMs)) finalizeSeg();
    else if (secs >= SEG_CFG.maxSec) finalizeSeg();
    else if (!REC.partialBusy && !(onCpu && REC.inflight > 0) && seg.speech >= 400 &&
      performance.now() - seg.lastPartial > (onCpu ? SEG_CFG.partialCpuMs : SEG_CFG.partialGpuMs)) sendPartial();
  } else {
    REC.preroll.push(frame);
    if (REC.preroll.length > 10) REC.preroll.shift();
    if (speech) { if (++REC.consec >= 3) startSeg(); } else REC.consec = 0;
  }
}

function startSeg() {
  REC.seg = { id: ++REC.segId, frames: REC.preroll.slice(), len: REC.preroll.length * FRAME, sil: 0, speech: 90, lastPartial: performance.now() };
  REC.preroll = [];
  REC.consec = 0;
  S.interim[REC.seg.id] = '…';
  setRecStatus('Mendengarkan…');
  scheduleAnalyze(50);
}
function dropSeg() {
  if (REC.seg) delete S.interim[REC.seg.id];
  REC.seg = null;
  scheduleAnalyze(50);
}

function sendPartial() {
  const seg = REC.seg;
  const ep = EPOCH;
  REC.partialBusy = true;
  seg.lastPartial = performance.now();
  const body = toInt16(concatFrames(seg.frames));
  fetchT(`/api/transcribe?final=0&seg=${seg.id}`, { method: 'POST', body, headers: { 'Content-Type': 'application/octet-stream' } }, 30000)
    .then((d) => {
      if (ep === EPOCH && !REC.done.has(seg.id) && d.text) { S.interim[seg.id] = d.text; scheduleAnalyze(); }
    })
    .catch((e) => {
      if (!partialErrShown) { partialErrShown = true; toast('Whisper (sementara) error: ' + e.message, 'err'); }
      setRecStatus('Error Whisper: ' + e.message + ' (lihat jendela hitam server)');
    })
    .finally(() => { REC.partialBusy = false; });
}

function finalizeSeg() {
  const seg = REC.seg;
  REC.seg = null;
  const ep = EPOCH;
  const seq = REC.seq++;
  REC.inflight++;
  setRecStatus(`Memproses ${REC.inflight} potongan suara…`);
  const body = toInt16(concatFrames(seg.frames));
  const ctx = encodeURIComponent(S.finalText.slice(-200));
  fetchT(`/api/transcribe?final=1&seq=${seq}&seg=${seg.id}&ctx=${ctx}`, { method: 'POST', body, headers: { 'Content-Type': 'application/octet-stream' } }, 180000)
    .then((d) => {
      REC.results.set(seq, { seg: seg.id, text: d.text || '', ep });
      $('#procTime').textContent = `Waktu Proses: ${Number(d.elapsed).toFixed(2)} detik (audio ${d.duration} dtk${d.wait ? `, antre ${Number(d.wait).toFixed(1)} dtk` : ''})`;
    })
    .catch((e) => {
      REC.results.set(seq, { seg: seg.id, text: '', ep });
      REC.lastError = e.message;
      toast('Whisper gagal: ' + e.message, 'err');
    })
    .finally(() => {
      REC.inflight--;
      applyFinals();
      setRecStatus(REC.inflight ? `Memproses ${REC.inflight} potongan suara…`
        : REC.lastError ? `Error Whisper: ${REC.lastError} (lihat jendela hitam server)`
          : REC.running ? 'Mendengarkan… (bicara secara alami, jeda singkat = kalimat baru)'
            : 'Rekaman selesai diproses. Klik mikrofon untuk rekam kembali.');
      REC.lastError = null;
    });
}
function applyFinals() {
  while (REC.results.has(REC.nextApply)) {
    const r = REC.results.get(REC.nextApply);
    REC.results.delete(REC.nextApply);
    REC.nextApply++;
    REC.done.add(r.seg);
    delete S.interim[r.seg];
    if (r.text && r.ep === EPOCH) appendFinal(r.text, false);
  }
  scheduleAnalyze(30);
}

async function startRecording() {
  if (S.engine === 'whisper' && !(S.status && S.status.stt.ready)) {
    toast(S.status && S.status.stt.loading ? 'Model Whisper masih dimuat, tunggu sebentar…'
      : 'Whisper tidak aktif. Pilih mode Browser atau gunakan input manual.', 'err');
    return;
  }
  if (S.engine === 'browser') return startBrowserSR();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    toast('Mikrofon diblokir: buka lewat http://localhost atau HTTPS.', 'err');
    return;
  }
  // AudioContext WAJIB dibuat langsung di dalam klik (sebelum await apa pun). Bila dibuat setelah
  // dialog izin mikrofon, Chrome menahannya dalam status 'suspended' -> tidak ada audio -> tidak ada teks.
  const AC = window.AudioContext || window.webkitAudioContext;
  REC.ctx = new AC();
  REC.ctx.resume().catch(() => {});
  partialErrShown = false;
  try {
    REC.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) {
    REC.ctx.close();
    toast('Izin mikrofon ditolak: ' + e.message, 'err');
    return;
  }
  try { await REC.ctx.resume(); } catch { /* dicek watchdog di bawah */ }
  REC.src = REC.ctx.createMediaStreamSource(REC.stream);
  REC.ds = new Downsampler(REC.ctx.sampleRate);
  Object.assign(REC, { fbN: 0, noise: null, calib: [], seg: null, preroll: [], consec: 0, framesSeen: 0, lastError: null });
  try {
    await REC.ctx.audioWorklet.addModule('/static/pcm-worklet.js');
    REC.node = new AudioWorkletNode(REC.ctx, 'pcm-capture');
    REC.node.port.onmessage = (e) => onAudio(e.data);
  } catch {
    REC.node = REC.ctx.createScriptProcessor(4096, 1, 1);
    REC.node.onaudioprocess = (e) => onAudio(e.inputBuffer.getChannelData(0).slice(0));
  }
  REC.src.connect(REC.node);
  REC.node.connect(REC.ctx.destination); // keluaran senyap; diperlukan agar node diproses
  recUiOn();
  setRecStatus('Kalibrasi kebisingan (diam sebentar)…');
  clearTimeout(REC.watchdog);
  REC.watchdog = setTimeout(async () => {
    if (!REC.running || S.engine !== 'whisper' || REC.framesSeen > 0) return;
    try { await REC.ctx.resume(); } catch { /* abaikan */ }
    setTimeout(() => {
      if (REC.running && REC.framesSeen === 0) {
        setRecStatus(`Audio mikrofon tidak masuk (AudioContext: ${REC.ctx.state}). Klik mikrofon untuk berhenti, lalu coba lagi.`);
        toast('Audio mikrofon tidak masuk ke halaman. Cek izin mikrofon di ikon gembok address bar.', 'err');
      }
    }, 800);
  }, 2000);
}

const SR_ERRORS = {
  'network': 'Web Speech butuh koneksi internet ke server Google.',
  'audio-capture': 'Mikrofon tidak tersedia / sedang dipakai aplikasi lain.',
  'not-allowed': 'Izin mikrofon ditolak.',
  'service-not-allowed': 'Layanan pengenalan suara diblokir browser.',
  'language-not-supported': 'Bahasa id-ID tidak didukung browser ini.',
};

// Hentikan instance Web Speech lama dan TUNGGU sampai benar-benar selesai. Chrome hanya mengizinkan
// satu sesi pengenalan aktif; start() baru sebelum yang lama 'end' akan gagal diam-diam.
function endBrowserSR(abort) {
  const sr = REC.sr;
  if (!sr || !sr._alive) return Promise.resolve();
  return new Promise((resolve) => {
    sr._onEnded = resolve;
    try { abort ? sr.abort() : sr.stop(); } catch { resolve(); }
    setTimeout(resolve, 1500); // pengaman bila 'end' tidak pernah datang
  });
}

async function startBrowserSR(isRestart = false) {
  const SRc = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SRc) { toast('Browser ini tidak mendukung Web Speech API. Gunakan Chrome/Edge.', 'err'); return; }
  await endBrowserSR(true);
  const sr = new SRc();
  sr.lang = 'id-ID';
  sr.continuous = true;
  sr.interimResults = true;
  sr._ep = EPOCH;
  sr._alive = false;
  REC.sr = sr;
  const mine = () => REC.sr === sr && sr._ep === EPOCH;
  sr.onstart = () => { sr._alive = true; };
  sr.onresult = (e) => {
    if (!mine()) return;
    let interim = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) appendFinal(r[0].transcript, true); else interim += r[0].transcript;
    }
    S.browserInterim = interim;
    scheduleAnalyze(120);
  };
  sr.onerror = (e) => {
    if (REC.sr !== sr || e.error === 'no-speech' || e.error === 'aborted') return;
    toast('Web Speech: ' + (SR_ERRORS[e.error] || e.error), 'err');
    if (['not-allowed', 'service-not-allowed', 'audio-capture', 'language-not-supported'].includes(e.error)) stopRecording();
  };
  sr.onend = () => {
    sr._alive = false;
    if (sr._onEnded) { const f = sr._onEnded; sr._onEnded = null; f(); }
    // Chrome menghentikan sesi sendiri setelah hening/±60 dtk -> sambung lagi selama masih merekam
    if (REC.sr === sr && REC.running && S.engine === 'browser') {
      setTimeout(() => {
        if (REC.sr !== sr || !REC.running) return;
        try { sr.start(); } catch { startBrowserSR(true); }
      }, 250);
    }
  };
  try {
    sr.start();
  } catch (e) {
    toast('Gagal memulai Web Speech: ' + e.message + '. Coba lagi.', 'err');
    return;
  }
  if (!isRestart) recUiOn();
  setRecStatus('Mendengarkan (Web Speech API, audio diproses server Google)…');
}

// Dipanggil saat transkrip dihapus ketika rekaman sedang berjalan
function restartCapture() {
  if (!REC.running) return;
  if (S.engine === 'browser') { S.browserInterim = ''; startBrowserSR(true); return; }
  REC.seg = null;
  REC.preroll = [];
  REC.consec = 0;
}

function recUiOn() {
  REC.running = true;
  REC.t0 = Date.now();
  $('#btnMic').classList.add('recording');
  $('#btnMic').innerHTML = ICONS.stop;
  $$('.seg-toggle button').forEach((b) => { b.disabled = true; });
  REC.timer = setInterval(() => {
    const s = Math.floor((Date.now() - REC.t0) / 1000);
    $('#timer').textContent = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  }, 500);
}

function stopRecording() {
  REC.running = false;
  clearTimeout(REC.watchdog);
  if (S.engine === 'browser' && REC.sr) {
    if (S.browserInterim) { appendFinal(S.browserInterim, true); S.browserInterim = ''; }
    REC.sr._ep = -1; // hasil susulan dari sesi ini tidak lagi ditambahkan (interim sudah difinalkan)
    endBrowserSR(false);
  } else {
    if (REC.seg && REC.seg.speech >= 250) finalizeSeg(); else dropSeg();
    try { REC.src && REC.src.disconnect(); REC.node && REC.node.disconnect(); } catch { /* abaikan */ }
    if (REC.stream) REC.stream.getTracks().forEach((t) => t.stop());
    if (REC.ctx) REC.ctx.close();
  }
  clearInterval(REC.timer);
  $('#meterBar').style.width = '0';
  $('#btnMic').classList.remove('recording');
  $('#btnMic').innerHTML = ICONS.mic;
  $$('.seg-toggle button').forEach((b) => { b.disabled = false; });
  if (!REC.inflight) setRecStatus('Rekaman selesai diproses. Klik mikrofon untuk rekam kembali.');
}

// ----------------------------------------------------------------------------- transkrip & NLP
function appendFinal(text, fromBrowser) {
  text = (text || '').trim();
  if (!text) return;
  if (fromBrowser && !/[.?!]$/.test(text)) text += '.';
  text = text.charAt(0).toUpperCase() + text.slice(1);
  S.finalText += (S.finalText && !/\s$/.test(S.finalText) ? ' ' : '') + text;
  scheduleAnalyze();
}
function currentInterim() {
  if (S.engine === 'browser') return S.browserInterim;
  return Object.keys(S.interim).map(Number).sort((a, b) => a - b).map((k) => S.interim[k]).filter(Boolean).join(' ');
}

let anTimer = null, anSeq = 0;
function scheduleAnalyze(delay = 200) { clearTimeout(anTimer); anTimer = setTimeout(runAnalyze, delay); }
async function runAnalyze() {
  const interim = currentInterim();
  const full = S.finalText + (interim ? (S.finalText ? ' ' : '') + interim : '');
  const my = ++anSeq;
  try {
    const a = await postJSON('/api/analyze', { text: full });
    if (my !== anSeq) return;
    S.analysis = a;
    S.fullText = full;
    S.finalLen = S.finalText.length;
    renderTranscript();
    renderSlots();
    renderValidation();
    syncAutoFields();
    $('#nlpEngine').textContent = `NLP: ${a.engine} · ${a.elapsed_ms} ms`;
  } catch (e) { toast('Analisis gagal: ' + e.message, 'err'); }
}

const STATE_TO_STATUS = { pos: 'positif', neg: 'negatif', off: 'tanya' };
function renderTranscript() {
  const box = $('#transcript');
  const text = S.fullText || '';
  if (!text) { box.innerHTML = '<span class="placeholder">Transkrip akan muncul di sini secara langsung…</span>'; return; }
  const spans = (S.analysis && S.analysis.spans) || [];
  const fl = S.finalLen;
  const pts = new Set([0, text.length, fl]);
  spans.forEach((s) => { pts.add(s.start); pts.add(s.end); });
  const arr = [...pts].filter((p) => p >= 0 && p <= text.length).sort((a, b) => a - b);
  let html = '';
  for (let i = 0; i < arr.length - 1; i++) {
    const a = arr[i], b = arr[i + 1];
    if (a >= b) continue;
    const piece = esc(text.slice(a, b));
    const sp = spans.find((s) => s.start <= a && b <= s.end);
    let h = piece;
    if (sp) {
      let status = sp.status || 'x';
      if (sp.type === 'gejala' && S.override[sp.id]) status = STATE_TO_STATUS[S.override[sp.id]];
      h = `<span class="hl hl-${sp.type} st-${status}" title="${esc(sp.label || sp.type)}">${piece}</span>`;
    }
    html += a >= fl ? `<span class="interim">${h}</span>` : h;
  }
  box.innerHTML = html;
  box.scrollTop = box.scrollHeight;
}

// ----------------------------------------------------------------------------- slot terstruktur
function symptomState(sym) {
  if (S.override[sym.id]) return S.override[sym.id];
  return sym.status === 'positif' ? 'pos' : sym.status === 'negatif' ? 'neg' : 'off';
}
function slotChip(cls, html, key) {
  const x = key ? `<span class="x" data-rm="${esc(key)}" title="Buang">×</span>` : '';
  return `<span class="sc ${cls}">${html}${x}</span>`;
}
function effSlots() {
  const sl = (S.analysis && S.analysis.slots) || {};
  const keep = (cat, arr, f) => (arr || []).filter((it) => !S.removed.has(cat + '|' + f(it)));
  return {
    ...sl,
    lokasi: keep('lokasi', sl.lokasi, (x) => x),
    pencetus: keep('pencetus', sl.pencetus, (x) => x),
    karakteristik: keep('karakteristik', sl.karakteristik, (x) => x.text),
    durasi: keep('durasi', sl.durasi, (x) => x.text),
    riwayat_dahulu: keep('rd', sl.riwayat_dahulu, (x) => x.id + x.status),
    riwayat_keluarga: keep('rk', sl.riwayat_keluarga, (x) => x.id + x.status),
    obat: keep('obat', sl.obat, (x) => x.id),
    alergi: keep('alergi', sl.alergi, (x) => x.text),
    sosial: keep('sosial', sl.sosial, (x) => x.id),
    gejala_lain: keep('gl', sl.gejala_lain, (x) => x),
  };
}

function renderSlots() {
  const sl = effSlots();
  const syms = ((S.analysis && S.analysis.symptoms) || []).slice();
  S.manual.forEach((id) => { if (!syms.find((s) => s.id === id)) syms.push({ id, label: symptomLabel(id), status: 'positif', durasi: null, karakteristik: [], manual: true }); });
  const none = '<span class="none">—</span>';
  const rows = [];
  const tgt = resolvePatient(sl.nama ? sl.nama.value : $('#iNama').value.trim());
  const pat = tgt.pat;
  const ident = [];
  if (tgt.mode === 'new') ident.push(slotChip('c-alg', 'Pasien baru (belum terdaftar)'));
  else if (pat) ident.push(slotChip('c-vit', `RME ${esc(pat.no_rm)}: ${pat.jk === 'L' ? 'Laki-laki' : 'Perempuan'}${pat.umur != null ? ', ' + pat.umur + ' th' : ''}`));
  const tr = ' <small>(transkrip)</small>';
  if (sl.nama) ident.push(slotChip('c-vit', `Nama ${esc(sl.nama.value)}${tr}`));
  if (sl.jk) ident.push(slotChip('c-vit', `${sl.jk.value === 'L' ? 'Laki-laki' : 'Perempuan'}${tr}`));
  if (sl.umur) ident.push(slotChip('c-vit', `Umur ${sl.umur.value} th${tr}`));
  if (sl.pekerjaan) ident.push(slotChip('c-vit', `Pekerjaan: ${esc(sl.pekerjaan.value)}${tr}`));
  if (sl.alamat) ident.push(slotChip('c-vit', `Alamat: ${esc(sl.alamat.value)}${tr}`));
  rows.push(['Identitas', ident]);
  const vit = [];
  if (sl.td) vit.push(slotChip('c-vit', `TD ${sl.td.sys}/${sl.td.dia}`));
  if (sl.suhu) vit.push(slotChip('c-vit', `Suhu ${sl.suhu.value} °C`));
  if (sl.nadi) vit.push(slotChip('c-vit', `Nadi ${sl.nadi.value}x/mnt`));
  if (sl.rr) vit.push(slotChip('c-vit', `RR ${sl.rr.value}x/mnt`));
  if (sl.spo2) vit.push(slotChip('c-vit', `SpO2 ${sl.spo2.value}%`));
  if (sl.bb) vit.push(slotChip('c-vit', `BB ${sl.bb.value} kg`));
  if (sl.tb) vit.push(slotChip('c-vit', `TB ${sl.tb.value} cm`));
  rows.push(['Tanda vital (disebut)', vit]);

  const pos = syms.filter((s) => symptomState(s) === 'pos');
  const neg = syms.filter((s) => symptomState(s) === 'neg');
  const ask = syms.filter((s) => symptomState(s) === 'off' && s.status === 'tanya');
  let ku = sl.keluhan_utama;
  if (ku && !pos.find((s) => s.id === ku.id)) ku = pos[0] ? { id: pos[0].id, label: pos[0].label, durasi: pos[0].durasi && pos[0].durasi.text } : null;
  const detail = (s) => {
    const bits = [];
    if (s.durasi) bits.push(s.durasi.text || s.durasi);
    if (s.karakteristik && s.karakteristik.length) bits.push(s.karakteristik.join(', '));
    return bits.length ? ` <small>(${esc(bits.join('; '))})</small>` : '';
  };
  rows.push(['Keluhan utama', ku ? [`<span class="ku">${esc(ku.label)}${ku.durasi ? ' · ' + esc(ku.durasi) : ''}</span>`] : []]);
  rows.push(['Gejala penyerta', pos.filter((s) => !ku || s.id !== ku.id).map((s) => slotChip('c-pos', esc(s.label) + detail(s) + (s.manual ? ' <small>(manual)</small>' : ''), 'sym|' + s.id))]);
  rows.push(['Disangkal', neg.map((s) => slotChip('c-neg', esc(s.label), 'sym|' + s.id))]);
  rows.push(['Ditanyakan, belum dijawab', ask.map((s) => slotChip('c-ask', esc(s.label)))]);
  rows.push(['Onset / durasi', sl.durasi.map((d) => slotChip('c-dur', `${esc(d.text)}${d.gejala ? ' → ' + esc(d.gejala) : ''}`, 'durasi|' + d.text))]);
  rows.push(['Lokasi', sl.lokasi.map((l) => slotChip('c-loc', esc(l), 'lokasi|' + l))]);
  rows.push(['Karakteristik', sl.karakteristik.map((c) => slotChip('c-pos', `${esc(c.text)} <small>(${esc(c.gejala)})</small>`, 'karakteristik|' + c.text))]);
  rows.push(['Faktor pencetus', sl.pencetus.map((p) => slotChip('c-dur', esc(p), 'pencetus|' + p))]);
  const rw = (r) => (r.status === 'negatif' ? 'Disangkal: ' : r.status === 'tanya' ? 'Ditanya: ' : '') + esc(r.label);
  rows.push(['Riwayat penyakit dahulu', sl.riwayat_dahulu.map((r) => slotChip('c-rw', rw(r), 'rd|' + r.id + r.status))]);
  rows.push(['Riwayat keluarga / kontak', sl.riwayat_keluarga.map((r) => slotChip('c-rw', rw(r), 'rk|' + r.id + r.status))]);
  rows.push(['Riwayat pengobatan', sl.obat.map((o) => slotChip('c-obat', (o.status === 'negatif' ? 'Tidak: ' : '') + esc(o.label), 'obat|' + o.id))]);
  rows.push(['Alergi', sl.alergi.map((a) => slotChip('c-alg', esc(a.status === 'positif' ? 'Alergi ' + a.text : a.text), 'alergi|' + a.text))]);
  rows.push(['Riwayat sosial', sl.sosial.map((o) => slotChip('c-sos', (o.status === 'negatif' ? 'Tidak ' : '') + esc(o.label), 'sosial|' + o.id))]);
  if (sl.gejala_lain && sl.gejala_lain.length) rows.push(['Gejala lain (NER)', sl.gejala_lain.map((g) => slotChip('c-ask', esc(g), 'gl|' + g))]);

  $('#slots').innerHTML = rows.map(([name, items]) =>
    `<div class="slot"><div class="slot-name">${esc(name)}</div><div class="slot-val">${items.length ? items.join('') : none}</div></div>`).join('');
}

// ----------------------------------------------------------------------------- validasi dokter
function allSymptoms() {
  const syms = ((S.analysis && S.analysis.symptoms) || []).map((s) => ({ ...s }));
  S.manual.forEach((id) => { if (!syms.find((s) => s.id === id)) syms.push({ id, label: symptomLabel(id), status: 'positif', manual: true }); });
  return syms;
}
function chipHtml(s) {
  const st = symptomState(s);
  const icon = st === 'pos' ? '✓' : st === 'neg' ? '✗' : '○';
  const sub = s.manual ? 'manual' : s.source === 'durasi' ? 'dari durasi' : s.source === 'indobert' ? 'IndoBERT' : s.durasi ? s.durasi.text : '';
  return `<span class="chip s-${st}" data-id="${esc(s.id)}" title="Klik untuk ubah status">${icon} ${esc(s.label)}${sub ? ` <span class="src">${esc(sub)}</span>` : ''}</span>`;
}
function renderValidation() {
  const syms = allSymptoms();
  const groups = { pos: [], ask: [], neg: [] };
  syms.forEach((s) => {
    const g = s.manual || s.status === 'positif' ? 'pos' : s.status === 'tanya' ? 'ask' : 'neg';
    groups[g].push(s);
  });
  $('#chipsPos').innerHTML = groups.pos.map(chipHtml).join('') || '<span class="empty">Belum ada gejala terdeteksi.</span>';
  $('#chipsAsk').innerHTML = groups.ask.map(chipHtml).join('') || '<span class="empty">Tidak ada.</span>';
  $('#chipsNeg').innerHTML = groups.neg.map(chipHtml).join('') || '<span class="empty">Tidak ada gejala yang disangkal (NegEx).</span>';
  const n = syms.filter((s) => symptomState(s) === 'pos').length;
  $('#readyCount').textContent = `${n} Gejala`;
}
function featureVector() {
  const v = {};
  allSymptoms().forEach((s) => {
    const st = symptomState(s);
    if (st === 'pos') v[s.id] = 1; else if (st === 'neg') v[s.id] = -1;
  });
  return v;
}
function cycleSymptom(id) {
  const s = allSymptoms().find((x) => x.id === id);
  if (!s) return;
  const next = { pos: 'neg', neg: 'off', off: 'pos' }[symptomState(s)];
  S.override[id] = next;
  rerenderAfterValidation();
}
function rerenderAfterValidation() {
  renderValidation();
  renderSlots();
  renderTranscript();
  if (S.prediction) schedulePredict();
}

// ----------------------------------------------------------------------------- langkah 2: prediksi
function parseNum(v) { const n = parseFloat(String(v || '').replace(',', '.')); return Number.isFinite(n) ? n : null; }
function readVitals() {
  const td = ($('#vTD').value || '').match(/(\d{2,3})\s*[/\\-]\s*(\d{2,3})/);
  return {
    td_sys: td ? +td[1] : null, td_dia: td ? +td[2] : null,
    suhu: parseNum($('#vSuhu').value), nadi: parseNum($('#vNadi').value),
    rr: parseNum($('#vRR').value), spo2: parseNum($('#vSpO2').value),
    bb: parseNum($('#vBB').value), tb: parseNum($('#vTB').value),
  };
}
function readIdentity() {
  return {
    no_rm: $('#iRM').value, nama: $('#iNama').value.trim(), jk: $('#iJK').value,
    umur: parseNum($('#iUmur').value), pekerjaan: $('#iKerja').value.trim(), alamat: $('#iAlamat').value.trim(),
  };
}

// ---- isi otomatis: kolom yang terisi dari transkrip/RME ikut diperbarui, kolom yang diketik dokter tidak ditimpa
const AUTO = {};        // id kolom -> nilai terakhir yang diisi otomatis
const AUTO_SRC = {};    // id kolom -> 'transkrip' | 'RME'
const VITAL_IDS = ['vTD', 'vSuhu', 'vNadi', 'vRR', 'vSpO2', 'vBB', 'vTB'];
const IDENT_IDS = ['iNama', 'iJK', 'iUmur', 'iKerja', 'iAlamat'];
function autoSet(id, val, src) {
  const el = $('#' + id);
  const v = val == null ? '' : String(val);
  const isAuto = id in AUTO;
  let changed = false;
  if (el.value === '' || (isAuto && el.value === AUTO[id])) {
    if (v === '') {
      if (isAuto) { changed = el.value !== ''; el.value = ''; delete AUTO[id]; delete AUTO_SRC[id]; }
    } else {
      changed = el.value !== v;
      el.value = v; AUTO[id] = v; AUTO_SRC[id] = src;
    }
  }
  paintSource(id);
  return changed;
}
function paintSource(id) {
  const el = $('#' + id);
  const auto = id in AUTO && el.value === AUTO[id];
  const src = auto ? AUTO_SRC[id] : el.value ? 'manual' : '';
  const b = $(`[data-src-for="${id}"]`);
  if (b) { b.textContent = src; b.className = 'src-badge' + (src ? ' s-' + src.toLowerCase() : ''); }
  el.classList.toggle('auto', auto && AUTO_SRC[id] === 'transkrip');
}
// ---- pasien tujuan penyimpanan: nama yang disebut/diketik menentukan pasiennya
const normName = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').split(/\s+/).filter(Boolean);
function sameName(a, b) {
  const x = normName(a), y = normName(b);
  if (!x.length || !y.length) return false;
  const [short, long] = x.length <= y.length ? [x, y] : [y, x];
  return short.every((w) => long.includes(w)); // "Budi" cocok dengan "Budi Santoso"
}
// { mode: 'selected' | 'existing' | 'new', pat }
function resolvePatient(name = $('#iNama').value.trim()) {
  const sel = currentPatient();
  if (!name || (sel && sameName(name, sel.nama))) return { mode: 'selected', pat: sel };
  const exact = S.patients.filter((p) => normName(p.nama).join(' ') === normName(name).join(' '));
  const match = exact.length === 1 ? exact[0] : null;
  return match ? { mode: 'existing', pat: match } : { mode: 'new', pat: null };
}
function syncAutoFields() {
  const sl = effSlots();
  const val = (x) => (x ? x.value : null);
  // nama ditentukan dulu (transkrip > ketikan dokter > pasien terpilih), lalu pasien tujuan
  autoSet('iNama', val(sl.nama) ?? (currentPatient() && currentPatient().nama), val(sl.nama) ? 'transkrip' : 'RME');
  const target = resolvePatient();
  S.target = target;
  const pat = target.pat;
  let vChanged = false;
  const vit = {
    vTD: sl.td ? `${sl.td.sys}/${sl.td.dia}` : null, vSuhu: val(sl.suhu), vNadi: val(sl.nadi),
    vRR: val(sl.rr), vSpO2: val(sl.spo2), vBB: val(sl.bb), vTB: val(sl.tb),
  };
  VITAL_IDS.forEach((id) => { if (autoSet(id, vit[id], 'transkrip')) vChanged = true; });

  // identitas lain: yang disebut di transkrip didahulukan, selain itu dari data RME pasien tujuan
  // (pasien baru -> tidak ada data RME, jadi kolom dari pasien template dikosongkan)
  const fromRme = { iJK: pat && pat.jk, iUmur: pat && pat.umur, iKerja: pat && pat.pekerjaan, iAlamat: pat && pat.alamat };
  const fromTr = { iJK: val(sl.jk), iUmur: val(sl.umur), iKerja: val(sl.pekerjaan), iAlamat: val(sl.alamat) };
  let iChanged = false;
  Object.keys(fromRme).forEach((id) => {
    const t = fromTr[id], r = fromRme[id];
    const has = (x) => x != null && x !== '';
    if (autoSet(id, has(t) ? t : has(r) ? r : null, has(t) ? 'transkrip' : 'RME')) iChanged = true;
  });
  const rmBadge = $('[data-src-for="iRM"]');
  if (target.mode === 'new') {
    $('#iRM').value = 'Baru (dibuat saat disimpan)';
    rmBadge.textContent = 'baru'; rmBadge.className = 'src-badge s-transkrip';
  } else {
    $('#iRM').value = pat ? pat.no_rm : '';
    rmBadge.textContent = pat ? 'RME' : ''; rmBadge.className = 'src-badge' + (pat ? ' s-rme' : '');
  }

  // keterangan pasien tujuan + peringatan bila transkrip berbeda dengan data RME
  const name = $('#iNama').value.trim();
  const sel = currentPatient();
  let note = '';
  if (target.mode === 'new') {
    note = `<div class="alert info"><b>Pasien baru:</b> "${esc(name)}" belum terdaftar. Saat disimpan, sistem membuat No. RM baru dengan identitas di atas (bukan memakai pasien ${esc(sel ? sel.no_rm + ' ' + sel.nama : 'terpilih')}).${$('#iJK').value ? '' : ' <b>Pilih jenis kelamin</b> sebelum menyimpan.'}</div>`;
  } else if (target.mode === 'existing') {
    note = `<div class="alert info">Nama "${esc(name)}" cocok dengan pasien terdaftar <b>${esc(pat.no_rm)} ${esc(pat.nama)}</b>. Rekam medis akan disimpan ke pasien ini.</div>`;
  }
  const diffs = [];
  if (pat) {
    if (fromTr.iUmur != null && pat.umur != null && Math.abs(fromTr.iUmur - pat.umur) > 1) diffs.push(`umur ${fromTr.iUmur} th (RME: ${pat.umur} th)`);
    if (fromTr.iJK && fromTr.iJK !== pat.jk) diffs.push(`jenis kelamin ${fromTr.iJK === 'L' ? 'laki-laki' : 'perempuan'} (RME: ${pat.jk === 'L' ? 'laki-laki' : 'perempuan'})`);
  }
  if (diffs.length) note += `<div class="alert warn">Transkrip menyebut ${esc(diffs.join('; '))}. Pastikan pasiennya sudah benar.</div>`;
  $('#identNote').innerHTML = note;
  updateTargetBadge();
  if (vChanged || iChanged) {
    updateImt();
    if (S.prediction) schedulePredict();
  }
}
function updateTargetBadge() {
  const t = S.target || resolvePatient();
  const el = $('#saveTarget');
  if (!el) return;
  el.innerHTML = t.mode === 'new'
    ? `Disimpan ke: <b>pasien baru "${esc($('#iNama').value.trim())}"</b>`
    : t.pat ? `Disimpan ke: <b>${esc(t.pat.no_rm)} ${esc(t.pat.nama)}</b>` : '';
}
function updateImt() {
  const v = readVitals();
  if (!v.bb || !v.tb) { $('#imt').textContent = '—'; return; }
  const b = v.bb / Math.pow(v.tb / 100, 2);
  const cat = b < 18.5 ? 'BB kurang' : b < 23 ? 'Normal' : b < 25 ? 'BB lebih' : b < 30 ? 'Obesitas I' : 'Obesitas II';
  $('#imt').textContent = `${b.toFixed(1)} kg/m² · ${cat}`;
}
function patientAge() {
  const u = parseNum($('#iUmur').value);
  if (u != null) return Math.round(u);
  const p = currentPatient();
  if (p && p.umur != null) return p.umur;
  const sl = effSlots();
  return sl.umur ? sl.umur.value : null;
}

let predTimer = null;
function schedulePredict() { clearTimeout(predTimer); predTimer = setTimeout(runPredict, 350); }
async function runPredict() {
  const fv = featureVector();
  if (!Object.values(fv).some((v) => v > 0)) { toast('Belum ada gejala positif yang divalidasi.', 'err'); return; }
  try {
    const r = await postJSON('/api/predict', {
      symptoms: fv, vitals: readVitals(), model: $('#selModel').value, use_prior: $('#chkPrior').checked,
      alergi: effSlots().alergi || [], umur: patientAge(), pasien_id: +$('#selPatient').value,
    });
    S.prediction = r;
    if (!S.selectedDx || S.selectedDx.source !== 'manual') {
      const keep = S.selectedDx && r.top.find((t) => t.id === S.selectedDx.id);
      const t = keep || r.top[0];
      S.selectedDx = { id: t.id, nama: t.nama, icd10: t.icd10, source: `CDSS peringkat ${r.top.indexOf(t) + 1}` };
      S.therapy = t.tatalaksana;
    }
    renderPrediction();
    renderTherapy();
  } catch (e) { toast('Prediksi gagal: ' + e.message, 'err'); }
}

function renderPrediction() {
  const r = S.prediction;
  if (!r) return;
  const alerts = [];
  (r.red_flags || []).forEach((f) => alerts.push(`<div class="alert ${f.level}">⚠ <b>Red flag:</b> ${esc(f.text)}</div>`));
  (r.peringatan || []).forEach((w) => alerts.push(`<div class="alert warn">${esc(w)}</div>`));
  if (r.catatan_vital && r.catatan_vital.length) alerts.push(`<div class="alert info">Fitur dari tanda vital: ${esc(r.catatan_vital.join('; '))}</div>`);
  $('#alerts').innerHTML = alerts.join('');
  $('#dxList').innerHTML = r.top.map((t, i) => {
    const maxAbs = Math.max(0.0001, ...t.shap.map((c) => Math.abs(c.phi)));
    const rows = t.shap.map((c) => {
      const w = (Math.abs(c.phi) / maxAbs) * 50;
      const lab = (c.value < 0 ? '✗ ' : '') + c.label;
      return `<div class="shap-row"><span title="${esc(lab)}">${esc(lab)}</span>
        <span class="shap-track"><span class="mid"></span><span class="val ${c.phi >= 0 ? 'pos' : 'neg'}" style="width:${w}%"></span></span>
        <span style="text-align:right">${c.phi >= 0 ? '+' : ''}${(c.phi * 100).toFixed(1)}%</span></div>`;
    }).join('');
    const sel = S.selectedDx && S.selectedDx.id === t.id ? ' selected' : '';
    return `<div class="dx${sel}" data-id="${esc(t.id)}" data-rank="${i + 1}">
      <div class="dx-top"><span class="dx-rank">${i + 1}</span>
        <span class="dx-name">${esc(t.nama)} <span class="icd">[${esc(t.icd10)}]</span></span>
        <span class="dx-prob">${pct(t.prob)}</span></div>
      <div class="bar"><div style="width:${(t.prob * 100).toFixed(1)}%"></div></div>
      <div class="dx-trig">Pemicu: ${t.pemicu.length ? esc(t.pemicu.join(', ').toLowerCase()) : '—'}</div>
      <button class="btn-link shap-toggle" data-shap="${i}">Penjelasan SHAP ▾</button>
      <div class="shap hidden" id="shap${i}">${rows || '<span class="empty">Tidak ada fitur aktif.</span>'}
        <div class="shap-note">Kontribusi tiap gejala (nilai Shapley) terhadap probabilitas diagnosis ini, dibanding pasien tanpa informasi gejala (${pct(t.base_prob)}). Hijau menaikkan, merah menurunkan. Metode: ${esc(r.explainer)}.</div></div>
    </div>`;
  }).join('');
  if (S.selectedDx && S.selectedDx.source === 'manual') $$('.dx').forEach((d) => d.classList.remove('selected'));
  const tag = `${r.model_name} (${r.version}) · ${r.elapsed_ms} ms`;
  $('#selModel').title = tag;
}

async function selectDx(id, source) {
  const r = S.prediction;
  const t = r && r.top.find((x) => x.id === id);
  if (t && source !== 'manual') {
    S.selectedDx = { id: t.id, nama: t.nama, icd10: t.icd10, source: `CDSS peringkat ${r.top.indexOf(t) + 1}` };
    S.therapy = t.tatalaksana;
    $('#selManualDx').value = '';
  } else {
    const d = S.kb.diseases.find((x) => x.id === id);
    S.selectedDx = { id, nama: d.nama, icd10: d.icd10, source: 'manual' };
    try {
      const res = await postJSON('/api/therapy', { id, alergi: effSlots().alergi || [], umur: patientAge() });
      S.therapy = res.tatalaksana;
    } catch (e) { toast(e.message, 'err'); }
  }
  renderPrediction();
  renderTherapy();
}

function renderTherapy() {
  const box = $('#therapy');
  const dx = S.selectedDx;
  if (!dx) { box.innerHTML = '<div class="empty">Pilih diagnosis kerja.</div>'; return; }
  if (dx.id === '__other') {
    box.innerHTML = `<div class="tx-box"><h4>${esc(dx.nama || 'Diagnosis lain')}</h4><p>Tidak ada template PPK untuk diagnosis ini. Tuliskan terapi pada catatan dokter.</p></div>
      <div class="field"><label>Nama diagnosis &amp; ICD-10:</label><div class="row-inline"><input id="otherDxName" placeholder="Nama diagnosis" value="${esc(dx.nama || '')}"><input id="otherDxIcd" placeholder="ICD-10" style="max-width:110px" value="${esc(dx.icd10 || '')}"></div></div>`;
    $('#otherDxName').oninput = (e) => { S.selectedDx.nama = e.target.value; };
    $('#otherDxIcd').oninput = (e) => { S.selectedDx.icd10 = e.target.value; };
    return;
  }
  const t = S.therapy;
  if (!t) { box.innerHTML = '<div class="empty">Template terapi tidak tersedia.</div>'; return; }
  const warn = (t.peringatan || []).map((w) => `<div class="alert warn">${esc(w)}</div>`).join('');
  const rows = t.farmasi.map((it, i) => `<tr>
      <td><input type="checkbox" data-rx="${i}" ${it.checked ? 'checked' : ''}></td>
      <td>${esc(it.nama)}${it.catatan ? `<span class="note">${esc(it.catatan)}</span>` : ''}${it.alergi ? `<span class="alg">⚠ ${esc(it.alergi)}</span>` : ''}</td>
      <td><input type="text" data-dose="${i}" value="${esc(it.dosis)}"></td>
      <td><input type="text" data-dur="${i}" value="${esc(it.durasi)}" style="min-width:90px"></td></tr>`).join('');
  const list = (arr) => `<ul>${(arr || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
  box.innerHTML = `<div class="tx-box"><h4><span>${esc(t.nama)}</span><span class="icd">${esc(t.icd10)}</span></h4><p>${esc(t.non_farmakologi)}</p>
      <p class="small muted" style="margin-top:6px">Sumber diagnosis kerja: ${esc(dx.source)}</p></div>
    ${warn}
    <div class="tx-label">Paket Terapi Farmasi Standar:</div>
    ${t.farmasi.length ? `<div class="rx-wrap"><table class="rx"><thead><tr><th>Pilih</th><th>Nama Obat &amp; Sediaan</th><th>Dosis &amp; Aturan Pakai</th><th>Durasi</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<div class="empty">Tidak ada paket obat standar untuk diagnosis ini (lihat pemeriksaan penunjang / rujukan).</div>'}
    <div class="tx-cols mt">
      <div><div class="tx-label">Pemeriksaan penunjang</div>${list(t.pemeriksaan_penunjang)}</div>
      <div><div class="tx-label">Edukasi pasien</div>${list(t.edukasi)}</div>
      <div><div class="tx-label">Kriteria rujukan</div>${list(t.rujukan)}</div>
    </div>
    <p class="small muted">${esc(t.sumber || '')}</p>`;
  $$('[data-rx]', box).forEach((el) => { el.onchange = () => { t.farmasi[+el.dataset.rx].checked = el.checked; }; });
  $$('[data-dose]', box).forEach((el) => { el.oninput = () => { t.farmasi[+el.dataset.dose].dosis = el.value; }; });
  $$('[data-dur]', box).forEach((el) => { el.oninput = () => { t.farmasi[+el.dataset.dur].durasi = el.value; }; });
}

// ----------------------------------------------------------------------------- simpan RME
async function saveRecord() {
  if (!S.selectedDx || (S.selectedDx.id === '__other' && !S.selectedDx.nama)) { toast('Pilih / isi diagnosis kerja dulu.', 'err'); return; }
  if (!$('#chkVerify').checked) { toast('Centang pernyataan verifikasi dokter sebelum menyimpan.', 'err'); return; }
  const target = resolvePatient();
  if (target.mode === 'new' && !$('#iJK').value) {
    toast('Pasien baru: pilih jenis kelamin di kartu Identitas Pasien dulu.', 'err');
    $('#iJK').focus();
    return;
  }
  const sl = effSlots();
  const fv = featureVector();
  const ku = sl.keluhan_utama;
  const t = S.therapy;
  const rec = {
    pasien_id: target.pat ? target.pat.id : null, pasien_baru: target.mode === 'new', dokter_id: +$('#selDoctor').value,
    transkrip: S.finalText,
    keluhan_utama: ku ? ku.label + (ku.durasi ? ' ' + ku.durasi : '') : '',
    slots: sl,
    gejala: Object.fromEntries(Object.entries(fv).map(([k, v]) => [k, { label: symptomLabel(k), status: v > 0 ? 'ada' : 'disangkal' }])),
    vital: readVitals(),
    identitas: readIdentity(),
    prediksi: S.prediction ? { model: S.prediction.model_name, versi: S.prediction.version, top: S.prediction.top.map((x) => ({ id: x.id, nama: x.nama, icd10: x.icd10, prob: x.prob })) } : {},
    model: S.prediction ? S.prediction.model_name : '',
    diagnosis_kerja: S.selectedDx.nama, icd10: S.selectedDx.icd10 || '', sumber_diagnosis: S.selectedDx.source,
    terapi: t && S.selectedDx.id !== '__other' ? {
      non_farmakologi: t.non_farmakologi, farmasi: t.farmasi.filter((x) => x.checked).map((x) => ({ nama: x.nama, dosis: x.dosis, durasi: x.durasi })),
      pemeriksaan_penunjang: t.pemeriksaan_penunjang, edukasi: t.edukasi, rujukan: t.rujukan,
    } : {},
    catatan: $('#doctorNote').value,
    divalidasi: true,
  };
  try {
    const r = await postJSON('/api/records', rec);
    toast(`Tersimpan ke RME #${r.id} · ${r.pasien_baru ? 'pasien BARU ' : ''}${r.no_rm}. Lihat di "Buka SIMRS", atau klik "Sesi Baru" untuk pasien berikutnya.`, 'ok');
    // daftar pasien diperbarui (pasien baru / data master yang dilengkapi), lalu pasien tujuan dipilih
    S.patients = await api('/api/patients');
    fillPatients(r.pasien_id);
    renderSlots();
    syncAutoFields();
  } catch (e) { toast('Gagal menyimpan: ' + e.message, 'err'); }
}

function resetSession() {
  if (REC.running) stopRecording();
  EPOCH++;
  Object.assign(S, { finalText: '', interim: {}, browserInterim: '', fullText: '', finalLen: 0, analysis: null, override: {}, manual: [], removed: new Set(), prediction: null, selectedDx: null, therapy: null });
  ['#doctorNote', '#manualText'].concat([...VITAL_IDS, ...IDENT_IDS].map((id) => '#' + id)).forEach((s) => { $(s).value = ''; });
  Object.keys(AUTO).forEach((k) => { delete AUTO[k]; delete AUTO_SRC[k]; });
  syncAutoFields();
  $('#chkVerify').checked = false;
  $('#selManualDx').value = '';
  $('#timer').textContent = '00:00';
  $('#procTime').textContent = 'Waktu Proses: 0.00 detik';
  $('#alerts').innerHTML = '';
  $('#dxList').innerHTML = '<div class="empty">Jalankan prediksi dari Langkah 1.</div>';
  $('#therapy').innerHTML = '<div class="empty">Pilih diagnosis kerja.</div>';
  updateImt();
  renderTranscript(); renderSlots(); renderValidation();
  showStep(1);
}

// ----------------------------------------------------------------------------- modal
function openModal(title, html) {
  $('#modalTitle').textContent = title;
  $('#modalBody').innerHTML = html;
  $('#modal').classList.remove('hidden');
}
const closeModal = () => $('#modal').classList.add('hidden');

async function showHistory() {
  try {
    const rows = await api('/api/records');
    openModal('Riwayat Anamnesis (RME)', rows.length ? `<table><thead><tr><th>#</th><th>Waktu</th><th>Pasien</th><th>Keluhan utama</th><th>Diagnosis kerja</th><th>Dokter</th></tr></thead><tbody>${
      rows.map((r) => `<tr class="click" data-rid="${r.id}"><td>${r.id}</td><td>${esc(r.waktu.replace('T', ' '))}</td><td>[${esc(r.no_rm)}] ${esc(r.pasien)}</td><td>${esc(r.keluhan_utama)}</td><td>${esc(r.diagnosis_kerja)} <span class="icd">${esc(r.icd10)}</span></td><td>${esc(r.dokter)}</td></tr>`).join('')
    }</tbody></table>` : '<div class="empty">Belum ada rekam medis tersimpan.</div>');
    $$('[data-rid]', $('#modalBody')).forEach((tr) => { tr.onclick = () => showRecord(+tr.dataset.rid); });
  } catch (e) { toast(e.message, 'err'); }
}
async function showRecord(id) {
  const r = await api('/api/records/' + id);
  const g = Object.values(r.gejala || {});
  const rx = (r.terapi && r.terapi.farmasi) || [];
  const v = r.vital || {};
  const idn = r.identitas || {};
  openModal(`RME #${r.id} · ${r.pasien}`, `
    <p><b>${esc(r.no_rm)}</b> · ${esc(r.jk)}${(idn.umur ?? r.umur) != null ? ', ' + esc(idn.umur ?? r.umur) + ' th' : ''} · ${esc(r.waktu.replace('T', ' '))} · ${esc(r.dokter)}</p>
    <p><b>Pekerjaan:</b> ${esc(idn.pekerjaan || r.pekerjaan || '-')} · <b>Alamat:</b> ${esc(idn.alamat || r.alamat || '-')}</p>
    <p><b>Keluhan utama:</b> ${esc(r.keluhan_utama || '-')}</p>
    <p><b>Gejala:</b> ${g.map((x) => `${esc(x.label)} (${esc(x.status)})`).join(', ') || '-'}</p>
    <p><b>Tanda vital:</b> TD ${v.td_sys ?? '-'}/${v.td_dia ?? '-'} · Suhu ${v.suhu ?? '-'} · Nadi ${v.nadi ?? '-'} · RR ${v.rr ?? '-'} · SpO2 ${v.spo2 ?? '-'} · BB ${v.bb ?? '-'} · TB ${v.tb ?? '-'}</p>
    <p><b>Diagnosis kerja:</b> ${esc(r.diagnosis_kerja)} [${esc(r.icd10)}] <span class="muted">(${esc(r.sumber_diagnosis)}; model ${esc(r.model || '-')})</span></p>
    <p><b>Terapi:</b></p><ul>${rx.map((x) => `<li>${esc(x.nama)} — ${esc(x.dosis)} (${esc(x.durasi)})</li>`).join('') || '<li>-</li>'}</ul>
    <p><b>Catatan dokter:</b> ${esc(r.catatan || '-')}</p>
    <details><summary>Transkrip lengkap</summary><p style="white-space:pre-wrap">${esc(r.transkrip)}</p></details>
    <p><button class="btn-link" id="backHist">← kembali ke daftar</button> · <a class="btn-link" href="/simrs#/rm/${r.id}" target="_blank">Buka dokumen lengkap di SIMRS ↗</a></p>`);
  $('#backHist').onclick = showHistory;
}

async function showModelInfo() {
  try {
    const rep = await api('/api/model_report');
    const rows = Object.entries(rep.models || {}).map(([k, m]) => `<tr><td><b>${esc(m.name)}</b></td>
      <td>${m.cv.top1.mean.toFixed(3)} ± ${m.cv.top1.std.toFixed(3)}</td><td>${m.test.top1.toFixed(3)}</td><td>${m.test.top3.toFixed(3)}</td>
      <td>${m.test.macro_f1.toFixed(3)}</td><td>${m.external_cases ? m.external_cases.top3.toFixed(3) + ` (n=${m.external_cases.n})` : '—'}</td>
      <td>${m.confusion_png ? `<a href="/models/${esc(m.confusion_png)}" target="_blank">lihat</a>` : '—'}</td></tr>`).join('');
    const d = rep.data || {};
    openModal('Info Model CDSS', `
      <p class="small">Dilatih: ${esc(rep.trained_at)} · ${d.n_train} data latih, ${d.n_test} data uji · ${(d.features || []).length} fitur gejala · ${(d.classes || []).length} penyakit · vignette dokter: ${d.n_case_vignettes || 0}</p>
      <table><thead><tr><th>Model</th><th>CV Top-1</th><th>Uji Top-1</th><th>Uji Top-3</th><th>Macro-F1</th><th>Kasus dokter Top-3</th><th>Confusion</th></tr></thead><tbody>${rows}</tbody></table>
      <div class="alert warn mt">Data latih adalah vignette <b>sintetis</b> dari matriks gejala × penyakit (data/penyakit_ppk.json). Angka di atas mengukur kemampuan model mempelajari matriks tersebut, <b>bukan akurasi klinis</b>. Tambahkan vignette kasus yang divalidasi dokter di data/vignette_kasus.csv untuk uji eksternal.</div>`);
  } catch (e) { toast(e.message, 'err'); }
}

function showAddPatient() {
  openModal('Pasien Baru', `<div class="form">
    <div class="field"><label>Nama lengkap</label><input id="npNama"></div>
    <div class="field"><label>Jenis kelamin</label><select id="npJk"><option value="L">Laki-laki</option><option value="P">Perempuan</option></select></div>
    <div class="field"><label>Tanggal lahir</label><input id="npTgl" type="date"></div>
    <div class="field"><label>Pekerjaan</label><input id="npKerja"></div>
    <div class="field"><label>Alamat</label><input id="npAlamat"></div>
    <div class="field"><label>No. HP</label><input id="npHp" inputmode="tel"></div>
    <button class="btn btn-primary" id="npSave">Simpan pasien</button></div>`);
  // bantu isi dari transkrip bila sudah disebut
  const sl = effSlots();
  if (sl.nama) $('#npNama').value = sl.nama.value;
  if (sl.jk) $('#npJk').value = sl.jk.value;
  if (sl.pekerjaan) $('#npKerja').value = sl.pekerjaan.value;
  if (sl.alamat) $('#npAlamat').value = sl.alamat.value;
  $('#npSave').onclick = async () => {
    try {
      const r = await postJSON('/api/patients', {
        nama: $('#npNama').value, jk: $('#npJk').value, tgl_lahir: $('#npTgl').value || null,
        pekerjaan: $('#npKerja').value, alamat: $('#npAlamat').value, no_hp: $('#npHp').value,
      });
      S.patients = await api('/api/patients');
      fillPatients(r.patient.id);
      closeModal();
      renderSlots();
      syncAutoFields();
      toast(`Pasien ${r.patient.no_rm} ditambahkan.`, 'ok');
    } catch (e) { toast(e.message, 'err'); }
  };
}

// ----------------------------------------------------------------------------- navigasi & event
function showStep(n) {
  $$('.step').forEach((b) => b.classList.toggle('active', b.dataset.step === String(n)));
  $('#step1').classList.toggle('hidden', n !== 1);
  $('#step2').classList.toggle('hidden', n !== 2);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function bindUI() {
  $('#btnMic').onclick = () => (REC.running ? stopRecording() : startRecording());
  $$('.seg-toggle button').forEach((b) => {
    b.onclick = () => {
      if (b.dataset.engine === 'browser' && !(window.SpeechRecognition || window.webkitSpeechRecognition)) {
        toast('Browser ini tidak mendukung Web Speech API (gunakan Chrome/Edge).', 'err');
        return;
      }
      S.engine = b.dataset.engine;
      $$('.seg-toggle button').forEach((x) => x.classList.toggle('active', x === b));
      $('#sttTag').textContent = S.engine === 'whisper' ? `Whisper ${(S.status && S.status.stt.model) || ''} (ID)` : 'Web Speech (id-ID)';
      if (S.engine === 'browser') toast('Mode Browser: audio dikirim ke server Google (butuh internet) dan tanpa tanda baca — deteksi tanya-jawab kurang akurat.');
    };
  });
  $('#btnProcessManual').onclick = async () => {
    const f = $('#fileAudio').files[0];
    const txt = $('#manualText').value.trim();
    if (!f && !txt) { toast('Pilih file audio atau ketik keluhan dulu.', 'err'); return; }
    if (f) {
      const fd = new FormData();
      fd.append('file', f);
      setRecStatus(`Memproses file ${f.name}…`);
      $('#btnProcessManual').disabled = true;
      try {
        const r = await api('/api/transcribe_file', { method: 'POST', body: fd });
        appendFinal(r.text, false);
        $('#procTime').textContent = `Waktu Proses: ${Number(r.elapsed).toFixed(2)} detik (audio ${r.duration} dtk)`;
        setRecStatus('File selesai diproses.');
      } catch (e) { toast('Gagal memproses file: ' + e.message, 'err'); setRecStatus('Gagal memproses file.'); }
      $('#btnProcessManual').disabled = false;
      $('#fileAudio').value = '';
    }
    if (txt) { appendFinal(txt, false); $('#manualText').value = ''; }
  };
  $('#btnEdit').onclick = () => {
    const ed = $('#transcriptEdit');
    if (ed.classList.contains('hidden')) {
      if (REC.running) { toast('Hentikan rekaman dulu sebelum mengedit.', 'err'); return; }
      ed.value = S.finalText;
      ed.classList.remove('hidden');
      $('#transcript').classList.add('hidden');
      $('#btnEdit').textContent = 'Selesai edit';
    } else {
      S.finalText = ed.value.trim();
      S.interim = {};
      ed.classList.add('hidden');
      $('#transcript').classList.remove('hidden');
      $('#btnEdit').textContent = 'Edit transkrip';
      scheduleAnalyze(0);
    }
  };
  $('#btnCopy').onclick = () => navigator.clipboard.writeText(S.finalText).then(() => toast('Transkrip disalin.', 'ok'), () => toast('Gagal menyalin.', 'err'));
  $('#btnClear').onclick = () => { if (confirmTwice('clear', 'Hapus transkrip & hasil ekstraksi?')) { EPOCH++; S.finalText = ''; S.interim = {}; S.browserInterim = ''; S.override = {}; S.manual = []; S.removed = new Set(); restartCapture(); scheduleAnalyze(0); toast('Transkrip dihapus.', 'ok'); } };
  $('#btnNewSession').onclick = () => { if (!S.finalText || confirmTwice('new', 'Mulai sesi baru (data sesi ini dibuang)?')) { resetSession(); toast('Sesi baru dimulai.', 'ok'); } };

  $('#slots').onclick = (e) => {
    const k = e.target.dataset && e.target.dataset.rm;
    if (!k) return;
    if (k.startsWith('sym|')) { S.override[k.slice(4)] = 'off'; rerenderAfterValidation(); return; }
    S.removed.add(k);
    renderSlots();
  };
  ['#chipsPos', '#chipsAsk', '#chipsNeg'].forEach((s) => {
    $(s).onclick = (e) => { const c = e.target.closest('.chip'); if (c) cycleSymptom(c.dataset.id); };
  });
  $('#btnCheckAll').onclick = () => {
    allSymptoms().filter((s) => s.status === 'positif' || s.manual).forEach((s) => { S.override[s.id] = 'pos'; });
    rerenderAfterValidation();
  };
  $('#btnAddSymptom').onclick = () => {
    const id = $('#selAddSymptom').value;
    if (!id) return;
    if (!allSymptoms().find((s) => s.id === id)) S.manual.push(id);
    S.override[id] = 'pos';
    $('#selAddSymptom').value = '';
    rerenderAfterValidation();
  };
  $('#btnPredict').onclick = () => {
    if (!Object.values(featureVector()).some((v) => v > 0)) { toast('Validasi minimal 1 gejala positif dulu.', 'err'); return; }
    showStep(2);
    syncAutoFields();
    runPredict();
  };
  $$('.step').forEach((b) => { b.onclick = () => { if (b.dataset.step === '2') syncAutoFields(); showStep(+b.dataset.step); }; });
  $('#btnBack').onclick = () => showStep(1);
  VITAL_IDS.forEach((id) => { $('#' + id).oninput = () => { paintSource(id); updateImt(); if (S.prediction) schedulePredict(); }; });
  let identTimer = null;
  IDENT_IDS.forEach((id) => {
    const h = () => {
      paintSource(id);
      if (id === 'iUmur' && S.prediction) schedulePredict();
      // nama/JK menentukan pasien tujuan -> hitung ulang (ditunda sedikit saat mengetik)
      if (id === 'iNama' || id === 'iJK') { clearTimeout(identTimer); identTimer = setTimeout(syncAutoFields, 300); }
    };
    $('#' + id).oninput = h;
    $('#' + id).onchange = h;
  });
  $('#selModel').onchange = () => { if (S.prediction) runPredict(); };
  $('#chkPrior').onchange = () => { if (S.prediction) runPredict(); };
  $('#dxList').onclick = (e) => {
    const tg = e.target.closest('[data-shap]');
    if (tg) { $('#shap' + tg.dataset.shap).classList.toggle('hidden'); return; }
    const card = e.target.closest('.dx');
    if (card) selectDx(card.dataset.id, 'cdss');
  };
  $('#selManualDx').onchange = (e) => {
    const v = e.target.value;
    if (!v) { if (S.prediction) selectDx(S.prediction.top[0].id, 'cdss'); return; }
    if (v === '__other') { S.selectedDx = { id: '__other', nama: '', icd10: '', source: 'manual' }; S.therapy = null; renderPrediction(); renderTherapy(); return; }
    selectDx(v, 'manual');
  };
  $('#btnSave').onclick = saveRecord;
  $('#btnHistory').onclick = showHistory;
  $('#btnModelInfo').onclick = showModelInfo;
  $('#btnAddPatient').onclick = showAddPatient;
  $('#selPatient').onchange = () => { renderSlots(); syncAutoFields(); if (S.prediction) runPredict(); };
  $('#modalClose').onclick = closeModal;
  $('#modal').onclick = (e) => { if (e.target.id === 'modal') closeModal(); };
}

async function init() {
  paintIcons();
  bindUI();
  startClock();
  try {
    const [kb, pats, docs] = await Promise.all([api('/api/kb'), api('/api/patients'), api('/api/doctors')]);
    Object.assign(S, { kb, patients: pats, doctors: docs });
    // ?pasien=ID dari tombol "Mulai anamnesis" di SIMRS
    const qp = new URLSearchParams(location.search).get('pasien');
    fillPatients(qp && pats.find((p) => String(p.id) === qp) ? qp : undefined);
    fillDoctors(); fillSymptomSelect(); fillManualDx();
  } catch (e) { toast('Gagal memuat data awal: ' + e.message, 'err'); }
  await refreshStatus();
  renderSlots();
  renderValidation();
  syncAutoFields();
}
document.addEventListener('DOMContentLoaded', init);
