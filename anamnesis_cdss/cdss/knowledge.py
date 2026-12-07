"""Pemuat knowledge base (kamus gejala + profil penyakit/PPK) dan utilitas tokenisasi.

Semua pengetahuan klinis disimpan di folder data/ dalam format JSON supaya dapat
diedit dan divalidasi dokter tanpa menyentuh kode.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

TOKEN_RE = re.compile(r"[A-Za-z0-9À-ɏ]+(?:['\-][A-Za-z0-9À-ɏ]+)*")

# Kata dasar yang boleh dilepas akhiran -ku/-mu (mis. "kepalaku"). Dibatasi agar
# kata seperti "kaku" atau "lemaku" tidak rusak.
_KU_MU_STEMS = {
    "kepala", "perut", "dada", "badan", "tenggorokan", "pinggang", "punggung", "tengkuk",
    "leher", "mata", "hidung", "telinga", "kuping", "kaki", "tangan", "lutut", "sendi",
    "otot", "batuk", "pilek", "lambung", "kulit", "gusi", "anak", "ibu", "bapak", "ayah",
}


def normalize_token(raw: str) -> str:
    """Normalisasi satu token: huruf kecil, reduplikasi, akhiran -nya/-ku/-mu."""
    tok = raw.lower().replace("’", "'")
    if "-" in tok:
        parts = tok.split("-")
        if parts[-1] == "nya" and len(parts) > 1:  # "BAB-nya" -> "bab"
            parts = parts[:-1]
            tok = "-".join(parts)
        if len(parts) == 2 and parts[0] == parts[1]:  # "muntah-muntah" -> "muntah"
            tok = parts[0]
    if len(tok) > 5 and tok.endswith("nya"):
        tok = tok[:-3]
    elif len(tok) > 4 and (tok.endswith("ku") or tok.endswith("mu")) and tok[:-2] in _KU_MU_STEMS:
        tok = tok[:-2]
    return tok


@dataclass
class Token:
    text: str      # teks asli
    norm: str      # bentuk ternormalisasi
    start: int     # offset karakter awal (pada teks asli)
    end: int       # offset karakter akhir (eksklusif)
    idx: int       # indeks token
    sent: int = 0  # indeks kalimat


def tokenize(text: str) -> list[Token]:
    return [Token(m.group(0), normalize_token(m.group(0)), m.start(), m.end(), i)
            for i, m in enumerate(TOKEN_RE.finditer(text))]


def phrase_tokens(phrase: str) -> tuple[str, ...]:
    return tuple(normalize_token(m.group(0)) for m in TOKEN_RE.finditer(phrase))


@dataclass
class KnowledgeBase:
    kamus: dict
    ppk: dict
    symptoms: dict = field(default_factory=dict)       # id -> {label, sistem}
    feature_ids: list = field(default_factory=list)    # urutan fitur model
    diseases: dict = field(default_factory=dict)       # id -> dict penyakit
    disease_ids: list = field(default_factory=list)

    def symptom_label(self, sid: str) -> str:
        return self.symptoms.get(sid, {}).get("label", sid)


def load_kb(data_dir: Path | None = None) -> KnowledgeBase:
    data_dir = Path(data_dir or DATA_DIR)
    with open(data_dir / "kamus_gejala.json", encoding="utf-8") as f:
        kamus = json.load(f)
    with open(data_dir / "penyakit_ppk.json", encoding="utf-8") as f:
        ppk = json.load(f)

    kb = KnowledgeBase(kamus=kamus, ppk=ppk)
    for sid, info in kamus["gejala"].items():
        kb.symptoms[sid] = {"label": info["label"], "sistem": info.get("sistem", "Lainnya")}
    kb.feature_ids = list(kamus["gejala"].keys())

    for d in ppk["penyakit"]:
        unknown = [s for s in d["profil"] if s not in kb.symptoms]
        if unknown:
            raise ValueError(f"Penyakit '{d['id']}' memakai gejala yang tidak ada di kamus: {unknown}")
        kb.diseases[d["id"]] = d
        kb.disease_ids.append(d["id"])
    return kb
