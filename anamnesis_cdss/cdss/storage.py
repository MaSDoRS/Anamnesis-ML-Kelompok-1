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

# Kolom tambahan (versi SIMRS). Ditambahkan otomatis ke database lama lewat ALTER TABLE.
MIGRATIONS = {
    "pasien": {"alamat": "TEXT", "pekerjaan": "TEXT", "no_hp": "TEXT",
               "tgl_lahir_perkiraan": "INTEGER NOT NULL DEFAULT 0"},
    "anamnesis": {"identitas_json": "TEXT"},
}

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
            for table, cols in MIGRATIONS.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for col, typ in cols.items():
                    if col not in have:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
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
            rows = [dict(r) for r in c.execute(
                """SELECT p.*, (SELECT COUNT(*) FROM anamnesis a WHERE a.pasien_id=p.id) AS kunjungan,
                          (SELECT MAX(waktu) FROM anamnesis a WHERE a.pasien_id=p.id) AS kunjungan_terakhir
                   FROM pasien p ORDER BY p.no_rm""")]
        for r in rows:
            r["umur"] = age_from(r["tgl_lahir"])
        return rows

    def get_patient(self, pid: int):
        with self._conn() as c:
            r = c.execute("SELECT * FROM pasien WHERE id=?", (pid,)).fetchone()
            if not r:
                return None
            r = dict(r)
            r["kunjungan"] = c.execute("SELECT COUNT(*) FROM anamnesis WHERE pasien_id=?", (pid,)).fetchone()[0]
        r["umur"] = age_from(r["tgl_lahir"])
        return r

    @staticmethod
    def _clean_patient(nama, jk, tgl_lahir):
        nama = (nama or "").strip()
        if not nama:
            raise ValueError("Nama pasien wajib diisi")
        if jk not in ("L", "P"):
            raise ValueError("Jenis kelamin harus L atau P")
        if tgl_lahir:
            try:
                date.fromisoformat(tgl_lahir)
            except ValueError:
                raise ValueError("Format tanggal lahir harus YYYY-MM-DD") from None
        return nama

    def add_patient(self, nama: str, jk: str, tgl_lahir: str | None, alamat: str | None = None,
                    pekerjaan: str | None = None, no_hp: str | None = None):
        nama = self._clean_patient(nama, jk, tgl_lahir)
        with self._lock, self._conn() as c:
            pid = self._insert_patient(c, nama, jk, tgl_lahir, alamat, pekerjaan, no_hp)
        return self.get_patient(pid)

    @staticmethod
    def _insert_patient(c, nama, jk, tgl_lahir, alamat=None, pekerjaan=None, no_hp=None, perkiraan=False) -> int:
        n = c.execute("SELECT COUNT(*) FROM pasien").fetchone()[0] + 1
        no_rm = f"RM-{n:03d}"
        while c.execute("SELECT 1 FROM pasien WHERE no_rm=?", (no_rm,)).fetchone():
            n += 1
            no_rm = f"RM-{n:03d}"
        c.execute("""INSERT INTO pasien (no_rm,nama,jk,tgl_lahir,dibuat,alamat,pekerjaan,no_hp,tgl_lahir_perkiraan)
                     VALUES (?,?,?,?,?,?,?,?,?)""",
                  (no_rm, nama, jk, tgl_lahir or None, datetime.now().isoformat(timespec="seconds"),
                   (alamat or "").strip() or None, (pekerjaan or "").strip() or None, (no_hp or "").strip() or None,
                   1 if perkiraan and tgl_lahir else 0))
        return c.execute("SELECT last_insert_rowid()").fetchone()[0]

    @staticmethod
    def birthdate_from_age(umur) -> str | None:
        """Perkiraan tanggal lahir dari umur yang disebut (hari ini dikurangi N tahun)."""
        try:
            umur = int(round(float(umur)))
        except (TypeError, ValueError):
            return None
        if not 0 <= umur < 130:
            return None
        t = date.today()
        try:
            return t.replace(year=t.year - umur).isoformat()
        except ValueError:  # 29 Februari
            return t.replace(year=t.year - umur, day=28).isoformat()

    def update_patient(self, pid: int, data: dict):
        nama = self._clean_patient(data.get("nama"), data.get("jk"), data.get("tgl_lahir"))
        with self._lock, self._conn() as c:
            old = c.execute("SELECT tgl_lahir FROM pasien WHERE id=?", (pid,)).fetchone()
            # tanggal lahir yang diubah dokter dianggap pasti (bukan perkiraan lagi)
            same_tgl = old is not None and (old["tgl_lahir"] or None) == (data.get("tgl_lahir") or None)
            cur = c.execute("""UPDATE pasien SET nama=?, jk=?, tgl_lahir=?, alamat=?, pekerjaan=?, no_hp=?,
                               tgl_lahir_perkiraan = CASE WHEN ? THEN tgl_lahir_perkiraan ELSE 0 END WHERE id=?""",
                            (nama, data["jk"], data.get("tgl_lahir") or None,
                             (data.get("alamat") or "").strip() or None, (data.get("pekerjaan") or "").strip() or None,
                             (data.get("no_hp") or "").strip() or None, 1 if same_tgl else 0, pid))
            if cur.rowcount == 0:
                raise ValueError("Pasien tidak ditemukan")
        return self.get_patient(pid)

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
    def save_record(self, rec: dict) -> dict:
        """Simpan anamnesis. Bila rec['pasien_baru'] = True, pasien baru dibuat dari rec['identitas']
        dalam transaksi yang sama (identitas disebut di percakapan & belum terdaftar)."""
        if not rec.get("divalidasi"):
            raise ValueError("Rekam medis hanya dapat disimpan setelah divalidasi dokter")
        if not rec.get("diagnosis_kerja"):
            raise ValueError("Diagnosis kerja belum dipilih")
        ident = rec.get("identitas") or {}
        new_patient = bool(rec.get("pasien_baru"))
        if new_patient:
            if not (ident.get("nama") or "").strip():
                raise ValueError("Nama pasien baru belum terisi")
            if ident.get("jk") not in ("L", "P"):
                raise ValueError("Jenis kelamin pasien baru belum diisi (pilih di kartu Identitas Pasien)")
        with self._lock, self._conn() as c:
            if not c.execute("SELECT 1 FROM dokter WHERE id=?", (rec["dokter_id"],)).fetchone():
                raise ValueError("Dokter tidak ditemukan")
            if new_patient:
                rec["pasien_id"] = self._insert_patient(
                    c, ident["nama"].strip(), ident["jk"], self.birthdate_from_age(ident.get("umur")),
                    ident.get("alamat"), ident.get("pekerjaan"), perkiraan=True)
            elif not c.execute("SELECT 1 FROM pasien WHERE id=?", (rec.get("pasien_id"),)).fetchone():
                raise ValueError("Pasien tidak ditemukan")
            c.execute(
                """INSERT INTO anamnesis (pasien_id,dokter_id,waktu,transkrip,keluhan_utama,slot_json,gejala_json,
                   vital_json,prediksi_json,model,diagnosis_kerja,icd10,sumber_diagnosis,terapi_json,catatan,divalidasi,
                   identitas_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
                (rec["pasien_id"], rec["dokter_id"], datetime.now().isoformat(timespec="seconds"),
                 rec.get("transkrip", ""), rec.get("keluhan_utama", ""),
                 json.dumps(rec.get("slots", {}), ensure_ascii=False),
                 json.dumps(rec.get("gejala", {}), ensure_ascii=False),
                 json.dumps(rec.get("vital", {}), ensure_ascii=False),
                 json.dumps(rec.get("prediksi", {}), ensure_ascii=False),
                 rec.get("model", ""), rec["diagnosis_kerja"], rec.get("icd10", ""),
                 rec.get("sumber_diagnosis", ""),
                 json.dumps(rec.get("terapi", {}), ensure_ascii=False), rec.get("catatan", ""),
                 json.dumps(ident, ensure_ascii=False)))
            rid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            # Lengkapi data master pasien yang masih kosong dari identitas yang disebut saat anamnesis
            # (data yang sudah terisi tidak ditimpa).
            for col in ("alamat", "pekerjaan"):
                val = (ident.get(col) or "").strip()
                if val:
                    c.execute(f"UPDATE pasien SET {col}=? WHERE id=? AND ({col} IS NULL OR {col}='')",
                              (val, rec["pasien_id"]))
            no_rm = c.execute("SELECT no_rm FROM pasien WHERE id=?", (rec["pasien_id"],)).fetchone()[0]
            return {"id": rid, "pasien_id": rec["pasien_id"], "no_rm": no_rm, "pasien_baru": new_patient}

    def list_records(self, pasien_id: int | None = None, limit: int = 100, q: str | None = None,
                     tanggal: str | None = None):
        sql = """SELECT a.id, a.waktu, a.keluhan_utama, a.diagnosis_kerja, a.icd10, a.model, a.sumber_diagnosis,
                        a.pasien_id, p.no_rm, p.nama AS pasien, p.jk, d.nama AS dokter
                 FROM anamnesis a JOIN pasien p ON p.id=a.pasien_id JOIN dokter d ON d.id=a.dokter_id"""
        where, args = [], []
        if pasien_id:
            where.append("a.pasien_id=?")
            args.append(pasien_id)
        if q:
            where.append("(p.nama LIKE ? OR p.no_rm LIKE ? OR a.diagnosis_kerja LIKE ? OR a.icd10 LIKE ? "
                         "OR a.keluhan_utama LIKE ?)")
            args += [f"%{q}%"] * 5
        if tanggal:
            where.append("substr(a.waktu,1,10)=?")
            args.append(tanggal)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY a.id DESC LIMIT ?"
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, args + [limit])]

    def get_record(self, rid: int):
        with self._conn() as c:
            r = c.execute("""SELECT a.*, p.no_rm, p.nama AS pasien, p.jk, p.tgl_lahir, p.alamat, p.pekerjaan,
                                    p.no_hp, p.tgl_lahir_perkiraan, d.nama AS dokter
                             FROM anamnesis a JOIN pasien p ON p.id=a.pasien_id JOIN dokter d ON d.id=a.dokter_id
                             WHERE a.id=?""", (rid,)).fetchone()
        if not r:
            return None
        r = dict(r)
        for k in ("slot_json", "gejala_json", "vital_json", "prediksi_json", "terapi_json", "identitas_json"):
            r[k.replace("_json", "")] = json.loads(r.pop(k) or "{}")
        return r

    def stats(self):
        today = date.today().isoformat()
        with self._conn() as c:
            one = lambda q, *a: c.execute(q, a).fetchone()[0]  # noqa: E731
            res = {
                "pasien": one("SELECT COUNT(*) FROM pasien"),
                "dokter": one("SELECT COUNT(*) FROM dokter"),
                "kunjungan": one("SELECT COUNT(*) FROM anamnesis"),
                "kunjungan_hari_ini": one("SELECT COUNT(*) FROM anamnesis WHERE substr(waktu,1,10)=?", today),
                "top_diagnosis": [dict(r) for r in c.execute(
                    """SELECT diagnosis_kerja AS nama, icd10, COUNT(*) AS n FROM anamnesis
                       GROUP BY diagnosis_kerja, icd10 ORDER BY n DESC LIMIT 5""")],
                "per_hari": [dict(r) for r in c.execute(
                    """SELECT substr(waktu,1,10) AS tanggal, COUNT(*) AS n FROM anamnesis
                       WHERE substr(waktu,1,10) >= date('now','localtime','-6 day')
                       GROUP BY tanggal ORDER BY tanggal""")],
            }
        return res
