@echo off
rem ===========================================================================
rem  install.bat - install FreeShape on Windows.
rem
rem  Creates a private Python environment in .venv (nothing is installed
rem  system-wide) and puts everything FreeShape needs into it. Downloads
rem  about 300 MB the first time; needs internet and a 64-bit Python.
rem
rem  Python version: needs 3.10-3.14; 3.12 or 3.13 recommended (3.14 works,
rem  but FreeShape is tested on 3.10-3.13). Python 3.15+ is NOT supported:
rem  the cadquery-ocp geometry package has no wheels for it. Get Python from
rem  https://www.python.org (tick "Add python.exe to PATH").
rem
rem  This is the INSTALL step. Run it once. Then launch separately with
rem  start.bat, which uses the .venv created here and does NOT install.
rem ===========================================================================
setlocal
cd /d "%~dp0"

rem --- find a supported Python 3 --------------------------------------------
rem Prefer a version FreeShape is tested on; then 3.14. Never pick 3.15+.
set PY=
where py >nul 2>nul && (
  for %%V in (3.13 3.12 3.11 3.10 3.14) do (
    if not defined PY py -%%V -c "import sys" >nul 2>nul && set PY=py -%%V
  )
)
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY goto :no_python

rem --- require 64-bit Python 3.10-3.14 --------------------------------------
%PY% -c "import sys,struct; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if errorlevel 1 goto :bad_python

rem --- private environment --------------------------------------------------
set VPY=%~dp0.venv\Scripts\python.exe

rem if an existing .venv uses an unsupported or broken Python, start it fresh
if exist "%VPY%" (
  "%VPY%" -c "import sys,struct; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) and struct.calcsize('P')==8 else 1)" >nul 2>nul
  if errorlevel 1 (
    echo [FreeShape] Existing .venv uses an unsupported Python - recreating it ...
    rmdir /s /q ".venv"
  )
)

if not exist "%VPY%" (
  echo [FreeShape] Creating a private Python environment in .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :venv_failed
)

rem --- install everything ---------------------------------------------------
echo [FreeShape] Installing requirements (OpenCascade, Qt, OpenGL, numpy, ...).
echo             This downloads about 300 MB and can take a few minutes ...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto :failed
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

rem --- verify the key pieces really import ----------------------------------
echo [FreeShape] Checking the installation ...
"%VPY%" -c "import OCP, PySide6, OpenGL, numpy, ezdxf"
if errorlevel 1 goto :failed

echo.
echo [FreeShape] Setup complete. Start FreeShape with start.bat
echo.
pause
endlocal
exit /b 0

:no_python
echo.
echo No supported Python was found. Install 64-bit Python 3.12 or 3.13 from
echo https://www.python.org (tick "Add python.exe to PATH"), then run this again.
echo.
pause
endlocal
exit /b 1

:bad_python
echo.
echo FreeShape needs 64-bit Python 3.10-3.14; 3.12 or 3.13 recommended.
echo This Python is too old, not 64-bit, or too new - Python 3.15+ is not
echo supported (cadquery-ocp has no wheels for it).
echo.
%PY% --version
echo.
echo Install Python 3.12 or 3.13 from https://www.python.org and run this again.
echo (If you just have 3.14, delete the .venv folder and run install.bat again.)
echo.
pause
endlocal
exit /b 1

:venv_failed
echo.
echo Could not create the private environment in .venv.
echo Close any FreeShape or Python windows, delete the .venv folder, and run this again.
echo If this folder is in OneDrive, try a plain folder such as C:\FreeShape instead.
echo.
pause
endlocal
exit /b 1

:failed
echo.
echo Installation failed - see the messages above. Check your internet connection.
echo FreeShape needs 64-bit Python 3.10-3.14 (3.12 or 3.13 recommended); a
echo Python 3.15+ environment has no cadquery-ocp wheels. Close any FreeShape
echo or Python windows, delete the .venv folder, and run install.bat again.
echo.
pause
endlocal
exit /b 1
