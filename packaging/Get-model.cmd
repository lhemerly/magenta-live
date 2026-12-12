@echo off
cd /d "%~dp0"
echo Magenta RealTime 3 Base - see README.md for license and terms
choice /C QFX /M "Download Q8 for Q8 and lighter modes (Q), full F16 (F) or cancel (X)"
if errorlevel 3 exit /b
if errorlevel 2 (set "MODEL=f16") else (set "MODEL=q8")
start "" /wait "Magenta Live.exe" --get %MODEL%
if errorlevel 1 (echo Download or verification failed. See README.md.) else (echo Model verified.)
pause
