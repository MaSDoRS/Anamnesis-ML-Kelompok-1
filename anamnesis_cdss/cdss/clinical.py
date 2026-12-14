"""Aturan klinis rule-based: tanda vital -> fitur, red flag, tatalaksana PPK + cek alergi."""
from __future__ import annotations

import copy

from .knowledge import KnowledgeBase, phrase_tokens


def vitals_to_features(v: dict) -> tuple[dict, list[str]]:
    """Tanda vital terukur menjadi bukti objektif untuk model."""
    feats, notes = {}, []
    suhu = _num(v.get("suhu"))
    sys_, dia = _num(v.get("td_sys")), _num(v.get("td_dia"))
    if suhu is not None and suhu >= 37.5:
        feats["demam"] = 1
        notes.append(f"Demam terukur ({suhu:.1f} °C)")
    if sys_ is not None and dia is not None:
        if sys_ >= 140 or dia >= 90:
            feats["td_tinggi"] = 1
            notes.append(f"TD tinggi ({sys_:.0f}/{dia:.0f} mmHg)")
        else:
            feats["td_tinggi"] = -1
    return feats, notes


def _num(x):
    try:
        return float(str(x).replace(",", ".")) if x not in (None, "") else None
    except ValueError:
        return None


def bmi(v: dict):
    bb, tb = _num(v.get("bb")), _num(v.get("tb"))
    if not bb or not tb:
        return None
    val = bb / (tb / 100) ** 2
    cat = ("Berat badan kurang" if val < 18.5 else "Normal" if val < 23 else
           "Berat badan lebih" if val < 25 else "Obesitas I" if val < 30 else "Obesitas II")
    return {"value": round(val, 1), "kategori": cat + " (kriteria Asia-Pasifik)"}


def red_flags(symptoms: dict, v: dict) -> list[dict]:
    pos = {k for k, val in symptoms.items() if val > 0}
    flags = []

    def add(level, text):
        flags.append({"level": level, "text": text})

    if "batuk_darah" in pos:
        add("tinggi", "Batuk darah: evaluasi TB/penyebab lain; rujuk bila masif.")
    if "nyeri_dada" in pos:
        add("tinggi", "Nyeri dada: singkirkan sindrom koroner akut (EKG, karakter nyeri, faktor risiko).")
    if "perdarahan" in pos:
        add("tinggi", "Perdarahan spontan: waspada dengue berat / gangguan hemostasis (cek trombosit).")
    if "sesak_napas" in pos and ({"nyeri_dada", "demam"} & pos):
        add("sedang", "Sesak disertai nyeri dada/demam: nilai saturasi O2 dan frekuensi napas.")
    if {"muntah", "diare"} <= pos:
        add("sedang", "Muntah + diare: nilai derajat dehidrasi.")
    if "berat_badan_turun" in pos and ({"nyeri_ulu_hati", "sulit_menelan"} & pos):
        add("sedang", "Tanda alarm saluran cerna atas (BB turun): pertimbangkan rujukan.")
    suhu = _num(v.get("suhu"))
    sys_, dia, nadi = _num(v.get("td_sys")), _num(v.get("td_dia")), _num(v.get("nadi"))
    if suhu is not None and suhu >= 39:
        add("sedang", f"Demam tinggi {suhu:.1f} °C.")
    if suhu is not None and suhu < 35:
        add("tinggi", f"Hipotermia {suhu:.1f} °C.")
    if sys_ is not None and dia is not None:
        if sys_ >= 180 or dia >= 120:
            add("tinggi", f"TD {sys_:.0f}/{dia:.0f}: hipertensi berat/krisis - cari tanda kerusakan organ.")
        elif sys_ < 90:
            add("tinggi", f"TD {sys_:.0f}/{dia:.0f}: hipotensi - waspada syok.")
    if nadi is not None and (nadi > 120 or nadi < 50):
        add("sedang", f"Nadi {nadi:.0f}x/menit di luar batas wajar.")
    rr, spo2 = _num(v.get("rr")), _num(v.get("spo2"))
    if rr is not None and (rr > 30 or rr < 10):
        add("tinggi", f"Frekuensi napas {rr:.0f}x/menit: gangguan pernapasan berat.")
    elif rr is not None and rr > 24:
        add("sedang", f"Takipnea {rr:.0f}x/menit.")
    if spo2 is not None and spo2 < 90:
        add("tinggi", f"SpO2 {spo2:.0f}%: hipoksemia - berikan oksigen dan pertimbangkan rujukan segera.")
    elif spo2 is not None and spo2 < 95:
        add("sedang", f"SpO2 {spo2:.0f}% di bawah normal.")
    return flags


class TherapyEngine:
    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        self.drug_terms = {}
        for oid, o in kb.kamus["obat"].items():
            self.drug_terms[oid] = {"frasa": [" ".join(phrase_tokens(p)) for p in o["frasa"]],
                                    "kelas": [c.lower() for c in o.get("kelas", [])]}

    def _drug_id(self, item_name: str):
        name = " ".join(phrase_tokens(item_name))
        for oid, t in self.drug_terms.items():
            if any(f and f"{f}" in name for f in t["frasa"]):
                return oid
        return None

    def _allergy_hit(self, item_name: str, allergies: list[dict]):
        oid = self._drug_id(item_name)
        klass = set(self.drug_terms.get(oid, {}).get("kelas", [])) - {"antibiotik"}
        lname = item_name.lower()
        for a in allergies:
            if a.get("status") != "positif":
                continue
            if a.get("obat_id") and a["obat_id"] == oid:
                return a["text"]
            a_cls = set(a.get("kelas") or []) - {"antibiotik"}
            if klass & a_cls:
                return a["text"]
            if a.get("obat_id") == "antibiotik" and "antibiotik" in self.drug_terms.get(oid, {}).get("kelas", []):
                return a["text"]
            txt = (a.get("text") or "").lower().strip()
            if txt and len(txt) >= 4 and txt in lname:
                return a["text"]
        return None

    def therapy(self, disease_id: str, allergies: list[dict] | None = None, age: int | None = None) -> dict | None:
        d = self.kb.diseases.get(disease_id)
        if not d:
            return None
        t = copy.deepcopy(d["tatalaksana"])
        warnings = []
        for item in t["farmasi"]:
            item["checked"] = bool(item.get("default", False))
            hit = self._allergy_hit(item["nama"], allergies or [])
            if hit:
                item["checked"] = False
                item["alergi"] = f"Pasien alergi {hit}"
                warnings.append(f"{item['nama']} tidak dicentang: pasien alergi {hit}.")
        if age is not None and age < 18:
            warnings.append(f"Pasien berusia {age} tahun: dosis template adalah dosis DEWASA - hitung ulang "
                            "berdasarkan berat badan sesuai PPK anak.")
        if age is not None and age >= 60:
            warnings.append("Pasien lansia: sesuaikan dosis dengan fungsi ginjal/hati dan interaksi obat.")
        return {"id": disease_id, "nama": d["nama"], "icd10": d["icd10"], **t, "peringatan": warnings,
                "sumber": "Template PPK FKTP (draf - wajib diverifikasi dokter)"}
