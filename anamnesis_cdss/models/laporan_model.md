# Laporan model CDSS (v1.0_20261130)

Data latih: vignette sintetis 400/penyakit dari matriks gejala x penyakit (seed 42). Uji: 20% holdout stratified + 5-fold CV pada data latih.

| Model | CV Top-1 | Test Top-1 | Test Top-3 | Test Macro-F1 | Kasus dokter Top-3 |
|---|---|---|---|---|---|
| Naive_Bayes | 0.804 ± 0.009 | 0.814 | 0.953 | 0.813 | - |
| Logistic_Regression | 0.790 ± 0.009 | 0.793 | 0.948 | 0.793 | - |
| Random_Forest | 0.771 ± 0.007 | 0.772 | 0.939 | 0.771 | - |
| XGBoost | 0.786 ± 0.009 | 0.792 | 0.941 | 0.793 | - |

> Catatan: akurasi pada data sintetis mengukur seberapa baik model mempelajari matriks gejala x penyakit, BUKAN akurasi klinis. Validasi klinis memerlukan vignette/kasus dari dokter.