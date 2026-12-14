"""Ekstraksi informasi anamnesis dari transkrip Bahasa Indonesia.

Pipeline (sesuai alur sistem langkah 3-4):
  1. Tokenisasi + normalisasi (huruf kecil, reduplikasi, akhiran -nya).
  2. Pencocokan frasa kamus (longest-match, boleh diselingi kata pengisi) untuk
     GEJALA, RIWAYAT PENYAKIT, OBAT, SOSIAL  -> sekaligus normalisasi awam -> istilah medis.
  3. Deteksi negasi gaya NegEx (pemicu pre/post, pseudo-negasi, terminasi, daftar)
     + pola tanya-jawab dialog ("Ada demam?" - "Nggak dok.").
  4. Ekstraksi slot: umur, durasi/onset, lokasi, karakteristik, faktor pencetus,
     riwayat dahulu/keluarga, obat, alergi, sosial, tanda vital yang disebut.
  5. (Opsional) model IndoBERT NER hasil fine-tune kelompok -> digabung (hybrid).

Status gejala: 'positif' | 'negatif' (disangkal) | 'tanya' (ditanyakan dokter, belum dijawab).
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from .knowledge import KnowledgeBase, Token, phrase_tokens, tokenize

# ----------------------------------------------------------------------------- angka

_UNITS = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6,
          "tujuh": 7, "delapan": 8, "sembilan": 9}
_NUMW = (r"(?:sepuluh|sebelas|seratus|setengah|beberapa|"
         r"(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan)"
         r"(?:\s+(?:belas|puluh)(?:\s+(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan))?)?)")
NUM = rf"(?:\d+(?:[.,]\d+)?|{_NUMW})"


def parse_number(s: str) -> float | None:
    s = s.strip().lower()
    if not s:
        return None
    if re.fullmatch(r"\d+(?:[.,]\d+)?", s):
        return float(s.replace(",", "."))
    fixed = {"sepuluh": 10, "sebelas": 11, "seratus": 100, "setengah": 0.5, "beberapa": 3}
    if s in fixed:
        return float(fixed[s])
    parts = s.split()
    if parts and parts[0] in _UNITS:
        if len(parts) == 1:
            return float(_UNITS[parts[0]])
        if parts[1] == "belas":
            return float(10 + _UNITS[parts[0]])
        if parts[1] == "puluh":
            extra = _UNITS.get(parts[2], 0) if len(parts) > 2 else 0
            return float(10 * _UNITS[parts[0]] + extra)
    return None


_UNIT_DAYS = {"jam": 1 / 24, "hari": 1, "minggu": 7, "pekan": 7, "bulan": 30, "tahun": 365}
DUR_RE = re.compile(
    rf"\b(?:(?P<pre>sejak|sudah|udah|selama|dari|kurang lebih|sekitar|hampir|lebih dari|baru|kira-kira)\s+)?"
    rf"(?:(?P<num>{NUM})\s*(?P<unit>jam|hari|minggu|pekan|bulan|tahun)|(?P<se>se|sa)(?P<unit2>jam|hari|minggu|pekan|bulan|tahun))"
    rf"(?:an)?(?P<post>\s+(?:yang\s+)?(?:lalu|terakhir|belakangan|ini|lebih))?\b", re.I)
REL_RE = re.compile(
    r"\b(?:(?:sejak|dari|mulai)\s+)?(?P<rel>kemarin\s+lusa|kemar[ie]n(?:\s+(?:pagi|siang|sore|malam))?|"
    r"tadi\s+(?:pagi|siang|sore|malam)|semalam|pagi ini|hari ini|minggu (?:lalu|kemarin)|bulan (?:lalu|kemarin))\b", re.I)
_REL_DAYS = {"kemarin lusa": 2, "kemarin": 1, "kemaren": 1, "tadi pagi": 0.3, "tadi siang": 0.2, "tadi sore": 0.1,
             "tadi malam": 0.5, "semalam": 0.5, "pagi ini": 0.3, "hari ini": 0.2, "minggu lalu": 7,
             "minggu kemarin": 7, "bulan lalu": 30, "bulan kemarin": 30}

AGE_RE = re.compile(
    rf"\b(?:umur|usia|berumur|berusia)(?:nya)?\s+(?:(?:saya|pasien|anak saya|beliau|kurang lebih|sekitar|sudah|udah|baru|sekarang|ya|dok|itu|kira-kira)\s+){{0,3}}"
    rf"(?P<num>{NUM})(?:\s*(?:tahun|thn|th)\b)?", re.I)
AGE_ANS_RE = re.compile(
    rf"^\W*(?:(?:umur|usia|umurnya|usianya|saya|sudah|udah|baru|sekitar|kurang lebih|ya|dok|iya)\W+){{0,3}}(?P<num>{NUM})\s*(?:tahun|thn|th)?\b", re.I)
TD_RE = re.compile(
    r"\b(?:tensi|tekanan darah|td)(?:nya)?\s+(?:(?:saya|terakhir|kemarin|tadi|sekitar|waktu|itu|di|puskesmas|apotek|cuma|hanya|sampai|mencapai|biasanya|kalau|diukur|dok)\s+){0,4}"
    r"(?P<sys>\d{2,3})\s*(?:/|per|garis miring|\s)\s*(?P<dia>\d{2,3})", re.I)
SUHU_RE = re.compile(
    r"\b(?:suhu|suhunya|demam|demamnya|panas|panasnya)\s+(?:(?:badan|tubuh|saya|sampai|mencapai|sekitar|tadi|kemarin|di|termometer|itu|nya|pernah)\s+){0,4}"
    r"(?P<t>3\d|4[0-2])(?:\s*(?:[.,]|koma)\s*(?P<dec>\d))?\s*(?P<deg>derajat|°\s*c?|c\b)?", re.I)
NADI_RE = re.compile(r"\b(?:nadi|denyut nadi|nadinya|denyut jantung)\s+(?:(?:saya|sekitar|tadi|nya)\s+){0,2}(?P<n>\d{2,3})", re.I)
BB_RE = re.compile(
    r"\b(?:berat badan|berat|bb|berat badannya|beratnya)\s+(?:(?:saya|sekarang|sekitar|kurang lebih|terakhir|kira-kira|cuma|tinggal)\s+){0,3}"
    r"(?P<w>\d{2,3}(?:[.,]\d)?)\s*(?:kg|kilo|kilogram)?\b", re.I)
TB_RE = re.compile(
    r"\b(?:tinggi badan|tinggi|tb|tingginya)\s+(?:(?:saya|sekitar|kurang lebih|kira-kira)\s+){0,3}(?P<h>1\d{2}(?:[.,]\d)?)\s*(?:cm|senti|centi|sentimeter)?\b", re.I)
RR_RE = re.compile(
    r"\b(?:frekuensi\s+(?:napas|nafas)|laju\s+(?:napas|nafas)|pernapasan|pernafasan|napas(?:nya)?|nafas(?:nya)?|rr|respirasi)"
    r"\s+(?:(?:saya|sekitar|tadi|nya|itu)\s+){0,2}(?P<n>\d{1,2})\s*(?:x|kali)?", re.I)
SPO2_RE = re.compile(
    r"\b(?:saturasi(?:\s+oksigen)?(?:nya)?|sp\s?o2|spo\s?2|kadar oksigen)\s+(?:(?:saya|sekitar|tadi|nya|itu|di)\s+){0,2}"
    r"(?P<n>\d{2,3})\s*(?:%|persen)?", re.I)
_JK_WORDS = {"laki-laki": "L", "laki laki": "L", "lelaki": "L", "pria": "L", "cowok": "L",
             "perempuan": "P", "wanita": "P", "cewek": "P"}
_JK_ALT = r"laki-laki|laki laki|lelaki|pria|cowok|perempuan|wanita|cewek"
JK_RE = re.compile(
    rf"\b(?:jenis kelamin(?:nya)?|kelamin(?:nya)?|pasien|saya|seorang)\s+(?:(?:adalah|seorang|ya|dok|itu|anak)\s+){{0,2}}"
    rf"(?P<jk>{_JK_ALT})\b", re.I)
JK_ANS_RE = re.compile(rf"^\W*(?:(?:saya|ya|dok|iya|jenis kelamin|kelamin)\W+){{0,3}}(?P<jk>{_JK_ALT})\b", re.I)
_NAME = r"(?P<nama>[A-Z][a-z']+(?:\s+[A-Z][a-z']+){0,3})"
NAMA_RE = re.compile(
    r"\b(?:[Nn]ama(?:nya)?(?:\s+(?:saya|pasien|lengkap(?:nya)?|lengkap saya|ibu|bapak))?)\s+(?:(?:adalah|ya|dok|itu)\s+){0,2}" + _NAME)
NAMA_ANS_RE = re.compile(r"^\W*(?:(?:[Nn]ama\s+saya|[Ss]aya|[Yy]a|[Dd]ok|[Ii]ya)\W+){0,3}" + _NAME)
_NOT_NAME = {"Dok", "Dokter", "Saya", "Ya", "Iya", "Pak", "Bu", "Ibu", "Bapak", "Pasien", "Sudah", "Tidak", "Nggak"}
_JOBS = (r"ibu rumah tangga|irt|petani|pekebun|peternak|nelayan|buruh(?: pabrik| tani| bangunan)?|kuli(?: bangunan)?|"
         r"tukang(?: bangunan| ojek| kayu)?|ojek(?: online)?|ojol|sopir|supir|driver|pedagang|berdagang|jualan|wiraswasta|"
         r"wirausaha|pengusaha|karyawan(?: swasta| pabrik| toko| bank)?|pegawai(?: negeri| swasta| kantor)?|pns|asn|"
         r"guru|dosen|mahasiswa|mahasiswi|pelajar|siswa|siswi|perawat|bidan|dokter|polisi|tni|tentara|satpam|security|"
         r"pensiunan|pensiun|tidak bekerja|belum bekerja|nganggur|pengangguran|programmer|admin|kasir|montir|penjahit")
JOB_RE = re.compile(
    rf"\b(?:kerja(?:nya)?|bekerja|pekerjaan(?:nya| saya)?|profesi(?:nya)?|sebagai|saya(?: seorang)?|jadi|sehari-hari)\s+"
    rf"(?:(?:saya|sebagai|jadi|di|itu|ya|dok|seorang|cuma|hanya)\s+){{0,3}}(?P<job>{_JOBS})\b", re.I)
JOB_ANS_RE = re.compile(rf"^\W*(?:(?:saya|ya|dok|iya|kerja|cuma|hanya|sebagai|jadi)\W+){{0,3}}(?P<job>{_JOBS})\b", re.I)
_PLACE = r"(?P<addr>(?:Jln?\.\s*)?[A-Z][\w'-]*(?:\s+(?:[A-Z0-9][\w'-]*|nomor|no|gang|jalan)){0,6})"
ALAMAT_RE = re.compile(
    r"\b(?:[Tt]inggal|[Rr]umah(?:nya| saya)?|[Aa]lamat(?:nya| saya| rumah)?|[Dd]omisili|[Bb]erasal)\s+(?:(?:saya|ya|dok|itu|nya|sekarang)\s+){0,2}"
    r"(?:(?:di|dari|ke)\s+)?" + _PLACE)
ALAMAT_ANS_RE = re.compile(r"^\W*(?:(?:[Ss]aya|[Yy]a|[Dd]ok|[Ii]ya|[Dd]i|[Tt]inggal|[Dd]ari)\W+){0,3}" + _PLACE)
_JOB_NORM = {"irt": "Ibu rumah tangga", "ojol": "Ojek online", "pns": "PNS", "asn": "ASN", "tni": "TNI",
             "nganggur": "Tidak bekerja", "pengangguran": "Tidak bekerja", "berdagang": "Pedagang",
             "jualan": "Pedagang", "pensiun": "Pensiunan", "supir": "Sopir"}
NO_MED_RE = re.compile(r"\b(?:belum|tidak|nggak|gak|enggak|ga|ndak)\s+(?:pernah\s+)?(?:minum|makan|konsumsi|pakai|beli)\s+obat", re.I)
SENT_END_RE = re.compile(r"[.?!\n]")
COMMA_RE = re.compile(r"[,;:]")


# ----------------------------------------------------------------------------- struktur data

@dataclass
class Entry:
    toks: tuple
    etype: str        # gejala | riwayat | obat | sosial
    eid: str
    allow_neg: bool = False  # khusus pola komposisi BAGIAN TUBUH + KELUHAN


@dataclass
class Entity:
    etype: str
    eid: str
    t0: int           # indeks token awal
    t1: int           # indeks token akhir (eksklusif)
    start: int
    end: int
    sent: int
    text: str
    n_phrase: int
    status: str = "positif"
    neg_trigger: tuple | None = None
    source: str = "kamus"
    extra: dict = field(default_factory=dict)


_TYPE_PRIORITY = {"riwayat": 0, "gejala": 1, "obat": 2, "sosial": 3}


class ClinicalNLP:
    def __init__(self, kb: KnowledgeBase, ner_model=None):
        self.kb = kb
        self.ner = ner_model
        k = kb.kamus
        self.fillers = set(phrase_tokens(" ".join(k["pengisi"])))
        neg = k["negasi"]
        self.neg_pre = sorted({phrase_tokens(p) for p in neg["pre"]}, key=len, reverse=True)
        self.neg_post = sorted({phrase_tokens(p) for p in neg["post"]}, key=len, reverse=True)
        self.neg_single = {t[0] for t in self.neg_pre if len(t) == 1}
        self.pseudo = set(phrase_tokens(" ".join(neg["pseudo"])))
        self.terminators = set(phrase_tokens(" ".join(neg["terminasi"])))
        self.list_conj = set(phrase_tokens(" ".join(neg["penghubung_daftar"])))
        self.ans_neg = {phrase_tokens(p) for p in neg["jawab_negatif"]}
        self.ans_pos = {phrase_tokens(p) for p in neg["jawab_positif"]}
        self.question_words = {phrase_tokens(p) for p in k["kata_tanya"]}
        self.family_words = {phrase_tokens(p) for p in k["kata_keluarga"]}
        self.history_words = {phrase_tokens(p) for p in k["kata_riwayat"]}
        self.chief_words = {phrase_tokens(p) for p in k["kata_keluhan_utama"]}
        self.body_parts = sorted({phrase_tokens(p) for p in k["bagian_tubuh"]}, key=len, reverse=True)
        self.directions = set(phrase_tokens(" ".join(k["arah_lokasi"])))
        self.characteristics = sorted({phrase_tokens(p) for p in k["karakteristik"]}, key=len, reverse=True)
        self.triggers = sorted({phrase_tokens(p) for p in k["pencetus"]}, key=len, reverse=True)
        self.drug_classes = {oid: [c.lower() for c in o.get("kelas", [])] for oid, o in k["obat"].items()}
        self.labels = {
            "riwayat": {rid: r["label"] for rid, r in k["riwayat_penyakit"].items()},
            "obat": {oid: o["label"] for oid, o in k["obat"].items()},
            "sosial": {sid: s["label"] for sid, s in k["sosial"].items()},
        }
        self._build_entries()

    # ------------------------------------------------------------------ kamus
    def _build_entries(self):
        k = self.kb.kamus
        entries: list[Entry] = []
        for sid, info in k["gejala"].items():
            for p in info["frasa"]:
                entries.append(Entry(phrase_tokens(p), "gejala", sid))
        for rule in k["komposisi_nyeri"]["aturan"]:
            for b in rule["bagian"]:
                bt = phrase_tokens(b)
                for w in rule["kata"]:
                    wt = phrase_tokens(w)
                    entries.append(Entry(wt + bt, "gejala", rule["gejala"], allow_neg=True))
                    entries.append(Entry(bt + wt, "gejala", rule["gejala"], allow_neg=True))
        for group, etype in (("riwayat_penyakit", "riwayat"), ("obat", "obat"), ("sosial", "sosial")):
            for eid, info in k[group].items():
                for p in info["frasa"]:
                    entries.append(Entry(phrase_tokens(p), etype, eid))
        self.index: dict[str, list[Entry]] = {}
        seen = set()
        for e in entries:
            key = (e.toks, e.etype, e.eid, e.allow_neg)
            if not e.toks or key in seen:
                continue
            seen.add(key)
            self.index.setdefault(e.toks[0], []).append(e)
        # daftar frasa gejala untuk normalisasi fuzzy hasil IndoBERT
        self.fuzzy_vocab = {}
        for sid, info in k["gejala"].items():
            for p in info["frasa"]:
                self.fuzzy_vocab[" ".join(phrase_tokens(p))] = sid

    # ------------------------------------------------------------------ util token
    @staticmethod
    def _gap_has(text: str, a: Token, b: Token, regex) -> bool:
        return bool(regex.search(text[a.end:b.start]))

    def _seq_at(self, toks: list[Token], i: int, seq: tuple) -> bool:
        if i + len(seq) > len(toks):
            return False
        if any(toks[i + j].norm != seq[j] for j in range(len(seq))):
            return False
        return all(toks[i + j].sent == toks[i].sent for j in range(len(seq)))

    def _match_any(self, toks, i, seqs) -> tuple | None:
        for s in seqs:  # seqs sudah diurutkan terpanjang dulu
            if self._seq_at(toks, i, s):
                return s
        return None

    # ------------------------------------------------------------------ kalimat
    def _sentences(self, text: str, toks: list[Token]) -> list[dict]:
        sents, cur = [], 0
        for i, t in enumerate(toks):
            if i > 0 and SENT_END_RE.search(text[toks[i - 1].end:t.start]):
                cur += 1
            t.sent = cur
        for s in range(cur + 1 if toks else 0):
            idx = [t.idx for t in toks if t.sent == s]
            last = toks[idx[-1]]
            nxt_start = toks[idx[-1] + 1].start if idx[-1] + 1 < len(toks) else len(text)
            tail = text[last.end:nxt_start]
            first_seq = self._match_any(toks, idx[0], sorted(self.question_words, key=len, reverse=True))
            sents.append({"t0": idx[0], "t1": idx[-1] + 1, "question": "?" in tail or first_seq is not None})
        return sents

    # ------------------------------------------------------------------ matcher
    def _match_entry(self, text, toks, i, e: Entry):
        j, k, skips, neg = i + 1, 1, 0, None
        while k < len(e.toks):
            if j >= len(toks) or toks[j].sent != toks[i].sent:
                return None
            if self._gap_has(text, toks[j - 1], toks[j], COMMA_RE):
                return None
            t = toks[j].norm
            if t == e.toks[k]:
                k, j, skips = k + 1, j + 1, 0
            elif t in self.fillers and skips < 3:
                skips, j = skips + 1, j + 1
            elif e.allow_neg and t in self.neg_single and skips < 3:
                if j + 1 < len(toks) and toks[j + 1].norm in self.pseudo:
                    return None
                neg = (j, j + 1)
                skips, j = skips + 1, j + 1
            else:
                return None
        return j, neg

    def _find_entities(self, text, toks) -> list[Entity]:
        cands = []
        for i, t in enumerate(toks):
            for e in self.index.get(t.norm, ()):
                r = self._match_entry(text, toks, i, e)
                if r is None:
                    continue
                j, neg = r
                cands.append((len(e.toks), _TYPE_PRIORITY[e.etype], -(j - i), i, j, e, neg))
        cands.sort(key=lambda c: (-c[0], c[1], -c[2], c[3]))
        taken = [False] * len(toks)
        ents = []
        for n_phrase, _, _, i, j, e, neg in cands:
            if any(taken[i:j]):
                continue
            for x in range(i, j):
                taken[x] = True
            ent = Entity(e.etype, e.eid, i, j, toks[i].start, toks[j - 1].end, toks[i].sent,
                         text[toks[i].start:toks[j - 1].end], n_phrase)
            if neg:
                ent.status, ent.neg_trigger = "negatif", neg
            ents.append(ent)
        ents.sort(key=lambda x: x.t0)
        return ents

    # ------------------------------------------------------------------ negasi
    def _apply_negation(self, text, toks, ents: list[Entity], sents) -> list[tuple]:
        inside = set()
        for en in ents:
            inside.update(range(en.t0, en.t1))
        used_triggers = []
        by_start = sorted(ents, key=lambda x: x.t0)

        # --- pemicu PRE (sebelum entitas) + rantai daftar
        i = 0
        while i < len(toks):
            if i in inside:
                i += 1
                continue
            seq = next((q for q in self.neg_pre if self._seq_at(toks, i, q)
                        and not any((i + x) in inside for x in range(len(q)))), None)
            if not seq:
                i += 1
                continue
            a, b = i, i + len(seq)
            i = b
            if b < len(toks) and toks[b].norm in self.pseudo:
                continue
            target = None
            for en in by_start:
                if en.t0 >= b and en.sent == toks[a].sent and en.t0 - b <= 4:
                    gap = [toks[x].norm for x in range(b, en.t0)]
                    if any(g in self.terminators for g in gap):
                        break
                    if en.t0 > b and self._gap_has(text, toks[b - 1], toks[en.t0], COMMA_RE):
                        break
                    target = en
                    break
                if en.t0 >= b:
                    break
            if target is None:
                continue
            chain = [target]
            cur = target
            for en in by_start:
                if en.t0 < cur.t1 or en in chain:
                    continue
                if en.sent != cur.sent or en.t0 - cur.t1 > 3:
                    break
                gap = [toks[x].norm for x in range(cur.t1, en.t0)]
                if not all(g in self.list_conj or g in self.fillers for g in gap):
                    break
                if gap and not any(g in self.list_conj for g in gap) and \
                        not self._gap_has(text, toks[cur.t1 - 1], toks[en.t0], COMMA_RE):
                    break
                # item daftar harus "polos": diikuti akhir kalimat / koma / penghubung
                nxt = en.t1
                bare = (nxt >= len(toks) or toks[nxt].sent != en.sent or
                        self._gap_has(text, toks[nxt - 1], toks[nxt], COMMA_RE) or
                        toks[nxt].norm in self.list_conj)
                if not bare:
                    break
                chain.append(en)
                cur = en
            for en in chain:
                if en.status == "positif":
                    en.status, en.neg_trigger = "negatif", (a, b)
            used_triggers.append((a, b))

        # --- pemicu POST (setelah entitas): "demamnya nggak ada, dok."
        for en in ents:
            if en.status != "positif" or sents[en.sent]["question"]:
                continue
            j, skips = en.t1, 0
            while j < len(toks) and toks[j].sent == en.sent and toks[j].norm in self.fillers \
                    and toks[j].norm not in self.neg_single and skips < 2:
                j, skips = j + 1, skips + 1
            if j >= len(toks) or toks[j].sent != en.sent:
                continue
            if self._gap_has(text, toks[j - 1], toks[j], COMMA_RE) and j > en.t1 - 1 and j != en.t1:
                continue
            seq = self._match_any(toks, j, self.neg_post)
            if not seq or any((j + x) in inside for x in range(len(seq))):
                continue
            k = j + len(seq)
            if k < len(toks) and toks[k].norm in self.pseudo:
                continue
            skips = 0
            while k < len(toks) and toks[k].sent == en.sent and toks[k].norm in self.fillers and skips < 2:
                k, skips = k + 1, skips + 1
            ends = (k >= len(toks) or toks[k].sent != en.sent or
                    self._gap_has(text, toks[k - 1], toks[k], COMMA_RE))
            if ends:
                en.status, en.neg_trigger = "negatif", (j, j + len(seq))
                used_triggers.append((j, j + len(seq)))
        return used_triggers

    def _apply_dialog(self, toks, ents, sents):
        """Entitas di kalimat tanya -> 'tanya', lalu dijawab kalimat berikutnya."""
        for en in ents:
            s = sents[en.sent]
            if not s["question"]:
                continue
            en.status = "tanya"
            if en.sent + 1 < len(sents):
                nxt = sents[en.sent + 1]
                i = nxt["t0"]
                if self._match_any(toks, i, sorted(self.ans_neg, key=len, reverse=True)):
                    en.status = "negatif"
                    en.extra["dijawab"] = "tidak"
                elif self._match_any(toks, i, sorted(self.ans_pos, key=len, reverse=True)):
                    en.status = "positif"
                    en.extra["dijawab"] = "ya"

    # ------------------------------------------------------------------ slot pendukung
    def _token_at_char(self, toks, pos) -> int | None:
        for t in toks:
            if t.end > pos:
                return t.idx
        return None

    def _durations(self, text, toks):
        out = []
        for m in DUR_RE.finditer(text):
            before = text[max(0, m.start() - 25):m.start()].lower()
            after = text[m.end():m.end() + 14].lower()
            if re.search(r"(umur|usia)\W*(\w+\W+){0,3}$", before):
                continue
            if re.search(r"(kali|bungkus|batang|gelas|botol|tablet|x)\W*$", before) or re.match(r"\W*(\d+|satu|dua|tiga|empat)?\s*kali|\s*sekali", after):
                continue
            unit = (m.group("unit") or m.group("unit2")).lower()
            num = parse_number(m.group("num")) if m.group("num") else 1.0
            if num is None:
                continue
            ti = self._token_at_char(toks, m.start())
            if ti is None:
                continue
            out.append({"text": m.group(0).strip(), "days": round(num * _UNIT_DAYS[unit], 2),
                        "start": m.start(), "end": m.end(), "t0": ti, "sent": toks[ti].sent})
        for m in REL_RE.finditer(text):
            rel = re.sub(r"\s+", " ", m.group("rel").lower()).replace("kemaren", "kemarin")
            base = rel if rel in _REL_DAYS else rel.split()[0]
            if any(d["start"] <= m.start() < d["end"] for d in out):
                continue
            ti = self._token_at_char(toks, m.start())
            if ti is None:
                continue
            out.append({"text": m.group(0).strip(), "days": _REL_DAYS.get(base, 1), "start": m.start(),
                        "end": m.end(), "t0": ti, "sent": toks[ti].sent})
        return sorted(out, key=lambda d: d["start"])

    def _scan_phrases(self, toks, seqs):
        out, i = [], 0
        while i < len(toks):
            s = self._match_any(toks, i, seqs)
            if s:
                out.append((i, i + len(s)))
                i += len(s)
            else:
                i += 1
        return out

    def _nearest_symptom(self, ents, sent, t0):
        same = [e for e in ents if e.etype == "gejala" and e.sent == sent]
        if not same:
            return None
        before = [e for e in same if e.t1 <= t0]
        if before:
            return max(before, key=lambda e: e.t1)
        return min(same, key=lambda e: e.t0)

    def _symptom_run(self, text, toks, gejala, target):
        """'batuk pilek sudah 3 hari' -> durasi berlaku untuk batuk DAN pilek."""
        run = [target]
        prev_list = sorted([e for e in gejala if e.sent == target.sent and e.t1 <= target.t0],
                           key=lambda e: e.t0, reverse=True)
        cur = target
        for e in prev_list:
            gap = [toks[x].norm for x in range(e.t1, cur.t0)]
            if self._gap_has(text, toks[e.t1 - 1], toks[cur.t0], COMMA_RE) or \
                    not all(g in self.list_conj or g in self.fillers for g in gap) or len(gap) > 2:
                break
            run.append(e)
            cur = e
        return run

    def _locations(self, text, toks, gejala_sents):
        out, i = [], 0
        while i < len(toks):
            bp = self._match_any(toks, i, self.body_parts)
            menjalar = toks[i].norm == "menjalar"
            if not bp and not menjalar:
                i += 1
                continue
            j = i + (len(bp) if bp else 1)
            if menjalar:  # "menjalar ke lengan kiri"
                while j < len(toks) and toks[j].sent == toks[i].sent and j - i < 6 and \
                        (toks[j].norm in {"ke", "sampai", "hingga"} or self._match_any(toks, j, self.body_parts)
                         or toks[j].norm in self.directions):
                    j += 1
                if j - i < 2:
                    i += 1
                    continue
            qual = 0
            while j < len(toks) and toks[j].sent == toks[i].sent and toks[j].norm in (self.directions | {"bagian"}) \
                    and qual < 3:
                j, qual = j + 1, qual + 1
            if toks[i].sent in gejala_sents:
                out.append({"t0": i, "t1": j, "start": toks[i].start, "end": toks[j - 1].end,
                            "text": text[toks[i].start:toks[j - 1].end], "qualified": qual > 0 or menjalar})
            i = j
        return out

    # ------------------------------------------------------------------ IndoBERT (opsional)
    def _merge_ner(self, text, toks, ents, sents):
        try:
            spans = self.ner.predict(text)
        except Exception as exc:  # model rusak / OOM -> tetap jalan dengan kamus
            print(f"[NER] gagal: {exc}")
            return []
        extra_triggers = []
        for sp in spans:
            label = sp["label"].upper()
            t0 = self._token_at_char(toks, sp["start"])
            if t0 is None:
                continue
            t1 = t0
            while t1 < len(toks) and toks[t1].start < sp["end"]:
                t1 += 1
            if label == "NEGASI":
                extra_triggers.append((t0, t1))
                continue
            if label != "GEJALA":
                continue
            if any(not (e.t1 <= t0 or e.t0 >= t1) for e in ents):
                continue  # sudah ditemukan kamus
            norm_text = " ".join(t.norm for t in toks[t0:t1])
            sid = self.fuzzy_vocab.get(norm_text)
            if sid is None:
                close = difflib.get_close_matches(norm_text, list(self.fuzzy_vocab), n=1, cutoff=0.8)
                sid = self.fuzzy_vocab[close[0]] if close else None
            ent = Entity("gejala" if sid else "gejala_lain", sid or norm_text, t0, t1, toks[t0].start,
                         toks[t1 - 1].end, toks[t0].sent, text[toks[t0].start:toks[t1 - 1].end], t1 - t0,
                         source="indobert")
            ents.append(ent)
        ents.sort(key=lambda x: x.t0)
        return extra_triggers

    # ------------------------------------------------------------------ API utama
    def analyze(self, text: str) -> dict:
        text = text or ""
        toks = tokenize(text)
        if not toks:
            return self._empty(text)
        sents = self._sentences(text, toks)
        ents = self._find_entities(text, toks)
        if self.ner is not None:
            self._merge_ner(text, toks, ents, sents)
        triggers = self._apply_negation(text, toks, ents, sents)
        self._apply_dialog(toks, ents, sents)

        durations = self._durations(text, toks)
        gejala = [e for e in ents if e.etype == "gejala"]
        gejala_sents = {e.sent for e in gejala}

        # durasi -> gejala terdekat (kalimat sama, atau kalimat tanya sebelumnya)
        for d in durations:
            target = self._nearest_symptom(ents, d["sent"], d["t0"])
            if target is None and d["sent"] > 0:
                prev = [e for e in gejala if e.sent == d["sent"] - 1]
                target = prev[-1] if prev else None
            if target is not None:
                d["gejala"] = target.eid
                run = self._symptom_run(text, toks, gejala, target)
                d["gejala_list"] = [e.eid for e in reversed(run)]
                for e in run:
                    e.extra.setdefault("durasi", d)

        # karakteristik & pencetus
        charac, trig = [], []
        for a, b in self._scan_phrases(toks, self.characteristics):
            near = self._nearest_symptom(ents, toks[a].sent, a)
            if near is None or any(e.t0 <= a and b <= e.t1 for e in gejala):
                continue
            item = {"text": text[toks[a].start:toks[b - 1].end], "start": toks[a].start, "end": toks[b - 1].end,
                    "gejala": near.eid}
            near.extra.setdefault("karakteristik", []).append(item["text"])
            charac.append(item)
        for a, b in self._scan_phrases(toks, self.triggers):
            if toks[a].sent not in gejala_sents and not any(abs(toks[a].sent - s) <= 1 for s in gejala_sents):
                continue
            near = self._nearest_symptom(ents, toks[a].sent, a)
            trig.append({"text": text[toks[a].start:toks[b - 1].end], "start": toks[a].start,
                         "end": toks[b - 1].end, "gejala": near.eid if near else None})

        locations = self._locations(text, toks, gejala_sents)

        # derivasi fitur: batuk >= 14 hari -> batuk_lama
        derived = []
        for e in gejala:
            d = e.extra.get("durasi")
            if e.eid.startswith("batuk") and e.status == "positif" and d and d["days"] >= 14:
                derived.append(("batuk_lama", f"batuk {d['text']}"))

        symptoms = self._aggregate_symptoms(gejala, derived)
        slots = self._slots(text, toks, sents, ents, symptoms, durations, charac, trig, locations)
        spans = self._spans(toks, ents, triggers, durations, charac, trig, locations, slots)
        return {"text": text, "spans": spans, "symptoms": symptoms, "slots": slots,
                "engine": "IndoBERT-NER + kamus + NegEx" if self.ner is not None else "Kamus + NegEx (baseline)",
                "n_tokens": len(toks), "n_sentences": len(sents)}

    def _empty(self, text):
        return {"text": text, "spans": [], "symptoms": [], "slots": self._slots(text, [], [], [], [], [], [], [], []),
                "engine": "Kamus + NegEx (baseline)", "n_tokens": 0, "n_sentences": 0}

    def _aggregate_symptoms(self, gejala, derived):
        agg: dict[str, dict] = {}
        rank = {"positif": 3, "negatif": 2, "tanya": 1}
        for e in gejala:
            info = agg.setdefault(e.eid, {
                "id": e.eid, "label": self.kb.symptom_label(e.eid),
                "sistem": self.kb.symptoms.get(e.eid, {}).get("sistem", "Lainnya"),
                "status": e.status, "mentions": [], "durasi": None, "karakteristik": [],
                "first_pos": e.start, "source": e.source})
            info["mentions"].append(e.text)
            if rank[e.status] > rank[info["status"]]:
                info["status"] = e.status
            d = e.extra.get("durasi")
            if d and (info["durasi"] is None or e.status == "positif"):
                info["durasi"] = {"text": d["text"], "days": d["days"]}
            for c in e.extra.get("karakteristik", []):
                if c not in info["karakteristik"]:
                    info["karakteristik"].append(c)
        for sid, why in derived:
            if sid not in agg or agg[sid]["status"] != "positif":
                agg[sid] = {"id": sid, "label": self.kb.symptom_label(sid),
                            "sistem": self.kb.symptoms[sid]["sistem"], "status": "positif",
                            "mentions": [why], "durasi": None, "karakteristik": [],
                            "first_pos": 10 ** 9, "source": "durasi"}
        return sorted(agg.values(), key=lambda s: s["first_pos"])

    def _slots(self, text, toks, sents, ents, symptoms, durations, charac, trig, locations):
        slots = {k: None for k in ("umur", "bb", "tb", "td", "suhu", "nadi", "rr", "spo2",
                                   "jk", "nama", "pekerjaan", "alamat", "keluhan_utama")}
        for k in ("gejala_positif", "gejala_negatif", "gejala_ditanyakan", "durasi", "lokasi", "karakteristik",
                  "pencetus", "riwayat_dahulu", "riwayat_keluarga", "obat", "alergi", "sosial"):
            slots[k] = []
        if not toks:
            return slots

        # umur
        m = AGE_RE.search(text)
        if m:
            v = parse_number(m.group("num"))
            if v and 0 < v < 120:
                slots["umur"] = {"value": int(v), "text": m.group(0), "start": m.start(), "end": m.end()}
        if slots["umur"] is None:
            for si, s in enumerate(sents[:-1]):
                stoks = {t.norm for t in toks[s["t0"]:s["t1"]]}
                if s["question"] and stoks & {"umur", "usia", "umurnya", "usianya"}:
                    nxt = sents[si + 1]
                    seg_start = toks[nxt["t0"]].start
                    seg = text[seg_start:toks[nxt["t1"] - 1].end]
                    mm = AGE_ANS_RE.search(seg)
                    if mm:
                        v = parse_number(mm.group("num"))
                        if v and 0 < v < 120:
                            slots["umur"] = {"value": int(v), "text": mm.group(0).strip(),
                                             "start": seg_start + mm.start("num"), "end": seg_start + mm.end()}
                            break

        # tanda vital yang diucapkan
        m = TD_RE.search(text)
        if m:
            sy, di = int(m.group("sys")), int(m.group("dia"))
            if 60 <= sy <= 260 and 30 <= di <= 160 and sy > di:
                slots["td"] = {"sys": sy, "dia": di, "text": m.group(0), "start": m.start(), "end": m.end()}
        for m in SUHU_RE.finditer(text):
            kw = m.group(0).split()[0].lower()
            if not kw.startswith("suhu") and not (m.group("deg") or m.group("dec")):
                continue
            t = float(m.group("t")) + (int(m.group("dec")) / 10 if m.group("dec") else 0)
            slots["suhu"] = {"value": t, "text": m.group(0), "start": m.start(), "end": m.end()}
            break
        m = NADI_RE.search(text)
        if m and 30 <= int(m.group("n")) <= 220:
            slots["nadi"] = {"value": int(m.group("n")), "text": m.group(0), "start": m.start(), "end": m.end()}
        m = BB_RE.search(text)
        if m:
            w = float(m.group("w").replace(",", "."))
            if 2 <= w <= 300:
                slots["bb"] = {"value": w, "text": m.group(0), "start": m.start(), "end": m.end()}
        m = TB_RE.search(text)
        if m:
            h = float(m.group("h").replace(",", "."))
            if 40 <= h <= 230:
                slots["tb"] = {"value": h, "text": m.group(0), "start": m.start(), "end": m.end()}
        m = RR_RE.search(text)
        if m and 6 <= int(m.group("n")) <= 60:
            slots["rr"] = {"value": int(m.group("n")), "text": m.group(0), "start": m.start(), "end": m.end()}
        m = SPO2_RE.search(text)
        if m and 50 <= int(m.group("n")) <= 100:
            slots["spo2"] = {"value": int(m.group("n")), "text": m.group(0), "start": m.start(), "end": m.end()}

        # tanda vital & identitas yang dijawab setelah pertanyaan dokter ("Beratnya berapa? 55 kilo dok.")
        def qa(keys, regex, conv):
            for si, s in enumerate(sents[:-1]):
                stoks = {t.norm for t in toks[s["t0"]:s["t1"]]}
                if not (s["question"] and stoks & keys):
                    continue
                nxt = sents[si + 1]
                seg_start = toks[nxt["t0"]].start
                seg = text[seg_start:toks[nxt["t1"] - 1].end]
                mm = regex.search(seg)
                if mm:
                    v = conv(mm)
                    if v is not None:
                        g = mm.lastgroup or 0
                        return {"value": v, "text": mm.group(g).strip(), "start": seg_start + mm.start(g),
                                "end": seg_start + mm.end(g)}
            return None

        def num_in(lo, hi, cast=float):
            def conv(mm):
                v = parse_number(mm.group("num"))
                return cast(v) if v is not None and lo <= v <= hi else None
            return conv

        ans_num = re.compile(rf"^\W*(?:(?:sekitar|kurang lebih|kira-kira|ya|dok|iya|saya|cuma|terakhir)\W+){{0,3}}"
                             rf"(?P<num>{NUM})", re.I)
        if slots["bb"] is None:
            slots["bb"] = qa({"berat", "bb", "beratnya", "timbang", "ditimbang"}, ans_num, num_in(2, 300))
        if slots["tb"] is None:
            slots["tb"] = qa({"tinggi", "tb", "tingginya"}, ans_num, num_in(40, 230))
        if slots["nadi"] is None:
            slots["nadi"] = qa({"nadi", "nadinya"}, ans_num, num_in(30, 220, int))
        if slots["suhu"] is None:
            slots["suhu"] = qa({"suhu", "suhunya"}, re.compile(
                r"^\W*(?:(?:sekitar|kurang lebih|ya|dok|iya|tadi|sampai)\W+){0,3}(?P<num>(?:3\d|4[0-2])(?:[.,]\d)?)"),
                num_in(30, 43))

        # identitas
        m = JK_RE.search(text)
        if m:
            slots["jk"] = {"value": _JK_WORDS[m.group("jk").lower()], "text": m.group(0),
                           "start": m.start("jk"), "end": m.end("jk")}
        else:
            slots["jk"] = qa({"kelamin", "laki", "perempuan", "pria", "wanita"}, JK_ANS_RE,
                             lambda mm: _JK_WORDS[mm.group("jk").lower()])

        def clean_name(n):
            words = [w for w in n.split() if w not in _NOT_NAME]
            while words and words[-1] in _NOT_NAME:
                words.pop()
            return " ".join(words) if words else None

        m = NAMA_RE.search(text)
        nm = clean_name(m.group("nama")) if m else None
        if nm:
            slots["nama"] = {"value": nm, "text": m.group(0), "start": m.start("nama"), "end": m.start("nama") + len(nm)}
        else:
            slots["nama"] = qa({"nama", "namanya"}, NAMA_ANS_RE, lambda mm: clean_name(mm.group("nama")))

        def norm_job(j):
            j = j.lower().strip()
            return _JOB_NORM.get(j, j[:1].upper() + j[1:])

        m = JOB_RE.search(text)
        if m:
            slots["pekerjaan"] = {"value": norm_job(m.group("job")), "text": m.group(0),
                                  "start": m.start("job"), "end": m.end("job")}
        else:
            slots["pekerjaan"] = qa({"kerja", "pekerjaan", "pekerjaannya", "bekerja", "profesi"}, JOB_ANS_RE,
                                    lambda mm: norm_job(mm.group("job")))

        m = ALAMAT_RE.search(text)
        if m:
            slots["alamat"] = {"value": m.group("addr").strip(" .,"), "text": m.group(0),
                               "start": m.start("addr"), "end": m.end("addr")}
        else:
            slots["alamat"] = qa({"tinggal", "alamat", "alamatnya", "rumahnya", "domisili"}, ALAMAT_ANS_RE,
                                 lambda mm: mm.group("addr").strip(" .,") or None)

        # gejala per status
        for s in symptoms:
            item = {"id": s["id"], "label": s["label"], "durasi": s["durasi"]["text"] if s["durasi"] else None,
                    "karakteristik": s["karakteristik"]}
            {"positif": slots["gejala_positif"], "negatif": slots["gejala_negatif"],
             "tanya": slots["gejala_ditanyakan"]}[s["status"]].append(item)

        # keluhan utama
        pos_ents = [e for e in ents if e.etype == "gejala" and e.status == "positif"]
        chief = None
        chief_seqs = sorted(self.chief_words, key=len, reverse=True)
        for si, s in enumerate(sents):
            if any(self._match_any(toks, i, chief_seqs) for i in range(s["t0"], s["t1"])):
                cands = [e for e in pos_ents if e.sent in (si, si + 1)]
                if cands:
                    chief = min(cands, key=lambda e: e.t0)
                    break
        if chief is None and pos_ents:
            chief = pos_ents[0]
        if chief is not None:
            d = next((s["durasi"] for s in symptoms if s["id"] == chief.eid), None)
            slots["keluhan_utama"] = {"id": chief.eid, "label": self.kb.symptom_label(chief.eid),
                                      "durasi": d["text"] if d else None}

        slots["durasi"] = [{"text": d["text"], "days": d["days"],
                            "gejala": ", ".join(dict.fromkeys(self.kb.symptom_label(g) for g in d.get("gejala_list", [d["gejala"]])))
                            if d.get("gejala") else None}
                           for d in durations]
        seen = set()
        for loc in locations:
            inside_symptom = any(e.etype == "gejala" and e.start <= loc["start"] and loc["end"] <= e.end for e in ents)
            if (loc["qualified"] or not inside_symptom) and loc["text"].lower() not in seen:
                seen.add(loc["text"].lower())
                slots["lokasi"].append(loc["text"])
        slots["karakteristik"] = [{"text": c["text"], "gejala": self.kb.symptom_label(c["gejala"])} for c in charac]
        slots["pencetus"] = list(dict.fromkeys(t["text"] for t in trig))

        # riwayat penyakit: dahulu vs keluarga
        fam_seqs = sorted(self.family_words, key=len, reverse=True)
        for e in [x for x in ents if x.etype == "riwayat"]:
            s = sents[e.sent]
            fam = any(self._match_any(toks, i, fam_seqs) for i in range(s["t0"], s["t1"]))
            if not fam and e.status != "positif" and e.extra.get("dijawab") and e.sent + 1 < len(sents):
                n = sents[e.sent + 1]
                fam = any(self._match_any(toks, i, fam_seqs) for i in range(n["t0"], n["t1"]))
            item = {"id": e.eid, "label": self.labels["riwayat"].get(e.eid, e.eid), "status": e.status,
                    "text": e.text}
            target = slots["riwayat_keluarga"] if fam else slots["riwayat_dahulu"]
            if not any(r["id"] == item["id"] and r["status"] == item["status"] for r in target):
                target.append(item)

        # alergi + obat
        allergen_ents = set()
        for i, t in enumerate(toks):
            if t.norm != "alergi":
                continue
            s = sents[t.sent]
            window_pre = [toks[x].norm for x in range(max(s["t0"], i - 3), i)]
            window_post = [toks[x].norm for x in range(i + 1, min(s["t1"], i + 4))]
            denied = any(w in self.neg_single for w in window_pre) or \
                (window_post and any(w in self.neg_single for w in window_post[:3]) and
                 not any(e.etype == "obat" and e.t0 > i and e.t0 - i <= 4 for e in ents))
            answer_sent = None
            if s["question"] and t.sent + 1 < len(sents):
                answer_sent = sents[t.sent + 1]
                if self._match_any(toks, answer_sent["t0"], sorted(self.ans_neg, key=len, reverse=True)):
                    denied = True
            if denied:
                slots["alergi"].append({"text": "Tidak ada alergi (disangkal)", "status": "negatif",
                                        "obat_id": None, "kelas": []})
                continue
            found = [e for e in ents if e.etype == "obat" and e.sent == t.sent and 0 < e.t0 - i <= 5]
            if answer_sent is not None:
                found += [e for e in ents if e.etype == "obat" and e.sent == t.sent + 1]
            for e in found:
                allergen_ents.add(id(e))
                slots["alergi"].append({"text": self.labels["obat"].get(e.eid, e.text), "status": "positif",
                                        "obat_id": e.eid, "kelas": self.drug_classes.get(e.eid, []),
                                        "start": e.start, "end": e.end})
            if not found and answer_sent is None:
                words = [toks[x] for x in range(i + 1, min(s["t1"], i + 5))
                         if toks[x].norm not in self.fillers | {"obat", "terhadap", "dengan", "makanan", "apa"}]
                if words:
                    slots["alergi"].append({"text": words[0].text, "status": "positif", "obat_id": None,
                                            "kelas": [words[0].norm]})
        for e in [x for x in ents if x.etype == "obat" and id(x) not in allergen_ents]:
            item = {"id": e.eid, "label": self.labels["obat"].get(e.eid, e.eid), "status": e.status, "text": e.text}
            if not any(o["id"] == item["id"] for o in slots["obat"]):
                slots["obat"].append(item)
        m = NO_MED_RE.search(text)
        if m and not slots["obat"]:
            slots["obat"].append({"id": "tidak_ada", "label": "Belum minum obat", "status": "negatif",
                                  "text": m.group(0)})
        for e in [x for x in ents if x.etype == "sosial"]:
            item = {"id": e.eid, "label": self.labels["sosial"].get(e.eid, e.eid), "status": e.status, "text": e.text}
            if not any(o["id"] == item["id"] for o in slots["sosial"]):
                slots["sosial"].append(item)
        for e in [x for x in ents if x.etype == "gejala_lain"]:
            slots.setdefault("gejala_lain", []).append(e.text)
        return slots

    def _spans(self, toks, ents, triggers, durations, charac, trig, locations, slots):
        spans = []
        alergi_pos = {(a.get("start"), a.get("end")) for a in slots["alergi"] if a.get("start") is not None}
        for e in ents:
            if e.etype == "gejala":
                spans.append({"start": e.start, "end": e.end, "type": "gejala", "status": e.status,
                              "id": e.eid, "label": self.kb.symptom_label(e.eid), "prio": 0})
            elif e.etype == "gejala_lain":
                spans.append({"start": e.start, "end": e.end, "type": "gejala_lain", "status": e.status,
                              "label": "Gejala lain (belum terpetakan)", "prio": 0})
            else:
                etype = "alergi" if (e.start, e.end) in alergi_pos else e.etype
                spans.append({"start": e.start, "end": e.end, "type": etype, "status": e.status, "id": e.eid,
                              "label": self.labels.get(e.etype, {}).get(e.eid, e.eid), "prio": 1})
        for d in durations:
            spans.append({"start": d["start"], "end": d["end"], "type": "durasi", "label": f"Durasi ~{d['days']} hari",
                          "prio": 2})
        ident = {"umur": "Umur", "jk": "Jenis kelamin", "nama": "Nama", "pekerjaan": "Pekerjaan", "alamat": "Alamat"}
        for key in ("umur", "jk", "nama", "pekerjaan", "alamat", "td", "suhu", "nadi", "bb", "tb", "rr", "spo2"):
            v = slots.get(key)
            if v and "start" in v:
                spans.append({"start": v["start"], "end": v["end"], "type": "umur" if key in ident else "vital",
                              "label": ident.get(key, key.upper()), "prio": 2})
        for a, b in triggers:
            spans.append({"start": toks[a].start, "end": toks[b - 1].end, "type": "negasi",
                          "label": "Pemicu negasi", "prio": 3})
        for c in charac:
            spans.append({"start": c["start"], "end": c["end"], "type": "karakteristik", "label": "Karakteristik",
                          "prio": 4})
        for t in trig:
            spans.append({"start": t["start"], "end": t["end"], "type": "pencetus", "label": "Faktor pencetus",
                          "prio": 4})
        for loc in locations:
            spans.append({"start": loc["start"], "end": loc["end"], "type": "lokasi", "label": "Lokasi", "prio": 5})
        spans.sort(key=lambda s: (s["prio"], s["start"]))
        chosen = []
        for s in spans:
            if all(s["end"] <= c["start"] or s["start"] >= c["end"] for c in chosen):
                chosen.append(s)
        for c in chosen:
            c.pop("prio", None)
        return sorted(chosen, key=lambda s: s["start"])


def symptom_vector_from_analysis(analysis: dict, include_asked: bool = False) -> dict:
    """{gejala_id: +1 positif / -1 disangkal} dari hasil analyze()."""
    out = {}
    for s in analysis["symptoms"]:
        if s["status"] == "positif" or (include_asked and s["status"] == "tanya"):
            out[s["id"]] = 1
        elif s["status"] == "negatif":
            out[s["id"]] = -1
    return out
