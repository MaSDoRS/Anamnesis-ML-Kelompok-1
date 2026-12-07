"""Evaluasi komponen sesuai metrik proposal.

  WER speech-to-text:
      python tools/evaluate.py wer --ref data/eval/ref --hyp data/eval/hyp
      (folder berisi .txt dengan nama file sama; ref = transkrip manual tervalidasi)
  WER langsung dari audio (Whisper lokal):
      python tools/evaluate.py wer-audio --audio data/eval/audio --ref data/eval/ref --model small
  NER (precision/recall/F1 per entitas, exact match):
      python tools/evaluate.py ner --gold gold.conll --pred pred.conll
  Baseline kamus + NegEx terhadap gold standard:
      python tools/evaluate.py ner-baseline --gold gold.conll
  Kesepakatan antar-anotator (Cohen's kappa tingkat token + F1 antar-anotator):
      python tools/evaluate.py kappa --a anotator1.conll --b anotator2.conll
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tools"))

from conll import prf, read_conll, spans_to_bio  # noqa: E402


# ----------------------------------------------------------------------------- WER
def norm_words(text: str) -> list[str]:
    text = text.lower().replace("-", " ")
    text = re.sub(r"[^\w\s/]", " ", text)
    return text.split()


def edit_ops(ref: list[str], hyp: list[str]):
    """Levenshtein tingkat kata -> (S, D, I)."""
    n, m = len(ref), len(hyp)
    d = [[(0, 0, 0, 0)] * (m + 1) for _ in range(n + 1)]  # (biaya, S, D, I)
    for i in range(1, n + 1):
        d[i][0] = (i, 0, i, 0)
    for j in range(1, m + 1):
        d[0][j] = (j, 0, 0, j)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ref[i - 1] == hyp[j - 1]:
                d[i][j] = d[i - 1][j - 1]
                continue
            s, de, ins = d[i - 1][j - 1], d[i - 1][j], d[i][j - 1]
            d[i][j] = min((s[0] + 1, s[1] + 1, s[2], s[3]), (de[0] + 1, de[1], de[2] + 1, de[3]),
                          (ins[0] + 1, ins[1], ins[2], ins[3] + 1))
    return d[n][m][1:]


def wer_report(pairs):
    tot = {"S": 0, "D": 0, "I": 0, "N": 0}
    rows = []
    for name, ref, hyp in pairs:
        r, h = norm_words(ref), norm_words(hyp)
        s, de, i = edit_ops(r, h)
        rows.append((name, (s + de + i) / max(len(r), 1), len(r)))
        for k, v in zip("SDIN", (s, de, i, len(r))):
            tot[k] += v
    for name, w, n in rows:
        print(f"  {name:40s} WER {w * 100:6.2f}%  ({n} kata)")
    overall = (tot["S"] + tot["D"] + tot["I"]) / max(tot["N"], 1)
    print(f"\n  WER keseluruhan: {overall * 100:.2f}%  (S={tot['S']} D={tot['D']} I={tot['I']} N={tot['N']})")
    return overall


def cmd_wer(a):
    pairs = []
    for ref in sorted(Path(a.ref).glob("*.txt")):
        hyp = Path(a.hyp) / ref.name
        if not hyp.exists():
            print(f"  [lewati] {ref.name}: tidak ada hipotesis")
            continue
        pairs.append((ref.name, ref.read_text(encoding="utf-8"), hyp.read_text(encoding="utf-8")))
    wer_report(pairs)


def cmd_wer_audio(a):
    from cdss.stt import WhisperSTT
    stt = WhisperSTT(a.model, a.device, BASE / "models" / "whisper")
    stt._load()
    if not stt.ready:
        sys.exit(stt.error)
    out_dir = Path(a.ref).parent / f"hyp_{a.model}"
    out_dir.mkdir(exist_ok=True)
    pairs = []
    for audio in sorted(Path(a.audio).iterdir()):
        if audio.suffix.lower() not in {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".flac"}:
            continue
        ref = Path(a.ref) / (audio.stem + ".txt")
        if not ref.exists():
            print(f"  [lewati] {audio.name}: tidak ada referensi {ref.name}")
            continue
        hyp = stt.transcribe_file(str(audio))["text"]
        (out_dir / ref.name).write_text(hyp, encoding="utf-8")
        pairs.append((audio.name, ref.read_text(encoding="utf-8"), hyp))
    print(f"  (hipotesis disimpan di {out_dir})")
    wer_report(pairs)


# ----------------------------------------------------------------------------- NER
def print_prf(res):
    print(f"  {'Entitas':10s} {'Precision':>10s} {'Recall':>8s} {'F1':>8s} {'Support':>8s}")
    for k, v in res.items():
        print(f"  {k:10s} {v['precision']:10.3f} {v['recall']:8.3f} {v['f1']:8.3f} {v.get('support', ''):>8}")


def cmd_ner(a):
    print_prf(prf(read_conll(a.gold), read_conll(a.pred)))


def cmd_ner_baseline(a):
    from cdss.knowledge import load_kb
    from cdss.nlp import ClinicalNLP
    nlp = ClinicalNLP(load_kb())
    gold = read_conll(a.gold)
    pred = []
    for d in gold:
        text, offs, pos = "", [], 0
        for t in d["tokens"]:
            if text and not re.fullmatch(r"[^\w\s]", t):
                text += " "
            start = len(text)
            text += t
            offs.append((t, start, len(text)))
        pred.append({"doc": d["doc"], "tokens": d["tokens"], "tags": spans_to_bio(offs, nlp.analyze(text)["spans"])})
    res = prf(gold, pred)
    print_prf(res)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=2), encoding="utf-8")


def cmd_kappa(a):
    from sklearn.metrics import cohen_kappa_score
    da, db = read_conll(a.a), read_conll(a.b)
    ta, tb = [], []
    for x, y in zip(da, db):
        if x["tokens"] != y["tokens"]:
            sys.exit(f"Token dokumen '{x['doc']}' berbeda antar-anotator; samakan tokenisasi dulu.")
        ta += x["tags"]
        tb += y["tags"]
    print(f"  Cohen's kappa (token, {len(ta)} token): {cohen_kappa_score(ta, tb):.3f}")
    print("  F1 antar-anotator (anotator A sebagai acuan):")
    print_prf(prf(da, db))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("wer"); p.add_argument("--ref", required=True); p.add_argument("--hyp", required=True)
    p.set_defaults(fn=cmd_wer)
    p = sub.add_parser("wer-audio"); p.add_argument("--audio", required=True); p.add_argument("--ref", required=True)
    p.add_argument("--model", default="small"); p.add_argument("--device", default="auto"); p.set_defaults(fn=cmd_wer_audio)
    p = sub.add_parser("ner"); p.add_argument("--gold", required=True); p.add_argument("--pred", required=True)
    p.set_defaults(fn=cmd_ner)
    p = sub.add_parser("ner-baseline"); p.add_argument("--gold", required=True); p.add_argument("--out")
    p.set_defaults(fn=cmd_ner_baseline)
    p = sub.add_parser("kappa"); p.add_argument("--a", required=True); p.add_argument("--b", required=True)
    p.set_defaults(fn=cmd_kappa)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
