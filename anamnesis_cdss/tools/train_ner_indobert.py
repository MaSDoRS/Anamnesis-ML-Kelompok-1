"""Fine-tune IndoBERT untuk NER keluhan (GEJALA, LOKASI, DURASI, NEGASI) skema BIO.

Prasyarat (paket berat, ~2 GB; GPU disarankan, CPU tetap bisa untuk data kecil):
    pip install -r requirements-ner.txt

Data: file CoNLL hasil anotasi (token<TAB>label), dibuat dengan tools/prelabel_bio.py
lalu dikoreksi manual. Pisahkan per DOKUMEN (bukan per kalimat) agar tidak bocor.

Pemakaian:
    python tools/train_ner_indobert.py --train data/anotasi/train.conll --dev data/anotasi/dev.conll
    python tools/train_ner_indobert.py --train ... --dev ... --test data/anotasi/test.conll --epochs 8

Model tersimpan di models/indobert-ner/ dan otomatis dipakai app.py saat dijalankan ulang.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))

from conll import LABELS, prf, read_conll  # noqa: E402

L2I = {l: i for i, l in enumerate(LABELS)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", required=True)
    ap.add_argument("--dev", required=True)
    ap.add_argument("--test")
    ap.add_argument("--base-model", default="indobenchmark/indobert-base-p1")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--max-len", type=int, default=256)
    ap.add_argument("--out", default=str(BASE / "models" / "indobert-ner"))
    a = ap.parse_args()

    import numpy as np
    import torch
    from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification,
                              Trainer, TrainingArguments)

    tok = AutoTokenizer.from_pretrained(a.base_model)

    def chunks(docs):
        """Pecah dokumen panjang per kalimat agar muat max_len, tetap dalam satu dokumen."""
        out = []
        for d in docs:
            cur_t, cur_g = [], []
            for t, g in zip(d["tokens"], d["tags"]):
                cur_t.append(t)
                cur_g.append(g if g in L2I else "O")
                if t in {".", "?", "!"} and len(cur_t) > 40:
                    out.append((cur_t, cur_g))
                    cur_t, cur_g = [], []
            if cur_t:
                out.append((cur_t, cur_g))
        return out

    def encode(docs):
        feats = []
        for words, tags in chunks(docs):
            enc = tok(words, is_split_into_words=True, truncation=True, max_length=a.max_len)
            labels, prev = [], None
            for wid in enc.word_ids():
                labels.append(-100 if wid is None or wid == prev else L2I[tags[wid]])
                prev = wid
            enc["labels"] = labels
            feats.append(enc)
        return feats

    class DS(torch.utils.data.Dataset):
        def __init__(self, f):
            self.f = f

        def __len__(self):
            return len(self.f)

        def __getitem__(self, i):
            return self.f[i]

    train_docs, dev_docs = read_conll(a.train), read_conll(a.dev)
    train_ds, dev_ds = DS(encode(train_docs)), DS(encode(dev_docs))
    model = AutoModelForTokenClassification.from_pretrained(
        a.base_model, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=L2I)

    def to_docs(pred_ids, label_ids):
        g_docs, p_docs = [], []
        for p, l in zip(pred_ids, label_ids):
            keep = l != -100
            g_docs.append({"tags": [LABELS[x] for x in l[keep]]})
            p_docs.append({"tags": [LABELS[x] for x in p[keep]]})
        return g_docs, p_docs

    def compute_metrics(ev):
        logits, labels = ev
        g, p = to_docs(np.argmax(logits, -1), labels)
        res = prf(g, p)
        return {"macro_f1": res.get("MACRO", {}).get("f1", 0.0),
                **{f"f1_{k}": v["f1"] for k, v in res.items() if k != "MACRO"}}

    args = TrainingArguments(output_dir=str(BASE / "models" / "_ner_ckpt"), num_train_epochs=a.epochs,
                             learning_rate=a.lr, per_device_train_batch_size=a.batch,
                             per_device_eval_batch_size=a.batch, weight_decay=0.01, warmup_ratio=0.1,
                             eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True,
                             metric_for_best_model="macro_f1", save_total_limit=1, logging_steps=10,
                             report_to=[], seed=42)
    trainer = Trainer(model=model, args=args, train_dataset=train_ds, eval_dataset=dev_ds,
                      data_collator=DataCollatorForTokenClassification(tok), compute_metrics=compute_metrics)
    trainer.train()
    trainer.save_model(a.out)
    tok.save_pretrained(a.out)
    report = {"dev": trainer.evaluate()}
    if a.test:
        test_ds = DS(encode(read_conll(a.test)))
        pred = trainer.predict(test_ds)
        g, p = to_docs(np.argmax(pred.predictions, -1), pred.label_ids)
        report["test"] = prf(g, p)
        print(json.dumps(report["test"], indent=2))
    Path(a.out, "laporan_ner.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[OK] model tersimpan di {a.out}")


if __name__ == "__main__":
    main()
