@echo off
cd /d "%~dp0"
echo Magenta RealTime 3 Base - see README.md for license and terms
echo Q   Q8 and lighter modes       3.59 GB
echo F   Higher precision F16       5.72 GB
echo O   Original precision FP32    9.47 GB plus shared 3.59 GB, 24 GB disk
echo     Requires 64-bit Python 3.10 or newer and a larger GPU.
choice /C QFOX /M "Choose a model or X to cancel"
if errorlevel 4 exit /b
if errorlevel 3 goto original
if errorlevel 2 (set "MODEL=f16") else (set "MODEL=q8")
start "" /wait "Magenta Live.exe" --get %MODEL%
goto result
:original
where py.exe >nul 2>&1
if errorlevel 1 goto python
py.exe -3 -I original.py
goto result
:python
python.exe -I original.py
:result
if errorlevel 1 (echo Import failed. See README.md.) else (echo Finished. Refresh devices in Magenta Live.)
pause
