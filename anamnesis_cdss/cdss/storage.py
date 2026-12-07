"""Penyimpanan RME sederhana berbasis SQLite (pustaka standar Python)."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pasien (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    no_rm TEXT UNIQUE NOT NULL,
    nama TEXT NOT NULL,
    jk TEXT CHECK (jk IN ('L','P')) NOT NULL,
    tgl_lahir TEXT,
    dibuat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dokter (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama TEXT NOT NULL,
    spesialisasi TEXT DEFAULT 'Umum'
);
CREATE TABLE IF NOT EXISTS anamnesis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pasien_id INTEGER NOT NULL REFERENCES pasien(id),
    dokter_id INTEGER NOT NULL REFERENCES dokter(id),
    waktu TEXT NOT NULL,
    transkrip TEXT,
    keluhan_utama TEXT,
    slot_json TEXT,
    gejala_json TEXT,
    vital_json TEXT,
    prediksi_json TEXT,
    model TEXT,
    diagnosis_kerja TEXT,
    icd10 TEXT,
    sumber_diagnosis TEXT,
    terapi_json TEXT,
    catatan TEXT,
    divalidasi INTEGER NOT NULL DEFAULT 0
);
"""

DEMO_PASIEN = [
    ("RM-001", "Budi Santoso", "L", "1990-04-12"),
    ("RM-002", "Siti Aminah", "P", "1985-09-03"),
    ("RM-003", "Rahmat Hidayat", "L", "1962-01-27"),
    ("RM-004", "Dewi Lestari", "P", "2001-07-19"),
    ("RM-005", "Agus Prasetyo", "L", "1978-11-08"),
]
DEMO_DOKTER = [("dr. Rina Kartika", "Umum"), ("dr. Bima Pratama", "Umum")]


def age_from(tgl_lahir: str | None) -> int | None:
    if not tgl_lahir:
        return None
    try:
        b = date.fromisoformat(tgl_lahir)
    except ValueError:
        return None
    t = date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


class Storage:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)
            if c.execute("SELECT COUNT(*) FROM pasien").fetchone()[0] == 0:
                now = datetime.now().isoformat(timespec="seconds")
                c.executemany("INSERT INTO pasien (no_rm,nama,jk,tgl_lahir,dibuat) VALUES (?,?,?,?,?)",
                              [(*p, now) for p in DEMO_PASIEN])
            if c.execute("SELECT COUNT(*) FROM dokter").fetchone()[0] == 0:
                c.executemany("INSERT INTO dokter (nama,spesialisasi) VALUES (?,?)", DEMO_DOKTER)

    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------------ pasien & dokter
    def list_patients(self):
        with self._conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM pasien ORDER BY no_rm")]
        for r in rows:
            r["umur"] = age_from(r["tgl_lahir"])
        return rows

    def add_patient(self, nama: str, jk: str, tgl_lahir: str | None):
        nama = (nama or "").strip()
        if not nama:
            raise ValueError("Nama pasien wajib diisi")
        if jk not in ("L", "P"):
            raise ValueError("Jenis kelamin harus L atau P")
        if tgl_lahir:
            date.fromisoformat(tgl_lahir)  # validasi format YYYY-MM-DD
        with self._lock, self._conn() as c:
            n = c.execute("SELECT COUNT(*) FROM pasien").fetchone()[0] + 1
            no_rm = f"RM-{n:03d}"
            while c.execute("SELECT 1 FROM pasien WHERE no_rm=?", (no_rm,)).fetchone():
                n += 1
                no_rm = f"RM-{n:03d}"
            c.execute("INSERT INTO pasien (no_rm,nama,jk,tgl_lahir,dibuat) VALUES (?,?,?,?,?)",
                      (no_rm, nama, jk, tgl_lahir or None, datetime.now().isoformat(timespec="seconds")))
            pid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        return next(p for p in self.list_patients() if p["id"] == pid)

    def list_doctors(self):
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM dokter ORDER BY id")]

    def add_doctor(self, nama: str):
        nama = (nama or "").strip()
        if not nama:
            raise ValueError("Nama dokter wajib diisi")
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO dokter (nama) VALUES (?)", (nama,))
        return self.list_doctors()[-1]

    # ------------------------------------------------------------------ anamnesis
    def save_record(self, rec: dict) -> int:
        if not rec.get("divalidasi"):
            raise ValueError("Rekam medis hanya dapat disimpan setelah divalidasi dokter")
        if not rec.get("diagnosis_kerja"):
            raise ValueError("Diagnosis kerja belum dipilih")
        with self._lock, self._conn() as c:
            if not c.execute("SELECT 1 FROM pasien WHERE id=?", (rec["pasien_id"],)).fetchone():
                raise ValueError("Pasien tidak ditemukan")
            if not c.execute("SELECT 1 FROM dokter WHERE id=?", (rec["dokter_id"],)).fetchone():
                raise ValueError("Dokter tidak ditemukan")
            c.execute(
                """INSERT INTO anamnesis (pasien_id,dokter_id,waktu,transkrip,keluhan_utama,slot_json,gejala_json,
                   vital_json,prediksi_json,model,diagnosis_kerja,icd10,sumber_diagnosis,terapi_json,catatan,divalidasi)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (rec["pasien_id"], rec["dokter_id"], datetime.now().isoformat(timespec="seconds"),
                 rec.get("transkrip", ""), rec.get("keluhan_utama", ""),
                 json.dumps(rec.get("slots", {}), ensure_ascii=False),
                 json.dumps(rec.get("gejala", {}), ensure_ascii=False),
                 json.dumps(rec.get("vital", {}), ensure_ascii=False),
                 json.dumps(rec.get("prediksi", {}), ensure_ascii=False),
                 rec.get("model", ""), rec["diagnosis_kerja"], rec.get("icd10", ""),
                 rec.get("sumber_diagnosis", ""),
                 json.dumps(rec.get("terapi", {}), ensure_ascii=False), rec.get("catatan", "")))
            return c.execute("SELECT last_insert_rowid()").fetchone()[0]

    def list_records(self, pasien_id: int | None = None, limit: int = 100):
        q = """SELECT a.id, a.waktu, a.keluhan_utama, a.diagnosis_kerja, a.icd10, a.model, a.sumber_diagnosis,
                      p.no_rm, p.nama AS pasien, d.nama AS dokter
               FROM anamnesis a JOIN pasien p ON p.id=a.pasien_id JOIN dokter d ON d.id=a.dokter_id"""
        args: tuple = ()
        if pasien_id:
            q += " WHERE a.pasien_id=?"
            args = (pasien_id,)
        q += " ORDER BY a.id DESC LIMIT ?"
        with self._conn() as c:
            return [dict(r) for r in c.execute(q, args + (limit,))]

    def get_record(self, rid: int):
        with self._conn() as c:
            r = c.execute("""SELECT a.*, p.no_rm, p.nama AS pasien, p.jk, p.tgl_lahir, d.nama AS dokter
                             FROM anamnesis a JOIN pasien p ON p.id=a.pasien_id JOIN dokter d ON d.id=a.dokter_id
                             WHERE a.id=?""", (rid,)).fetchone()
        if not r:
            return None
        r = dict(r)
        for k in ("slot_json", "gejala_json", "vital_json", "prediksi_json", "terapi_json"):
            r[k.replace("_json", "")] = json.loads(r.pop(k) or "{}")
        return r
