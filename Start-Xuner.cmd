@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
"%PY%" -c "import PIL.ImageTk, serial, numpy, psutil, winsdk.windows.media.control, pyaudiowpatch, pycaw.pycaw, cryptography.hazmat.primitives.ciphers.aead" >nul 2>&1
if errorlevel 1 (
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
"%PY%" xuner.py %*
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Xuner could not start. See README.md for Python 3.11 x64 setup.
pause
popd
exit /b 1
