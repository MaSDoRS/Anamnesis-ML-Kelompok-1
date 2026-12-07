@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Smart RME dan CDSS Anamnesis
cd /d "%~dp0"

rem ================== PENGATURAN (boleh diubah) ==================
rem Ukuran Whisper: tiny / base / small / medium / large-v3
rem   small  = seimbang (disarankan, unduh +-460 MB sekali)
rem   base   = lebih cepat di laptop lemah, akurasi lebih rendah
set "WHISPER_MODEL=small"
set "PORT=5000"
rem Model ML default: naive_bayes / logistic_regression / random_forest / xgboost
set "ML_MODEL=logistic_regression"
rem ===============================================================

set "HOST=127.0.0.1"
set "EXTRA="
set "SCHEME=http"
if /i "%~1"=="lan" (
  set "HOST=0.0.0.0"
  set "EXTRA=--https"
  set "SCHEME=https"
)

echo.
echo  ==========================================================
echo    Smart RME ^& CDSS Anamnesis  -  Kelompok 1
echo  ==========================================================
echo.

rem ---------- 1. Cari Python (disarankan 3.11 / 3.12) ----------
set "PY="
py -3.11 --version >nul 2>&1
if not errorlevel 1 ( set "PY=py -3.11" & goto havepy )
py -3.12 --version >nul 2>&1
if not errorlevel 1 ( set "PY=py -3.12" & goto havepy )
py -3.10 --version >nul 2>&1
if not errorlevel 1 ( set "PY=py -3.10" & goto havepy )
python --version >nul 2>&1
if not errorlevel 1 ( set "PY=python" & goto havepy )
echo [X] Python tidak ditemukan.
echo     Pasang Python 3.11 dari https://www.python.org/downloads/
echo     dan CENTANG "Add python.exe to PATH" saat instalasi.
pause
exit /b 1
:havepy
for /f "delims=" %%v in ('%PY% --version') do echo [i] Memakai %%v

rem ---------- 2. Virtual environment ----------
if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Membuat virtual environment .venv ...
  %PY% -m venv .venv
  if errorlevel 1 ( echo [X] Gagal membuat venv. & pause & exit /b 1 )
)
set "VPY=.venv\Scripts\python.exe"

rem ---------- 3. Pasang paket (hanya bila requirements berubah) ----------
fc /b requirements.txt ".venv\req.stamp" >nul 2>&1
if errorlevel 1 (
  echo [2/4] Memasang paket Python ^(pertama kali 3-10 menit, butuh internet^) ...
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [X] Instalasi paket gagal. Periksa koneksi internet lalu jalankan ulang run.bat
    pause
    exit /b 1
  )
  copy /y requirements.txt ".venv\req.stamp" >nul
) else (
  echo [2/4] Paket sudah terpasang.
)

rem ---------- 4. Latih model bila belum ada ----------
if not exist "models\cdss_models.pkl" (
  echo [3/4] Melatih 4 model ML ^(+-2-4 menit, sekali saja^) ...
  "%VPY%" train_model.py
  if errorlevel 1 ( echo [X] Pelatihan model gagal. & pause & exit /b 1 )
) else (
  echo [3/4] Model ML sudah ada ^(hapus models\cdss_models.pkl untuk melatih ulang^).
)

rem ---------- 5. Jalankan server + buka browser ----------
echo [4/4] Menjalankan server di %SCHEME%://localhost:%PORT%
echo       Jendela ini JANGAN ditutup selama aplikasi dipakai. Tekan Ctrl+C untuk berhenti.
start "" cmd /c "timeout /t 5 /nobreak >nul & start %SCHEME%://localhost:%PORT%"
"%VPY%" app.py --host %HOST% --port %PORT% --model %WHISPER_MODEL% --ml-model %ML_MODEL% %EXTRA%
echo.
echo Server berhenti.
pause
