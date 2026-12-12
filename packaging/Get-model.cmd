@echo off
cd /d "%~dp0"
echo Magenta RealTime 3 Base - see README.md for license and terms
choice /C QFX /M "Q8 and lighter modes 3.59 GB (Q), higher-precision Base F16 5.72 GB (F) or cancel (X)"
if errorlevel 3 exit /b
if errorlevel 2 (set "MODEL=f16") else (set "MODEL=q8")
start "" /wait "Magenta Live.exe" --get %MODEL%
if errorlevel 1 (echo Download or verification failed. See README.md.) else (echo Model verified.)
pause
