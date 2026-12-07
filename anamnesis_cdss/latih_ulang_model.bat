@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Jalankan run.bat sekali dulu. & pause & exit /b 1 )
echo Melatih ulang model dari data\penyakit_ppk.json dan data\kamus_gejala.json ...
".venv\Scripts\python.exe" train_model.py %*
echo.
echo Selesai. Laporan: models\laporan_model.md
pause
