@echo off
rem MAD AI demo: double-click to start. Keep this window open while MAD AI is used.
rem First start: installs Python (only if missing), the packages and the Cloudflare link
rem program, then opens the browser with the QR code. Later starts take under a minute.
rem The real work is in scripts\start_demo.py; this file only makes sure Python exists.
chcp 65001 >nul
title MAD AI demo - keep this window open
cd /d "%~dp0"

rem Double-clicked inside the zip? Then the other files are missing: ask to extract first.
if not exist "scripts\start_demo.py" goto not_extracted

set "PYVER=3.12.10"
set "PYHOME=%LOCALAPPDATA%\Programs\Python\Python312"
set "PYEXE="
set "PYARGS="

rem 1. MAD AI's own Python folder, made on an earlier start. After MAD AI was copied to another
rem    computer it does not work any more: then it is made again.
if not exist ".venv\Scripts\python.exe" goto no_venv
".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
if errorlevel 1 goto old_venv
set "PYEXE=.venv\Scripts\python.exe"
goto run
:old_venv
rmdir /s /q ".venv"
:no_venv

rem 2. Python installed earlier by this file
if exist "%PYHOME%\python.exe" set "PYEXE=%PYHOME%\python.exe"
if defined PYEXE goto run

rem 3. Any other Python 3.11 or newer on this laptop (the Microsoft Store shortcut fails this test)
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 (set "PYEXE=py" & set "PYARGS=-3")
if defined PYEXE goto run
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE goto run

rem 4. No Python: download the official installer from python.org and install it for this
rem    Windows user only (no administrator rights needed). The download is checked to be
rem    signed by the Python Software Foundation before it runs.
echo.
echo Python is not installed. Installing Python %PYVER% - this takes 2 to 5 minutes.
echo Please keep the internet on. If Windows asks for permission, click Yes.
set "PYSETUP=%TEMP%\python-%PYVER%-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $ProgressPreference = 'SilentlyContinue'; try { Invoke-WebRequest -UseBasicParsing -Uri ('https://www.python.org/ftp/python/' + $env:PYVER + '/python-' + $env:PYVER + '-amd64.exe') -OutFile $env:PYSETUP } catch { exit 1 }; $s = Get-AuthenticodeSignature $env:PYSETUP; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike '*Python Software Foundation*') { Remove-Item $env:PYSETUP; exit 2 }"
if errorlevel 1 goto fail_download
"%PYSETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0
set "SETUPRESULT=%errorlevel%"
del "%PYSETUP%" >nul 2>nul
if not "%SETUPRESULT%"=="0" goto fail_install
if not exist "%PYHOME%\python.exe" goto fail_install
set "PYEXE=%PYHOME%\python.exe"
echo Python installed.

:run
"%PYEXE%" %PYARGS% scripts\start_demo.py
if errorlevel 1 goto failed
goto end

:not_extracted
echo.
echo Please unzip MAD AI first: right-click the zip file, choose "Extract All...", then
echo open the new folder and double-click START_DEMO there.
goto end

:fail_download
echo.
echo Could not download Python. Check the internet connection and start again.
goto failed

:fail_install
echo.
echo Python could not be installed automatically.
echo Install it by hand from https://www.python.org/downloads/ - tick "Add python.exe to PATH" -
echo then start this file again.
goto failed

:failed
echo.
echo Something went wrong. Take a photo of this window and send it to your MAD AI contact.

:end
echo.
pause
