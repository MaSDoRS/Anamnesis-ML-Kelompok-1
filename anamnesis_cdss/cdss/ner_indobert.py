"""Pembungkus model IndoBERT NER hasil fine-tune (opsional).

Aktif otomatis bila folder models/indobert-ner/ berisi model hasil
tools/train_ner_indobert.py dan paket transformers + torch terpasang.
Label yang dikenali: GEJALA, LOKASI, DURASI, NEGASI (skema BIO).
"""
from __future__ import annotations

from pathlib import Path


class IndoBertNER:
    def __init__(self, model_dir: Path):
        from transformers import pipeline  # impor lambat: paket berat & opsional
        self.pipe = pipeline("token-classification", model=str(model_dir), tokenizer=str(model_dir),
                             aggregation_strategy="simple", device=-1)

    def predict(self, text: str) -> list[dict]:
        if not text.strip():
            return []
        out = []
        for e in self.pipe(text):
            out.append({"start": int(e["start"]), "end": int(e["end"]), "label": e["entity_group"],
                        "score": float(e["score"])})
        return out
