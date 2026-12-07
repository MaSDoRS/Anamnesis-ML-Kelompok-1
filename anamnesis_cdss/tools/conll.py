"""Utilitas format CoNLL (token<TAB>label BIO) yang dipakai alat anotasi & evaluasi."""
from __future__ import annotations

import re
from pathlib import Path

WORD_OR_PUNCT = re.compile(r"[A-Za-z0-9À-ɏ]+(?:['\-][A-Za-z0-9À-ɏ]+)*|[^\w\s]")
SPAN_TO_LABEL = {"gejala": "GEJALA", "gejala_lain": "GEJALA", "lokasi": "LOKASI", "durasi": "DURASI",
                 "negasi": "NEGASI"}
LABELS = ["O", "B-GEJALA", "I-GEJALA", "B-LOKASI", "I-LOKASI", "B-DURASI", "I-DURASI", "B-NEGASI", "I-NEGASI"]


def read_conll(path) -> list[dict]:
    """-> [{doc, tokens:[...], tags:[...]}] satu item per dokumen (pemisah baris '# doc:')."""
    docs, cur = [], None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("# doc:"):
            cur = {"doc": line[6:].strip(), "tokens": [], "tags": []}
            docs.append(cur)
            continue
        if not line.strip() or line.startswith("#"):
            continue
        if cur is None:
            cur = {"doc": "doc1", "tokens": [], "tags": []}
            docs.append(cur)
        parts = line.split("\t")
        cur["tokens"].append(parts[0])
        cur["tags"].append(parts[1].strip() if len(parts) > 1 else "O")
    return docs


def write_conll(docs, path):
    with open(path, "w", encoding="utf-8") as f:
        for d in docs:
            f.write(f"# doc: {d['doc']}\n")
            for t, g in zip(d["tokens"], d["tags"]):
                f.write(f"{t}\t{g}\n")
            f.write("\n")


def tokens_with_offsets(text):
    return [(m.group(0), m.start(), m.end()) for m in WORD_OR_PUNCT.finditer(text)]


def spans_to_bio(toks, spans):
    tags = ["O"] * len(toks)
    for sp in spans:
        lab = SPAN_TO_LABEL.get(sp["type"])
        if not lab:
            continue
        first = True
        for i, (_, s, e) in enumerate(toks):
            if s >= sp["start"] and e <= sp["end"]:
                tags[i] = ("B-" if first else "I-") + lab
                first = False
    return tags


def entities(tags):
    """BIO -> set {(awal, akhir, label)} (evaluasi exact match tingkat entitas)."""
    out, start, lab = set(), None, None
    for i, t in enumerate(list(tags) + ["O"]):
        if t.startswith("B-") or t == "O" or (t.startswith("I-") and t[2:] != lab):
            if start is not None:
                out.add((start, i, lab))
                start, lab = None, None
            if t.startswith("B-") or t.startswith("I-"):
                start, lab = i, t[2:]
    return out


def prf(gold_docs, pred_docs):
    labels = sorted({l[2:] for d in gold_docs for l in d["tags"] if l != "O"} |
                    {l[2:] for d in pred_docs for l in d["tags"] if l != "O"})
    stats = {l: [0, 0, 0] for l in labels}  # tp, fp, fn
    for g, p in zip(gold_docs, pred_docs):
        ge, pe = entities(g["tags"]), entities(p["tags"])
        for l in labels:
            gl = {e for e in ge if e[2] == l}
            pl = {e for e in pe if e[2] == l}
            stats[l][0] += len(gl & pl)
            stats[l][1] += len(pl - gl)
            stats[l][2] += len(gl - pl)
    res = {}
    for l, (tp, fp, fn) in stats.items():
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        res[l] = {"precision": round(p, 4), "recall": round(r, 4),
                  "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0, "support": tp + fn}
    if res:
        res["MACRO"] = {k: round(sum(v[k] for v in res.values()) / len(res), 4) for k in ("precision", "recall", "f1")}
    return res
