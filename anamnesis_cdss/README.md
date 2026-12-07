# Smart RME & CDSS Anamnesis (Kelompok 1)

Sistem pendukung anamnesis: Rekam suara -> Transkripsi Whisper (lokal) -> Highlight + NegEx ->
Normalisasi kamus awam -> istilah medis -> Prediksi Top-3 diagnosis banding + SHAP ->
Tatalaksana rule-based PPK FKTP -> Validasi dokter -> Simpan RME (SQLite).

Cara cepat (Windows): klik dua kali `run.bat`. Panduan lengkap ada di [README utama](../README.md).

| Bagian | File |
|---|---|
| Server web | `app.py` |
| Speech-to-text (faster-whisper) | `cdss/stt.py` |
| Ekstraksi keluhan, NegEx, slot | `cdss/nlp.py` (+ opsional `cdss/ner_indobert.py`) |
| Kamus gejala (bisa diedit) | `data/kamus_gejala.json` |
| Profil penyakit & tatalaksana PPK (draf, validasi dokter) | `data/penyakit_ppk.json` |
| Model ML + Shapley | `cdss/model.py`, `train_model.py` |
| Red flag, cek alergi, IMT | `cdss/clinical.py` |
| RME SQLite | `cdss/storage.py` -> `data/rme.sqlite3` |
| Anotasi & evaluasi (WER, NER P/R/F1, kappa) | `tools/` |
| UI | `templates/index.html`, `static/` |

Prototipe akademik, bukan perangkat medis. Keputusan akhir ada pada dokter.
