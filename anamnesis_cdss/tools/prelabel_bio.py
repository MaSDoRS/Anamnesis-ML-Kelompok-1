"""Pra-anotasi transkrip ke format BIO (CoNLL) memakai mesin kamus + NegEx.

Tujuan: mempercepat anotasi manual. Anotator cukup MENGOREKSI label (bukan dari nol).
Hasil koreksi menjadi data latih IndoBERT dan gold standard evaluasi.

Pemakaian:
    python tools/prelabel_bio.py data/transkrip/  data/anotasi/prelabel.conll
(folder berisi file .txt, satu transkrip anamnesis per file)
"""
from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tools"))

from conll import spans_to_bio, tokens_with_offsets, write_conll  # noqa: E402
from cdss.knowledge import load_kb  # noqa: E402
from cdss.nlp import ClinicalNLP  # noqa: E402


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    files = sorted(src.glob("*.txt")) if src.is_dir() else [src]
    if not files:
        sys.exit(f"Tidak ada file .txt di {src}")
    nlp = ClinicalNLP(load_kb())
    docs = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        toks = tokens_with_offsets(text)
        tags = spans_to_bio(toks, nlp.analyze(text)["spans"])
        docs.append({"doc": f.name, "tokens": [t[0] for t in toks], "tags": tags})
    out.parent.mkdir(parents=True, exist_ok=True)
    write_conll(docs, out)
    n_ent = sum(t.startswith("B-") for d in docs for t in d["tags"])
    print(f"[OK] {len(docs)} dokumen, {n_ent} entitas pra-label -> {out}")


if __name__ == "__main__":
    main()
