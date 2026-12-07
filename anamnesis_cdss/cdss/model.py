"""Model prediksi diagnosis banding (Top-3) + penjelasan Shapley (SHAP).

Representasi fitur: satu kolom per gejala di kamus, nilai tri-state
   +1 = gejala ada (dikonfirmasi dokter), -1 = disangkal pasien, 0 = tidak diketahui.
Dengan begitu hasil NegEx ikut menjadi bukti (bukan sekadar dibuang).

Data latih: vignette sintetis yang dibangkitkan dari matriks gejala x penyakit
(data/penyakit_ppk.json). Vignette kasus nyata buatan/validasi dokter
(data/vignette_kasus.csv) dipakai sebagai uji eksternal.

Penjelasan: nilai Shapley EKSAK terhadap probabilitas kelas, dengan baseline
"pasien tanpa informasi gejala" (semua fitur 0). Karena gejala yang aktif per pasien
sedikit (umumnya < 12), seluruh 2^k koalisi dapat dievaluasi langsung; di atas itu
dipakai aproksimasi sampling permutasi. Sifat: jumlah kontribusi = P(x) - P(baseline).
"""
from __future__ import annotations

import csv
import math
import pickle
import time
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import CategoricalNB
from sklearn.pipeline import make_pipeline

from .knowledge import KnowledgeBase

MAX_EXACT_SHAPLEY = 12


# ----------------------------------------------------------------------------- estimator

class TriStateNB(BaseEstimator, ClassifierMixin):
    """Naive Bayes kategorikal untuk fitur {-1, 0, +1}."""

    def __init__(self, alpha: float = 1.0):
        self.alpha = alpha

    def fit(self, X, y):
        self.nb_ = CategoricalNB(alpha=self.alpha, min_categories=3)
        self.nb_.fit(np.asarray(X, dtype=int) + 1, y)
        self.classes_ = self.nb_.classes_
        return self

    def predict_proba(self, X):
        return self.nb_.predict_proba(np.asarray(X, dtype=int) + 1)

    def predict(self, X):
        return self.classes_[np.argmax(self.predict_proba(X), axis=1)]


class TriStateOneHot(BaseEstimator):
    """{-1,0,+1} -> dua kolom biner (ada, disangkal) agar model linear dapat memberi bobot
    berbeda untuk 'ada' dan 'disangkal' (tidak dipaksa simetris)."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X = np.asarray(X)
        return np.hstack([(X > 0).astype(np.float32), (X < 0).astype(np.float32)])


def _make_xgb():
    try:
        from xgboost import XGBClassifier
    except ImportError:
        return None
    return XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.1, subsample=0.9,
                         colsample_bytree=0.9, objective="multi:softprob", eval_metric="mlogloss",
                         tree_method="hist", random_state=42, n_jobs=-1)


def model_specs() -> dict:
    specs = {
        "naive_bayes": ("Naive_Bayes", lambda: TriStateNB(alpha=1.0)),
        "logistic_regression": ("Logistic_Regression",
                                lambda: make_pipeline(TriStateOneHot(), LogisticRegression(max_iter=3000, C=1.0))),
        "random_forest": ("Random_Forest",
                          lambda: RandomForestClassifier(n_estimators=150, min_samples_leaf=5,
                                                         random_state=42, n_jobs=-1)),
    }
    if _make_xgb() is not None:
        specs["xgboost"] = ("XGBoost", _make_xgb)
    else:
        specs["xgboost"] = ("GradientBoosting (pengganti XGBoost)",
                            lambda: HistGradientBoostingClassifier(max_iter=300, learning_rate=0.1,
                                                                   random_state=42))
    return specs


# ----------------------------------------------------------------------------- fitur

def encode(symptoms: dict, kb: KnowledgeBase) -> np.ndarray:
    """{gejala_id: +1/-1} -> vektor fitur (dengan implikasi gejala spesifik -> induk)."""
    implic = {k: v for k, v in kb.kamus.get("implikasi", {}).items() if not k.startswith("_")}
    vals = dict(symptoms)
    for child, parents in implic.items():
        if vals.get(child) == 1:
            for p in parents:
                vals[p] = 1
    x = np.zeros(len(kb.feature_ids), dtype=np.int8)
    for i, sid in enumerate(kb.feature_ids):
        v = vals.get(sid, 0)
        x[i] = 1 if v > 0 else (-1 if v < 0 else 0)
    return x


def generate_vignettes(kb: KnowledgeBase, n_per_class: int = 400, seed: int = 42,
                       p_deny: float = 0.15, noise: float = 0.02, p_report: float = 0.75):
    """Bangkitkan pasien sintetis dari profil P(gejala|penyakit).

    Realisme anamnesis: gejala yang benar-benar ada hanya TERUCAP dengan peluang p_report
    (sisanya bernilai 0 = tidak diketahui), dan gejala yang tidak ada kadang ditanyakan lalu
    disangkal (p_deny). Jadi nilai 0 berarti "tidak disebut", bukan "pasti tidak ada".
    """
    rng = np.random.default_rng(seed)
    feats = kb.feature_ids
    implic = {k: v for k, v in kb.kamus.get("implikasi", {}).items() if not k.startswith("_")}
    base_noise = {sid: noise for sid in feats}
    base_noise.update({"td_tinggi": 0.08, "demam": 0.05, "lemas": 0.06, "pusing": 0.05})
    X, y = [], []
    for ci, did in enumerate(kb.disease_ids):
        prof = kb.diseases[did]["profil"]
        p = np.array([prof.get(s, base_noise[s]) for s in feats])
        made = 0
        while made < n_per_class:
            present = rng.random(len(feats)) < p
            reported = present & (rng.random(len(feats)) < p_report)
            vals = {s: 1 for s, on in zip(feats, reported) if on}
            if vals.get("batuk_berdahak") and vals.get("batuk_kering"):
                vals.pop("batuk_kering" if rng.random() < 0.5 else "batuk_berdahak")
            for child, parents in implic.items():
                if vals.get(child) == 1:
                    for par in parents:
                        vals[par] = 1
            if sum(1 for v in vals.values() if v == 1) < 2:
                continue
            for s, on in zip(feats, present):  # gejala yang tidak ada kadang ditanyakan & disangkal
                if not on and s not in vals and rng.random() < p_deny:
                    vals[s] = -1
            X.append(encode(vals, kb))
            y.append(ci)
            made += 1
    return np.array(X, dtype=np.int8), np.array(y, dtype=int)


def load_case_vignettes(path: Path, kb: KnowledgeBase):
    """CSV: diagnosis;gejala_positif;gejala_negatif (id dipisah koma). Baris '#' diabaikan."""
    if not Path(path).exists():
        return None, None, []
    X, y, warn = [], [], []
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader((row for row in f if not row.lstrip().startswith("#")), delimiter=";")
        for n, row in enumerate(reader, start=2):
            did = (row.get("diagnosis") or "").strip()
            if did not in kb.diseases:
                warn.append(f"baris {n}: diagnosis '{did}' tidak dikenal")
                continue
            vals = {}
            for col, v in (("gejala_positif", 1), ("gejala_negatif", -1)):
                for sid in (row.get(col) or "").replace(" ", "").split(","):
                    if not sid:
                        continue
                    if sid not in kb.symptoms:
                        warn.append(f"baris {n}: gejala '{sid}' tidak dikenal")
                        continue
                    vals[sid] = v
            X.append(encode(vals, kb))
            y.append(kb.disease_ids.index(did))
    if not X:
        return None, None, warn
    return np.array(X, dtype=np.int8), np.array(y, dtype=int), warn


# ----------------------------------------------------------------------------- Shapley

def shapley_values(predict_proba, x: np.ndarray, class_idx: list[int], n_perm: int = 300, seed: int = 0):
    """Nilai Shapley untuk probabilitas tiap kelas di class_idx.

    Return: (active_idx, phi[len(class_idx), k], base[len(class_idx)])
    """
    active = np.flatnonzero(x)
    k = len(active)
    base_row = np.zeros((1, len(x)), dtype=x.dtype)
    base = predict_proba(base_row)[0, class_idx]
    if k == 0:
        return active, np.zeros((len(class_idx), 0)), base
    if k <= MAX_EXACT_SHAPLEY:
        masks = np.arange(2 ** k)
        bits = ((masks[:, None] >> np.arange(k)) & 1).astype(bool)          # [2^k, k]
        rows = np.zeros((len(masks), len(x)), dtype=x.dtype)
        rows[:, active] = np.where(bits, x[active], 0)
        P = predict_proba(rows)[:, class_idx]                                  # [2^k, C]
        sizes = bits.sum(1)
        fact = [math.factorial(i) for i in range(k + 1)]
        w = np.array([fact[s] * fact[k - s - 1] / fact[k] if s < k else 0.0 for s in sizes])
        phi = np.zeros((len(class_idx), k))
        for j in range(k):
            without = ~bits[:, j]
            m_without = masks[without]
            m_with = m_without | (1 << j)
            phi[:, j] = (w[without][:, None] * (P[m_with] - P[m_without])).sum(0)
        return active, phi, base
    # aproksimasi: sampling permutasi
    rng = np.random.default_rng(seed)
    phi = np.zeros((len(class_idx), k))
    for _ in range(n_perm):
        order = rng.permutation(k)
        rows = np.zeros((k + 1, len(x)), dtype=x.dtype)
        for step, j in enumerate(order, start=1):
            rows[step:, active[j]] = x[active[j]]
        P = predict_proba(rows)[:, class_idx]
        diffs = np.diff(P, axis=0)                                            # [k, C]
        phi[:, order] += diffs.T
    return active, phi / n_perm, base


# ----------------------------------------------------------------------------- bundel model

class CDSSModel:
    def __init__(self, bundle: dict, kb: KnowledgeBase):
        self.bundle = bundle
        self.kb = kb
        self.models = bundle["models"]
        self.version = bundle.get("version", "?")
        if list(bundle["features"]) != list(kb.feature_ids) or list(bundle["classes"]) != list(kb.disease_ids):
            raise RuntimeError("Kamus/penyakit berubah sejak model dilatih. Jalankan ulang: python train_model.py")

    @classmethod
    def load(cls, path: Path, kb: KnowledgeBase) -> "CDSSModel":
        with open(path, "rb") as f:
            return cls(pickle.load(f), kb)

    def available(self) -> list[dict]:
        rep = self.bundle.get("report", {}).get("models", {})
        return [{"key": k, "name": v["name"], "test_top1": rep.get(k, {}).get("test", {}).get("top1"),
                 "test_top3": rep.get(k, {}).get("test", {}).get("top3")}
                for k, v in self.models.items()]

    def prior_weights(self) -> np.ndarray:
        """Bobot koreksi prevalensi: model dilatih dengan kelas seimbang, padahal di FKTP
        penyakit tertentu (mis. ISPA) jauh lebih sering. p'(d|x) ~ p(d|x) * prevalensi(d)."""
        w = np.array([float(self.kb.diseases[d].get("prevalensi_relatif", 1.0)) for d in self.kb.disease_ids])
        return w / w.sum()

    def predict(self, symptoms: dict, model_key: str = "logistic_regression", top_k: int = 3,
                use_prior: bool = True) -> dict:
        if model_key not in self.models:
            model_key = next(iter(self.models))
        entry = self.models[model_key]
        est = entry["estimator"]
        x = encode(symptoms, self.kb)
        t0 = time.perf_counter()
        prior = self.prior_weights() if use_prior else None

        def proba_fn(X):
            P = est.predict_proba(X)
            if prior is None:
                return P
            P = P * prior[None, :]
            return P / P.sum(1, keepdims=True)

        proba = proba_fn(x[None, :])[0]
        order = np.argsort(-proba)[:top_k]
        active, phi, base = shapley_values(proba_fn, x, list(order))
        top = []
        for r, ci in enumerate(order):
            did = self.kb.disease_ids[ci]
            d = self.kb.diseases[did]
            contrib = []
            for j, fi in enumerate(active):
                sid = self.kb.feature_ids[fi]
                contrib.append({"id": sid, "label": self.kb.symptom_label(sid), "value": int(x[fi]),
                                "phi": round(float(phi[r, j]), 4)})
            contrib.sort(key=lambda c: -abs(c["phi"]))
            top.append({"id": did, "nama": d["nama"], "icd10": d["icd10"], "prob": round(float(proba[ci]), 4),
                        "base_prob": round(float(base[r]), 4), "shap": contrib,
                        "pemicu": [c["label"] for c in contrib if c["phi"] > 0.005 and c["value"] > 0][:4]})
        return {"model": model_key, "model_name": entry["name"], "version": self.version,
                "top": top, "prior": bool(use_prior), "n_active": int(len(active)),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                "explainer": "Shapley eksak" if len(active) <= MAX_EXACT_SHAPLEY else "Shapley (sampling)"}
