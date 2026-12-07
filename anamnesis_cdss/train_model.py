"""Latih & evaluasi 4 model prediksi diagnosis (Naive Bayes, Logistic Regression,
Random Forest, XGBoost) sesuai proposal, lalu simpan bundel untuk aplikasi.

Pemakaian:
    python train_model.py                     # default 400 vignette/penyakit
    python train_model.py --n-per-class 800 --seed 7
    python train_model.py --include-cases     # vignette dokter ikut dilatih (bukan hanya diuji)

Keluaran:
    models/cdss_models.pkl        bundel model untuk app.py
    models/laporan_model.json     metrik lengkap
    models/laporan_model.md       ringkasan tabel (siap tempel ke laporan)
    models/confusion_<model>.png  confusion matrix (jika matplotlib terpasang)
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from sklearn.metrics import classification_report, confusion_matrix, f1_score, top_k_accuracy_score
from sklearn.model_selection import StratifiedKFold, train_test_split

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from cdss.knowledge import load_kb  # noqa: E402
from cdss.model import generate_vignettes, load_case_vignettes, model_specs  # noqa: E402

MODEL_DIR = BASE / "models"


def metrics(est, X, y, n_classes):
    proba = est.predict_proba(X)
    labels = np.arange(n_classes)
    pred = labels[np.argmax(proba, axis=1)]
    return {
        "top1": round(float(top_k_accuracy_score(y, proba, k=1, labels=labels)), 4),
        "top3": round(float(top_k_accuracy_score(y, proba, k=3, labels=labels)), 4),
        "macro_f1": round(float(f1_score(y, pred, average="macro", labels=labels, zero_division=0)), 4),
        "n": int(len(y)),
    }, pred


def plot_confusion(cm, names, title, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, ax = plt.subplots(figsize=(11, 9))
    norm = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    im = ax.imshow(norm, cmap="Greens", vmin=0, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(len(names)), names, fontsize=8)
    ax.set_xlabel("Prediksi")
    ax.set_ylabel("Diagnosis sebenarnya")
    ax.set_title(title)
    for i in range(len(names)):
        for j in range(len(names)):
            if cm[i, j]:
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=6,
                        color="white" if norm[i, j] > 0.5 else "black")
    fig.colorbar(im, ax=ax, fraction=0.03)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-per-class", type=int, default=400)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--p-deny", type=float, default=0.15, help="peluang gejala absen tercatat 'disangkal'")
    ap.add_argument("--p-report", type=float, default=0.75, help="peluang gejala yang ada ikut diucapkan pasien")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--include-cases", action="store_true",
                    help="ikutkan data/vignette_kasus.csv ke data latih (default: hanya uji eksternal)")
    args = ap.parse_args()

    kb = load_kb()
    K = len(kb.disease_ids)
    print(f"[i] {len(kb.feature_ids)} fitur gejala, {K} penyakit")
    X, y = generate_vignettes(kb, args.n_per_class, args.seed, args.p_deny, p_report=args.p_report)
    Xc, yc, warn = load_case_vignettes(BASE / "data" / "vignette_kasus.csv", kb)
    for w in warn:
        print("[!] vignette_kasus.csv", w)
    if Xc is not None:
        print(f"[i] vignette kasus dokter: {len(yc)} baris "
              f"({'dilatih' if args.include_cases else 'uji eksternal'})")
    print(f"[i] vignette sintetis: {len(y)} baris")

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=args.seed)
    if Xc is not None and args.include_cases:
        X_tr = np.vstack([X_tr, np.repeat(Xc, 5, axis=0)])
        y_tr = np.concatenate([y_tr, np.repeat(yc, 5)])

    names_short = [kb.diseases[d]["id"] for d in kb.disease_ids]
    specs = model_specs()
    report = {"trained_at": datetime.now().isoformat(timespec="seconds"),
              "data": {"synthetic_per_class": args.n_per_class, "seed": args.seed, "p_deny": args.p_deny, "p_report": args.p_report,
                       "n_train": int(len(y_tr)), "n_test": int(len(y_te)),
                       "n_case_vignettes": int(len(yc)) if yc is not None else 0,
                       "features": kb.feature_ids, "classes": kb.disease_ids},
              "models": {}}
    bundle_models = {}
    skf = StratifiedKFold(n_splits=args.folds, shuffle=True, random_state=args.seed)

    for key, (name, factory) in specs.items():
        t0 = time.time()
        cv = {"top1": [], "top3": [], "macro_f1": []}
        for tr_i, va_i in skf.split(X_tr, y_tr):
            m = factory().fit(X_tr[tr_i], y_tr[tr_i])
            r, _ = metrics(m, X_tr[va_i], y_tr[va_i], K)
            for kk in cv:
                cv[kk].append(r[kk])
        est = factory().fit(X_tr, y_tr)
        test, pred = metrics(est, X_te, y_te, K)
        entry = {"name": name,
                 "cv": {kk: {"mean": round(float(np.mean(v)), 4), "std": round(float(np.std(v)), 4)}
                        for kk, v in cv.items()},
                 "test": test,
                 "per_class": classification_report(y_te, pred, labels=list(range(K)), target_names=names_short,
                                                    output_dict=True, zero_division=0)}
        if Xc is not None and not args.include_cases:
            entry["external_cases"], _ = metrics(est, Xc, yc, K)
        cm = confusion_matrix(y_te, pred, labels=list(range(K)))
        entry["confusion_matrix"] = cm.tolist()
        if plot_confusion(cm, names_short, f"Confusion matrix - {name} (uji sintetis)",
                          MODEL_DIR / f"confusion_{key}.png"):
            entry["confusion_png"] = f"confusion_{key}.png"
        # model final dilatih pada seluruh data
        final = factory().fit(np.vstack([X_tr, X_te]), np.concatenate([y_tr, y_te]))
        bundle_models[key] = {"name": name, "estimator": final}
        entry["train_seconds"] = round(time.time() - t0, 1)
        report["models"][key] = entry
        ext = entry.get("external_cases")
        print(f"  {name:38s} CV top1 {entry['cv']['top1']['mean']:.3f}±{entry['cv']['top1']['std']:.3f} | "
              f"test top1 {test['top1']:.3f} top3 {test['top3']:.3f} macroF1 {test['macro_f1']:.3f}"
              + (f" | kasus dokter top3 {ext['top3']:.3f}" if ext else ""))

    MODEL_DIR.mkdir(exist_ok=True)
    version = "v1.0_" + datetime.now().strftime("%Y%m%d")
    bundle = {"version": version, "features": kb.feature_ids, "classes": kb.disease_ids,
              "models": bundle_models, "report": report}
    with open(MODEL_DIR / "cdss_models.pkl", "wb") as f:
        pickle.dump(bundle, f)
    with open(MODEL_DIR / "laporan_model.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    lines = [f"# Laporan model CDSS ({version})", "",
             f"Data latih: vignette sintetis {args.n_per_class}/penyakit dari matriks gejala x penyakit "
             f"(seed {args.seed}). Uji: 20% holdout stratified + {args.folds}-fold CV pada data latih.", "",
             "| Model | CV Top-1 | Test Top-1 | Test Top-3 | Test Macro-F1 | Kasus dokter Top-3 |",
             "|---|---|---|---|---|---|"]
    for key, e in report["models"].items():
        ext = e.get("external_cases")
        lines.append(f"| {e['name']} | {e['cv']['top1']['mean']:.3f} ± {e['cv']['top1']['std']:.3f} | "
                     f"{e['test']['top1']:.3f} | {e['test']['top3']:.3f} | {e['test']['macro_f1']:.3f} | "
                     f"{ext['top3']:.3f} (n={ext['n']})" if ext else
                     f"| {e['name']} | {e['cv']['top1']['mean']:.3f} ± {e['cv']['top1']['std']:.3f} | "
                     f"{e['test']['top1']:.3f} | {e['test']['top3']:.3f} | {e['test']['macro_f1']:.3f} | - |")
    lines += ["", "> Catatan: akurasi pada data sintetis mengukur seberapa baik model mempelajari matriks "
              "gejala x penyakit, BUKAN akurasi klinis. Validasi klinis memerlukan vignette/kasus dari dokter."]
    (MODEL_DIR / "laporan_model.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] tersimpan: models/cdss_models.pkl ({version}), laporan_model.json/.md")


if __name__ == "__main__":
    main()
