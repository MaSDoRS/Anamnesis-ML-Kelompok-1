'use strict';
/* SIMRS sederhana: dashboard, data pasien, rekam medis (SOAP) dan dokter.
   Membaca data yang sama dengan halaman anamnesis (SQLite lewat /api). Tanpa library eksternal. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const dash = (v) => (v == null || v === '' ? '-' : esc(v));

const SVG = (p) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
const ICONS = {
  chart: SVG('<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>'),
  user: SVG('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>'),
  usercheck: SVG('<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M16 11l2 2 4-4"/>'),
  file: SVG('<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/>'),
  mic: SVG('<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8"/>'),
};
const paintIcons = (root = document) => $$('[data-ico]', root).forEach((el) => { el.innerHTML = ICONS[el.dataset.ico] || ''; });

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let d;
  try { d = await r.json(); } catch { d = { ok: false, error: `HTTP ${r.status}` }; }
  if (!r.ok || (d && d.ok === false)) throw new Error((d && d.error) || `HTTP ${r.status}`);
  return d;
}
const sendJSON = (method, p, b) => api(p, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });

let toastTimer;
function toast(msg, kind = '') {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast ' + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), kind === 'err' ? 6000 : 3000);
}
function openModal(title, html) { $('#modalTitle').textContent = title; $('#modalBody').innerHTML = html; $('#modal').classList.remove('hidden'); }
const closeModal = () => $('#modal').classList.add('hidden');

const BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];
function fmtDate(iso, withTime = true) {
  if (!iso) return '-';
  const [d, t] = String(iso).split('T');
  const [y, m, dd] = d.split('-');
  return `${+dd} ${BULAN[+m - 1]} ${y}${withTime && t ? ' ' + t.slice(0, 5) : ''}`;
}
const jkBadge = (jk) => (jk ? `<span class="jk ${esc(jk)}">${jk === 'L' ? 'L' : 'P'}</span>` : '-');
const jkText = (jk) => (jk === 'L' ? 'Laki-laki' : jk === 'P' ? 'Perempuan' : '-');
const view = () => $('#view');
// pasien baru dari anamnesis hanya menyebut umur -> tanggal lahir adalah perkiraan
const birth = (p) => (p.tgl_lahir ? fmtDate(p.tgl_lahir, false) + (p.tgl_lahir_perkiraan ? ' <span class="muted small">(perkiraan dari umur)</span>' : '') : '-');

// ----------------------------------------------------------------------------- router
const ROUTES = {
  dashboard: () => renderDashboard(),
  pasien: (id) => (id ? renderPatient(+id) : renderPatients()),
  rm: (id) => (id ? renderRecord(+id) : renderRecords()),
  dokter: () => renderDoctors(),
};
async function route() {
  const [, page = 'dashboard', id] = (location.hash || '#/dashboard').split('/');
  const fn = ROUTES[page] || ROUTES.dashboard;
  $$('.side a[data-nav]').forEach((a) => a.classList.toggle('active', a.dataset.nav === page));
  view().innerHTML = '<div class="empty">Memuat…</div>';
  try { await fn(id); } catch (e) { view().innerHTML = `<div class="alert tinggi">Gagal memuat: ${esc(e.message)}</div>`; }
  window.scrollTo(0, 0);
}

// ----------------------------------------------------------------------------- dashboard
async function renderDashboard() {
  const [st, recent] = await Promise.all([api('/api/stats'), api('/api/records?limit=6')]);
  const days = [];
  for (let i = 6; i >= 0; i--) {
    const d = new Date(); d.setDate(d.getDate() - i);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    days.push({ key, n: (st.per_hari.find((x) => x.tanggal === key) || {}).n || 0 });
  }
  const maxN = Math.max(1, ...days.map((d) => d.n));
  const maxDx = Math.max(1, ...st.top_diagnosis.map((d) => d.n));
  view().innerHTML = `
    <div class="page-head"><h1>Dashboard</h1><span class="muted small">${fmtDate(new Date().toISOString().slice(0, 10), false)}</span></div>
    <div class="stats">
      <div class="stat"><div class="n">${st.pasien}</div><div class="l">Pasien terdaftar</div></div>
      <div class="stat"><div class="n">${st.kunjungan}</div><div class="l">Total rekam medis</div></div>
      <div class="stat"><div class="n">${st.kunjungan_hari_ini}</div><div class="l">Kunjungan hari ini</div></div>
      <div class="stat"><div class="n">${st.dokter}</div><div class="l">Dokter</div></div>
    </div>
    <div class="grid-2">
      <section class="card"><div class="card-head"><h2>Kunjungan 7 hari terakhir</h2></div>
        <div class="bars">${days.map((d) => `<div class="b"><span class="v">${d.n || ''}</span><div style="height:${(d.n / maxN) * 100}%"></div><span>${+d.key.slice(8)}/${+d.key.slice(5, 7)}</span></div>`).join('')}</div>
      </section>
      <section class="card"><div class="card-head"><h2>5 diagnosis terbanyak</h2></div>
        ${st.top_diagnosis.length ? st.top_diagnosis.map((d) => `<div style="margin:8px 0"><div class="row-inline" style="justify-content:space-between"><span>${esc(d.nama)} <span class="icd">${esc(d.icd10)}</span></span><b>${d.n}</b></div><div class="hbar"><div style="width:${(d.n / maxDx) * 100}%"></div></div></div>`).join('') : '<div class="empty">Belum ada data.</div>'}
      </section>
    </div>
    <section class="card"><div class="card-head"><h2>Rekam medis terbaru</h2><a class="btn-link" href="#/rm">Lihat semua →</a></div>
      ${recordsTable(recent)}
    </section>`;
  bindRecordRows();
}

function recordsTable(rows, { showPatient = true } = {}) {
  if (!rows.length) return '<div class="empty">Belum ada rekam medis. Simpan anamnesis dari halaman CDSS terlebih dahulu.</div>';
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>No.</th><th>Waktu</th>${showPatient ? '<th>Pasien</th>' : ''}<th>Keluhan utama</th><th>Diagnosis kerja</th><th>Dokter</th></tr></thead><tbody>
    ${rows.map((r) => `<tr class="click" data-rid="${r.id}"><td>#${r.id}</td><td>${fmtDate(r.waktu)}</td>
      ${showPatient ? `<td>${jkBadge(r.jk)} ${esc(r.pasien)}<div class="muted small">${esc(r.no_rm)}</div></td>` : ''}
      <td>${dash(r.keluhan_utama)}</td><td>${esc(r.diagnosis_kerja)} <span class="icd">${esc(r.icd10)}</span></td><td>${esc(r.dokter)}</td></tr>`).join('')}
  </tbody></table></div>`;
}
function bindRecordRows(root = view()) {
  $$('[data-rid]', root).forEach((tr) => { tr.onclick = () => { location.hash = `#/rm/${tr.dataset.rid}`; }; });
}

// ----------------------------------------------------------------------------- pasien
async function renderPatients() {
  const pats = await api('/api/patients');
  view().innerHTML = `
    <div class="page-head"><h1>Data Pasien</h1><button class="btn btn-primary" id="btnNewP">+ Pasien Baru</button></div>
    <div class="toolbar"><input id="qP" placeholder="Cari nama, No. RM, alamat, pekerjaan…"><span class="muted small" id="countP"></span></div>
    <div id="tblP"></div>`;
  const draw = () => {
    const q = $('#qP').value.trim().toLowerCase();
    const rows = pats.filter((p) => !q || [p.nama, p.no_rm, p.alamat, p.pekerjaan, p.no_hp].some((x) => (x || '').toLowerCase().includes(q)));
    $('#countP').textContent = `${rows.length} dari ${pats.length} pasien`;
    $('#tblP').innerHTML = rows.length ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>No. RM</th><th>Nama</th><th>JK</th><th>Umur</th><th>Pekerjaan</th><th>Alamat</th><th>Kunjungan</th><th>Terakhir</th></tr></thead><tbody>
      ${rows.map((p) => `<tr class="click" data-pid="${p.id}"><td><b>${esc(p.no_rm)}</b></td><td>${esc(p.nama)}</td><td>${jkBadge(p.jk)}</td>
        <td>${p.umur != null ? p.umur + ' th' : '-'}</td><td>${dash(p.pekerjaan)}</td><td>${dash(p.alamat)}</td><td>${p.kunjungan}</td>
        <td>${p.kunjungan_terakhir ? fmtDate(p.kunjungan_terakhir, false) : '-'}</td></tr>`).join('')}
      </tbody></table></div>` : '<div class="empty">Tidak ada pasien yang cocok.</div>';
    $$('[data-pid]').forEach((tr) => { tr.onclick = () => { location.hash = `#/pasien/${tr.dataset.pid}`; }; });
  };
  $('#qP').oninput = draw;
  $('#btnNewP').onclick = () => patientForm(null);
  draw();
}

function patientForm(p) {
  openModal(p ? `Ubah Data Pasien ${p.no_rm}` : 'Pasien Baru', `<div class="form-grid">
    <div class="field full"><label>Nama lengkap *</label><input id="fNama" value="${esc(p && p.nama)}"></div>
    <div class="field"><label>Jenis kelamin *</label><select id="fJk"><option value="L">Laki-laki</option><option value="P">Perempuan</option></select></div>
    <div class="field"><label>Tanggal lahir</label><input id="fTgl" type="date" value="${esc(p && p.tgl_lahir)}"></div>
    <div class="field"><label>Pekerjaan</label><input id="fKerja" value="${esc(p && p.pekerjaan)}"></div>
    <div class="field"><label>No. HP</label><input id="fHp" inputmode="tel" value="${esc(p && p.no_hp)}"></div>
    <div class="field full"><label>Alamat</label><input id="fAlamat" value="${esc(p && p.alamat)}"></div>
    <div class="full"><button class="btn btn-primary" id="fSave">Simpan</button></div></div>`);
  if (p) $('#fJk').value = p.jk;
  $('#fSave').onclick = async () => {
    const body = { nama: $('#fNama').value, jk: $('#fJk').value, tgl_lahir: $('#fTgl').value || null,
      pekerjaan: $('#fKerja').value, no_hp: $('#fHp').value, alamat: $('#fAlamat').value };
    try {
      const r = p ? await sendJSON('PUT', `/api/patients/${p.id}`, body) : await sendJSON('POST', '/api/patients', body);
      closeModal();
      toast(p ? 'Data pasien diperbarui.' : `Pasien ${r.patient.no_rm} ditambahkan.`, 'ok');
      if (location.hash === `#/pasien/${r.patient.id}`) route(); else location.hash = `#/pasien/${r.patient.id}`;
    } catch (e) { toast(e.message, 'err'); }
  };
}

async function renderPatient(id) {
  const [p, recs] = await Promise.all([api(`/api/patients/${id}`), api(`/api/records?pasien_id=${id}`)]);
  view().innerHTML = `
    <div class="crumb"><a href="#/pasien">Data Pasien</a> / ${esc(p.no_rm)}</div>
    <div class="page-head"><h1>${esc(p.nama)}</h1>
      <div class="row-inline"><button class="btn btn-outline" id="btnEditP">Ubah data</button>
      <a class="btn btn-primary" href="/?pasien=${p.id}" style="text-decoration:none"><span class="ico" data-ico="mic"></span>Mulai anamnesis</a></div></div>
    <section class="card"><div class="card-head"><h2>Identitas Pasien</h2></div>
      <div class="info-grid">
        <span class="k">No. RM</span><span><b>${esc(p.no_rm)}</b></span>
        <span class="k">Jenis kelamin</span><span>${jkText(p.jk)}</span>
        <span class="k">Tanggal lahir</span><span>${birth(p)}</span>
        <span class="k">Umur</span><span>${p.umur != null ? p.umur + ' tahun' : '-'}</span>
        <span class="k">Pekerjaan</span><span>${dash(p.pekerjaan)}</span>
        <span class="k">No. HP</span><span>${dash(p.no_hp)}</span>
        <span class="k">Alamat</span><span>${dash(p.alamat)}</span>
        <span class="k">Terdaftar</span><span>${fmtDate(p.dibuat)}</span>
      </div>
    </section>
    <section class="card"><div class="card-head"><h2>Riwayat Kunjungan (${recs.length})</h2></div>
      ${recordsTable(recs, { showPatient: false })}
    </section>`;
  paintIcons(view());
  $('#btnEditP').onclick = () => patientForm(p);
  bindRecordRows();
}

// ----------------------------------------------------------------------------- rekam medis
async function renderRecords() {
  view().innerHTML = `
    <div class="page-head"><h1>Rekam Medis</h1></div>
    <div class="toolbar">
      <input id="qR" placeholder="Cari pasien, No. RM, diagnosis, ICD-10, keluhan…">
      <input id="dR" type="date" title="Filter tanggal kunjungan">
      <button class="btn-link" id="resetR">Reset</button>
      <span class="muted small" id="countR"></span>
    </div>
    <div id="tblR"></div>`;
  let t;
  const load = async () => {
    const qs = new URLSearchParams({ limit: 500 });
    if ($('#qR').value.trim()) qs.set('q', $('#qR').value.trim());
    if ($('#dR').value) qs.set('tanggal', $('#dR').value);
    const rows = await api('/api/records?' + qs);
    $('#countR').textContent = `${rows.length} rekam medis`;
    $('#tblR').innerHTML = recordsTable(rows);
    bindRecordRows();
  };
  $('#qR').oninput = () => { clearTimeout(t); t = setTimeout(load, 250); };
  $('#dR').onchange = load;
  $('#resetR').onclick = () => { $('#qR').value = ''; $('#dR').value = ''; load(); };
  await load();
}

const list = (arr, f = (x) => esc(x)) => (arr && arr.length ? arr.map(f).join(', ') : '-');
function bullet(arr) { return arr && arr.length ? `<ul>${arr.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '-'; }
const statusWord = (s, neg = 'Disangkal') => (s === 'negatif' ? `<span class="neg-tag">${neg}:</span> ` : s === 'tanya' ? 'Ditanyakan: ' : '');

async function renderRecord(id) {
  const r = await api(`/api/records/${id}`);
  const idn = r.identitas || {};
  const sl = r.slot || {};
  const v = r.vital || {};
  const t = r.terapi || {};
  const pred = (r.prediksi && r.prediksi.top) || [];
  const g = Object.values(r.gejala || {});
  const pos = g.filter((x) => x.status === 'ada').map((x) => x.label);
  const neg = g.filter((x) => x.status !== 'ada').map((x) => x.label);
  const umur = idn.umur ?? r.umur;
  const imt = v.bb && v.tb ? (v.bb / Math.pow(v.tb / 100, 2)).toFixed(1) : null;
  const vit = (label, val, unit) => `<div><span>${label}</span><b>${val != null && val !== '' ? esc(val) + (unit ? ` <small>${unit}</small>` : '') : '-'}</b></div>`;
  view().innerHTML = `
    <div class="crumb no-print"><a href="#/rm">Rekam Medis</a> / #${r.id}</div>
    <div class="page-head no-print"><h1>Rekam Medis #${r.id}</h1>
      <div class="row-inline"><a class="btn btn-outline" href="#/pasien/${r.pasien_id}" style="text-decoration:none">Lihat pasien</a>
      <button class="btn btn-primary" id="btnPrint">Cetak / PDF</button></div></div>
    <div class="doc mt">
      <div class="doc-head">
        <div><h2>REKAM MEDIS RAWAT JALAN</h2><div class="sub">Klinik Pratama · SIMRS Sederhana (Smart RME &amp; CDSS Anamnesis)</div></div>
        <div class="meta-r"><div>No. Kunjungan: <b>#${r.id}</b></div><div>Tanggal: <b>${fmtDate(r.waktu)}</b></div><div>Dokter: <b>${esc(r.dokter)}</b></div></div>
      </div>

      <h3>Identitas Pasien</h3>
      <dl>
        <dt>No. Rekam Medis</dt><dd><b>${esc(r.no_rm)}</b></dd>
        <dt>Nama</dt><dd>${esc(r.pasien)}</dd>
        <dt>Jenis kelamin</dt><dd>${jkText(r.jk)}</dd>
        <dt>Tanggal lahir / Umur</dt><dd>${birth(r)} /${umur != null ? esc(umur) + ' tahun' : '-'}</dd>
        <dt>Pekerjaan</dt><dd>${dash(idn.pekerjaan || r.pekerjaan)}</dd>
        <dt>Alamat</dt><dd>${dash(idn.alamat || r.alamat)}</dd>
        <dt>No. HP</dt><dd>${dash(r.no_hp)}</dd>
      </dl>

      <h3><span class="soap">S</span>Subjektif (Anamnesis)</h3>
      <dl>
        <dt>Keluhan utama</dt><dd><b>${dash(r.keluhan_utama)}</b></dd>
        <dt>Gejala yang ada</dt><dd class="pos-tag">${list(pos)}</dd>
        <dt>Gejala disangkal</dt><dd class="neg-tag">${list(neg)}</dd>
        <dt>Onset / durasi</dt><dd>${list(sl.durasi, (d) => esc(d.text) + (d.gejala ? ` (${esc(d.gejala)})` : ''))}</dd>
        <dt>Lokasi</dt><dd>${list(sl.lokasi)}</dd>
        <dt>Karakteristik</dt><dd>${list(sl.karakteristik, (c) => `${esc(c.text)} (${esc(c.gejala)})`)}</dd>
        <dt>Faktor pencetus</dt><dd>${list(sl.pencetus)}</dd>
        <dt>Riwayat penyakit dahulu</dt><dd>${list(sl.riwayat_dahulu, (x) => statusWord(x.status) + esc(x.label))}</dd>
        <dt>Riwayat keluarga</dt><dd>${list(sl.riwayat_keluarga, (x) => statusWord(x.status) + esc(x.label))}</dd>
        <dt>Riwayat pengobatan</dt><dd>${list(sl.obat, (x) => statusWord(x.status, 'Tidak') + esc(x.label))}</dd>
        <dt>Alergi</dt><dd>${list(sl.alergi, (a) => (a.status === 'positif' ? '<b class="neg-tag">Alergi ' + esc(a.text) + '</b>' : esc(a.text)))}</dd>
        <dt>Riwayat sosial</dt><dd>${list(sl.sosial, (x) => statusWord(x.status, 'Tidak') + esc(x.label))}</dd>
      </dl>

      <h3><span class="soap">O</span>Objektif (Tanda Vital)</h3>
      <div class="vital-row">
        ${vit('Tekanan darah', v.td_sys ? `${v.td_sys}/${v.td_dia}` : null, 'mmHg')}${vit('Suhu', v.suhu, '°C')}${vit('Nadi', v.nadi, 'x/mnt')}${vit('Laju napas', v.rr, 'x/mnt')}
        ${vit('SpO2', v.spo2, '%')}${vit('Berat badan', v.bb, 'kg')}${vit('Tinggi badan', v.tb, 'cm')}${vit('IMT', imt, 'kg/m²')}
      </div>

      <h3><span class="soap">A</span>Asesmen (Diagnosis)</h3>
      <dl>
        <dt>Diagnosis kerja</dt><dd><b>${esc(r.diagnosis_kerja)}</b> <span class="icd">${esc(r.icd10)}</span></dd>
        <dt>Sumber diagnosis</dt><dd>${dash(r.sumber_diagnosis)}${r.model ? ` · model ${esc(r.model)}` : ''}</dd>
      </dl>
      ${pred.length ? `<table><thead><tr><th>#</th><th>Diagnosis banding (CDSS)</th><th>ICD-10</th><th>Probabilitas</th></tr></thead><tbody>
        ${pred.map((p, i) => `<tr><td>${i + 1}</td><td>${esc(p.nama)}</td><td>${esc(p.icd10)}</td><td class="prob-cell">${(p.prob * 100).toFixed(1)}%</td></tr>`).join('')}</tbody></table>` : ''}

      <h3><span class="soap">P</span>Plan (Tatalaksana)</h3>
      <dl>
        <dt>Non-farmakologi</dt><dd>${dash(t.non_farmakologi)}</dd>
      </dl>
      <div class="tx-label">Resep</div>
      ${t.farmasi && t.farmasi.length ? `<table><thead><tr><th>#</th><th>Obat</th><th>Dosis &amp; aturan pakai</th><th>Durasi</th></tr></thead><tbody>
        ${t.farmasi.map((x, i) => `<tr><td>R/${i + 1}</td><td>${esc(x.nama)}</td><td>${esc(x.dosis)}</td><td>${esc(x.durasi)}</td></tr>`).join('')}</tbody></table>` : '<div class="muted">Tidak ada obat.</div>'}
      <dl class="mt">
        <dt>Pemeriksaan penunjang</dt><dd>${bullet(t.pemeriksaan_penunjang)}</dd>
        <dt>Edukasi</dt><dd>${bullet(t.edukasi)}</dd>
        <dt>Kriteria rujukan</dt><dd>${bullet(t.rujukan)}</dd>
        <dt>Catatan dokter</dt><dd style="white-space:pre-wrap">${dash(r.catatan)}</dd>
      </dl>

      <h3>Transkrip Anamnesis</h3>
      <details open><summary class="no-print muted small">Tampilkan / sembunyikan</summary><p style="white-space:pre-wrap;font-size:12.5px;margin:6px 0">${dash(r.transkrip)}</p></details>

      <div class="sign"><div>Divalidasi oleh dokter pemeriksa,<div class="line">${esc(r.dokter)}</div><div class="muted small">${fmtDate(r.waktu)}</div></div></div>
    </div>`;
  $('#btnPrint').onclick = () => window.print();
}

// ----------------------------------------------------------------------------- dokter
async function renderDoctors() {
  const docs = await api('/api/doctors');
  view().innerHTML = `
    <div class="page-head"><h1>Dokter</h1></div>
    <section class="card">
      <div class="toolbar" style="margin-top:0"><input id="nD" placeholder="Nama dokter, mis. dr. Andi Wijaya"><button class="btn btn-primary" id="addD">+ Tambah dokter</button></div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>ID</th><th>Nama</th><th>Spesialisasi</th></tr></thead><tbody>
        ${docs.map((d) => `<tr><td>${d.id}</td><td>${esc(d.nama)}</td><td>${esc(d.spesialisasi || 'Umum')}</td></tr>`).join('')}
      </tbody></table></div>
    </section>`;
  $('#addD').onclick = async () => {
    try {
      await sendJSON('POST', '/api/doctors', { nama: $('#nD').value });
      toast('Dokter ditambahkan.', 'ok');
      route();
    } catch (e) { toast(e.message, 'err'); }
  };
}

// ----------------------------------------------------------------------------- init
document.addEventListener('DOMContentLoaded', () => {
  paintIcons();
  $('#modalClose').onclick = closeModal;
  $('#modal').onclick = (e) => { if (e.target.id === 'modal') closeModal(); };
  window.addEventListener('hashchange', route);
  route();
});
