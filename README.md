# Smart RME & CDSS Anamnesis — Kelompok 1

Aplikasi web pendukung **anamnesis** di FKTP (Puskesmas/klinik). Dokter cukup merekam percakapan dengan pasien, lalu sistem:

1. **Mentranskripsi suara** secara lokal (offline) dengan Whisper (`faster-whisper`).
2. **Mengekstrak keluhan** dari transkrip: highlight gejala, deteksi negasi (NegEx, mis. *"tidak batuk"*), lokasi, dan durasi.
3. **Menormalkan bahasa awam ke istilah medis** memakai kamus gejala (mis. *"meriang"* → demam).
4. **Memprediksi Top-3 diagnosis banding** dengan model Machine Learning, beserta penjelasan **SHAP** (gejala mana yang paling berpengaruh).
5. **Menyarankan tatalaksana** berbasis aturan PPK FKTP, termasuk *red flag*, cek alergi, dan IMT.
6. **Menyimpan rekam medis elektronik (RME)** ke SQLite setelah divalidasi dokter.

> ⚠️ **Prototipe akademik, bukan perangkat medis.** Keputusan akhir tetap ada pada dokter.

---

## Daftar Isi
- [Kebutuhan Sistem](#kebutuhan-sistem)
- [Cara Cepat (Windows)](#cara-cepat-windows)
- [Instalasi Manual (Windows/Linux/macOS)](#instalasi-manual-windowslinuxmacos)
- [Cara Pakai Aplikasi](#cara-pakai-aplikasi)
- [SIMRS Sederhana](#simrs-sederhana)
- [Akses dari HP (Wi-Fi yang sama)](#akses-dari-hp-wi-fi-yang-sama)
- [Opsi Menjalankan `app.py`](#opsi-menjalankan-apppy)
- [Melatih Ulang Model ML](#melatih-ulang-model-ml)
- [NER IndoBERT (Opsional)](#ner-indobert-opsional)
- [Evaluasi](#evaluasi)
- [Struktur Proyek](#struktur-proyek)
- [Penyakit yang Dicakup](#penyakit-yang-dicakup)
- [Pemecahan Masalah](#pemecahan-masalah)

---

## Kebutuhan Sistem

| Komponen | Keterangan |
|---|---|
| Python | **3.11** (disarankan) atau 3.10 / 3.12 |
| RAM | Minimal 4 GB (8 GB disarankan untuk Whisper `small`) |
| Penyimpanan | ±2 GB (paket Python + model Whisper ±460 MB) |
| Internet | Hanya saat instalasi pertama (unduh paket & model Whisper) |
| Browser | Chrome / Edge / Firefox terbaru (butuh izin mikrofon) |
| GPU | Opsional. NVIDIA + CUDA mempercepat transkripsi |

---

## Cara Cepat (Windows)

1. **Clone** repositori ini:
   ```bash
   git clone https://github.com/MaSDoRS/Anamnesis-ML-Kelompok-1.git
   cd Anamnesis-ML-Kelompok-1/anamnesis_cdss
   ```
   Atau unduh ZIP lewat tombol **Code → Download ZIP**, lalu ekstrak.
2. Pastikan **Python 3.11** terpasang dari <https://www.python.org/downloads/>. Saat instalasi, **centang "Add python.exe to PATH"**.
3. Masuk ke folder `anamnesis_cdss`, lalu **klik dua kali `run.bat`**.

Saat pertama kali dijalankan, `run.bat` otomatis:
- membuat virtual environment `.venv`,
- memasang semua paket dari `requirements.txt` (3–10 menit),
- melatih model ML bila `models/cdss_models.pkl` belum ada,
- menjalankan server dan membuka browser ke **http://localhost:5000**.

Model Whisper (±460 MB) diunduh otomatis saat aplikasi pertama kali memuat fitur transkripsi, lalu disimpan di `models/whisper/`. Proses berikutnya jauh lebih cepat.

> Jangan tutup jendela hitam (terminal) selama aplikasi dipakai. Tekan `Ctrl+C` untuk berhenti.

Pengaturan bisa diubah di bagian atas `run.bat`:
```bat
set "WHISPER_MODEL=small"            :: tiny / base / small / medium / large-v3
set "PORT=5000"
set "ML_MODEL=logistic_regression"   :: naive_bayes / logistic_regression / random_forest / xgboost
```
Laptop yang lambat bisa memakai `WHISPER_MODEL=base`. Lebih cepat, tetapi akurasinya lebih rendah.

---

## Instalasi Manual (Windows/Linux/macOS)

```bash
git clone https://github.com/MaSDoRS/Anamnesis-ML-Kelompok-1.git
cd Anamnesis-ML-Kelompok-1/anamnesis_cdss

# 1. Buat & aktifkan virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# 2. Pasang paket
pip install --upgrade pip
pip install -r requirements.txt

# 3. (Opsional) latih model ML; model siap pakai sudah tersedia di models/cdss_models.pkl
python train_model.py

# 4. Jalankan server
python app.py
```
Buka **http://localhost:5000** di browser.

---

## Cara Pakai Aplikasi

1. **Pilih dokter dan pasien** (atau tambahkan yang baru). Database berisi beberapa pasien & dokter **demo** saat pertama kali dibuat.
2. **Rekam anamnesis**: klik tombol rekam, izinkan akses mikrofon, lalu lakukan wawancara. Transkrip muncul secara bertahap.
   Alternatif: **unggah file audio** atau **ketik/tempel transkrip** secara manual.
3. **Periksa hasil ekstraksi**: gejala yang terdeteksi di-*highlight*, gejala yang disangkal ditandai negasi, dan istilah awam dinormalkan.
4. **Lihat prediksi**: Top-3 diagnosis banding beserta probabilitas dan grafik SHAP (kontribusi tiap gejala).
5. **Tinjau tatalaksana** yang disarankan (PPK FKTP), *red flag*, peringatan alergi, dan IMT.
6. **Validasi dan simpan**: dokter mengoreksi bila perlu, lalu menyimpan ke RME. Riwayat dapat dibuka kembali.

### Isi otomatis identitas & tanda vital
Di Langkah 2, kartu **Identitas Pasien** dan **Tanda Vital** terisi sendiri dari percakapan:

| Kolom | Contoh ucapan yang dikenali |
|---|---|
| Nama, jenis kelamin, umur | "Nama saya Budi Santoso", "saya laki-laki", "Umurnya berapa? 30 tahun" |
| Pekerjaan, alamat | "kerja sebagai petani", "Tinggal di mana? Di Kampung Baru RT 3" |
| TD, suhu, nadi | "tensi 120/80", "suhu 38 derajat", "nadi 88" |
| Laju napas, SpO2 | "napas 22 kali per menit", "saturasi 97 persen" |
| BB, TB | "berat badan 60 kilo", "Tingginya? 158" |

- Label **transkrip** berarti nilai diambil dari percakapan dan akan ikut berubah bila transkrip berubah. Label **RME** berarti nilai diambil dari data master pasien (dipakai bila tidak disebut di percakapan).
- Kolom yang diketik dokter (label **manual**) tidak akan ditimpa. Kosongkan kolom agar kembali mengikuti transkrip.
- Bila umur atau jenis kelamin di transkrip berbeda dengan data RME, muncul peringatan untuk memastikan pasiennya sudah benar.

### Pasien tujuan penyimpanan
Nama yang disebut di percakapan (atau diketik di kolom Nama) menentukan ke pasien mana rekam medis disimpan:

| Kondisi | Disimpan ke |
|---|---|
| Nama tidak disebut, atau sama dengan pasien di dropdown | Pasien yang dipilih di dropdown |
| Nama cocok dengan pasien terdaftar lain | Pasien terdaftar tersebut |
| Nama belum terdaftar | **Pasien baru** dengan No. RM baru, memakai identitas dari percakapan (jenis kelamin wajib diisi). Tanggal lahir diperkirakan dari umur dan ditandai "perkiraan" di SIMRS |

Tujuan penyimpanan selalu terlihat di samping tombol **Simpan ke Rekam Medis**. Setelah disimpan, pasien baru langsung terpilih di dropdown dan muncul di SIMRS.

---

## SIMRS Sederhana

Klik **Buka SIMRS** di halaman utama, atau buka **http://localhost:5000/simrs**. Isinya membaca database yang sama dengan halaman anamnesis.

| Menu | Isi |
|---|---|
| **Dashboard** | Jumlah pasien, total rekam medis, kunjungan hari ini, grafik kunjungan 7 hari, 5 diagnosis terbanyak, rekam medis terbaru |
| **Data Pasien** | Daftar & pencarian pasien, tambah/ubah data (alamat, pekerjaan, No. HP), riwayat kunjungan per pasien, tombol **Mulai anamnesis** untuk pasien tersebut |
| **Rekam Medis** | Daftar seluruh rekam medis dengan pencarian (nama, No. RM, diagnosis, ICD-10) dan filter tanggal. Detail ditampilkan dalam format **SOAP** (Subjektif, Objektif, Asesmen, Plan) lengkap dengan transkrip, dan bisa **dicetak / disimpan PDF** |
| **Dokter** | Daftar dan tambah dokter |

Saat rekam medis disimpan, alamat dan pekerjaan yang disebut di anamnesis otomatis melengkapi data master pasien bila sebelumnya kosong (data yang sudah ada tidak ditimpa).

---

## Akses dari HP (Wi-Fi yang sama)

Klik dua kali **`run_lan_hp.bat`**. Server berjalan di `0.0.0.0` dengan **HTTPS self-signed**, karena browser hanya mengizinkan mikrofon di HTTPS.

1. Cari IP laptop: jalankan `ipconfig` dan lihat **IPv4 Address**, mis. `192.168.1.10`.
2. Di HP, buka `https://192.168.1.10:5000`.
3. Peringatan sertifikat akan muncul. Pilih **Advanced → Proceed / Lanjutkan**.
4. Jika HP tidak bisa terhubung, izinkan Python di **Windows Firewall**.

---

## Opsi Menjalankan `app.py`

| Opsi | Default | Fungsi |
|---|---|---|
| `--host` | `127.0.0.1` | `0.0.0.0` agar bisa diakses perangkat lain di LAN |
| `--port` | `5000` | Port server |
| `--model` | `small` | Ukuran Whisper: `tiny` / `base` / `small` / `medium` / `large-v3` |
| `--device` | `auto` | `auto` / `cpu` / `cuda` |
| `--ml-model` | `logistic_regression` | `naive_bayes` / `logistic_regression` / `random_forest` / `xgboost` |
| `--https` | – | Sertifikat self-signed (untuk mikrofon dari HP) |
| `--no-stt` | – | Tanpa Whisper (input manual / transkripsi browser saja) |
| `--no-ner` | – | Abaikan model IndoBERT walaupun tersedia |

Contoh:
```bash
python app.py --model base --ml-model naive_bayes
python app.py --host 0.0.0.0 --https
```

---

## Melatih Ulang Model ML

Model dilatih dari **vignette sintetis** yang dibangkitkan dari matriks gejala × penyakit di `data/penyakit_ppk.json` dan `data/kamus_gejala.json`. Ada empat model: Naive Bayes, Logistic Regression, Random Forest, dan XGBoost (XGBoost otomatis diganti GradientBoosting jika tidak terpasang).

- **Windows:** klik dua kali `latih_ulang_model.bat`
- **Manual:** `python train_model.py`

| Opsi | Default | Fungsi |
|---|---|---|
| `--n-per-class` | `400` | Jumlah vignette sintetis per penyakit |
| `--seed` | `42` | Seed acak |
| `--p-deny` | `0.15` | Peluang gejala absen dicatat "disangkal" |
| `--p-report` | `0.75` | Peluang gejala yang ada ikut diucapkan pasien |
| `--folds` | `5` | Jumlah fold cross-validation |
| `--include-cases` | – | Ikut melatih dengan kasus dokter (`data/vignette_kasus.csv`) |

Hasil latih tersimpan di `models/`: `cdss_models.pkl`, `laporan_model.md`/`.json`, dan grafik confusion matrix.

**Menambahkan kasus dari dokter:** salin `data/vignette_kasus_TEMPLATE.csv` menjadi `data/vignette_kasus.csv`, lalu isi kasusnya (pemisah `;`). Secara default file ini dipakai sebagai **uji eksternal**. Tambahkan `--include-cases` agar ikut dipakai melatih.

**Hasil saat ini** (data sintetis, holdout 20%):

| Model | Test Top-1 | Test Top-3 | Macro-F1 |
|---|---|---|---|
| Naive Bayes | 0.814 | 0.953 | 0.813 |
| Logistic Regression | 0.793 | 0.948 | 0.793 |
| Random Forest | 0.772 | 0.939 | 0.771 |
| XGBoost | 0.792 | 0.941 | 0.793 |

> Akurasi pada data sintetis menunjukkan seberapa baik model mempelajari matriks gejala × penyakit, **bukan akurasi klinis**.

---

## NER IndoBERT (Opsional)

Secara default, ekstraksi keluhan memakai **kamus + NegEx**. Untuk NER berbasis IndoBERT (entitas GEJALA, LOKASI, DURASI, NEGASI, skema BIO):

```bash
pip install -r requirements-ner.txt        # ±2 GB; GPU NVIDIA disarankan

# 1. Pra-anotasi transkrip (.txt) ke format CoNLL, lalu koreksi manual
python tools/prelabel_bio.py data/transkrip/ data/anotasi/prelabel.conll

# 2. Fine-tune (bagi data per dokumen menjadi train/dev/test)
python tools/train_ner_indobert.py --train data/anotasi/train.conll --dev data/anotasi/dev.conll --test data/anotasi/test.conll
```
Model tersimpan di `models/indobert-ner/` dan **otomatis dipakai** oleh `app.py` saat dijalankan ulang.

---

## Evaluasi

```bash
# WER speech-to-text (folder berisi .txt dengan nama file sama)
python tools/evaluate.py wer --ref data/eval/ref --hyp data/eval/hyp

# WER langsung dari audio (Whisper lokal)
python tools/evaluate.py wer-audio --audio data/eval/audio --ref data/eval/ref --model small

# NER: precision / recall / F1 per entitas
python tools/evaluate.py ner --gold gold.conll --pred pred.conll

# Baseline kamus + NegEx terhadap gold standard
python tools/evaluate.py ner-baseline --gold gold.conll

# Kesepakatan antar-anotator (Cohen's kappa)
python tools/evaluate.py kappa --a anotator1.conll --b anotator2.conll
```

---

## Struktur Proyek

```
anamnesis_cdss/
├── app.py                     # Server web Flask + REST API
├── train_model.py             # Melatih 4 model ML + laporan
├── run.bat                    # Jalankan aplikasi (Windows, sekali klik)
├── run_lan_hp.bat             # Jalankan untuk akses dari HP (HTTPS)
├── latih_ulang_model.bat      # Latih ulang model ML
├── requirements.txt           # Paket inti
├── requirements-ner.txt       # Paket opsional IndoBERT
├── cdss/
│   ├── stt.py                 # Speech-to-text (faster-whisper)
│   ├── nlp.py                 # Ekstraksi keluhan, NegEx, slot lokasi/durasi
│   ├── ner_indobert.py        # NER IndoBERT (opsional)
│   ├── knowledge.py           # Pemuat basis pengetahuan (kamus & PPK)
│   ├── model.py               # Model ML + SHAP
│   ├── clinical.py            # Red flag, cek alergi, IMT
│   └── storage.py             # RME SQLite
├── data/
│   ├── kamus_gejala.json      # Kamus gejala awam → medis (bisa diedit)
│   ├── penyakit_ppk.json      # Profil penyakit & tatalaksana PPK FKTP
│   └── vignette_kasus_TEMPLATE.csv
├── models/
│   ├── cdss_models.pkl        # Model ML terlatih
│   ├── laporan_model.md/.json # Laporan evaluasi
│   └── confusion_*.png        # Confusion matrix tiap model
├── tools/                     # Anotasi, pelatihan NER, evaluasi
├── templates/
│   ├── index.html             # Antarmuka anamnesis & CDSS
│   └── simrs.html             # Halaman SIMRS sederhana
└── static/                    # JS & CSS (app.js, simrs.js, style.css, simrs.css), audio worklet
```

**Tidak disertakan di repo** (dibuat otomatis atau terlalu besar):
- `.venv/`: dibuat oleh `run.bat` / `python -m venv`
- `models/whisper/`: diunduh otomatis saat pertama jalan (±460 MB)
- `data/rme.sqlite3`: database RME, dibuat otomatis dengan data demo
- `models/indobert-ner/`: hasil fine-tune NER (opsional)

---

## Penyakit yang Dicakup

20 penyakit umum di FKTP:

| Penyakit | ICD-10 | Penyakit | ICD-10 |
|---|---|---|---|
| ISPA / Common cold | J06.9 | Gastritis / Dispepsia | K29.7 |
| Faringitis akut | J02.9 | GERD | K21.9 |
| Influenza | J11.1 | Diare akut / Gastroenteritis | A09 |
| Bronkitis akut | J20.9 | Hipertensi esensial | I10 |
| Pneumonia komunitas | J18.9 | Diabetes melitus tipe 2 (terduga) | E11.9 |
| Asma bronkial | J45.9 | Infeksi saluran kemih | N39.0 |
| Tuberkulosis paru (terduga) | A15.0 | Myalgia | M79.1 |
| Rinitis alergi | J30.4 | Tension-type headache | G44.2 |
| Demam tifoid | A01.0 | Migren | G43.9 |
| Demam dengue / DBD (terduga) | A90 | Vertigo (BPPV) | H81.1 |

Penyakit, gejala, dan tatalaksana dapat ditambah/diubah lewat `data/penyakit_ppk.json` dan `data/kamus_gejala.json`. Latih ulang model setelah mengubahnya.

---

## Pemecahan Masalah

| Masalah | Solusi |
|---|---|
| `Python tidak ditemukan` | Pasang Python 3.11 dan centang *Add python.exe to PATH* |
| Instalasi paket gagal | Periksa koneksi internet, lalu jalankan ulang `run.bat` |
| Transkripsi lama dimuat pertama kali | Normal: model Whisper sedang diunduh (±460 MB) |
| Transkripsi lambat | Gunakan `WHISPER_MODEL=base` atau `tiny` di `run.bat` |
| Mikrofon tidak bisa diakses dari HP | Gunakan `run_lan_hp.bat` (HTTPS) dan terima peringatan sertifikat |
| Port 5000 sudah dipakai | Ubah `PORT` di `run.bat` atau `python app.py --port 5001` |
| Ingin melatih ulang model | Hapus `models/cdss_models.pkl` lalu jalankan `run.bat`, atau pakai `latih_ulang_model.bat` |
| Ingin mengosongkan database | Hapus `data/rme.sqlite3`; akan dibuat ulang dengan data demo |

---

**Kelompok 1**: Proyek Machine Learning — Anamnesis CDSS
