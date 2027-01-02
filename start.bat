@echo off
rem ===========================================================================
rem  start.bat - start FreeShape. LAUNCH ONLY; installing is separate.
rem
rem  Requires install.bat to have run first (a ready private environment in
rem  .venv). This does NOT create .venv or install anything; if FreeShape is
rem  not installed, it says so - run install.bat. 
rem
rem  Extra arguments are passed to FreeShape:   start.bat my_part.fshape
rem ===========================================================================
setlocal
cd /d "%~dp0"

set VPY=%~dp0.venv\Scripts\python.exe

rem --- FreeShape must already be installed (install.bat) --------------------
if not exist "%VPY%" (
  echo FreeShape is not installed yet. Run install.bat first, then start.bat.
  echo.
  pause
  endlocal
  exit /b 1
)

rem --- the .venv Python must be a supported 64-bit 3.10-3.14 ----------------
"%VPY%" -c "import sys,struct; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if errorlevel 1 (
  echo The .venv environment uses an unsupported Python. Run install.bat again
  echo it recreates .venv; or delete the .venv folder and run install.bat.
  echo.
  pause
  endlocal
  exit /b 1
)

rem --- launch only; never trigger installation from here --------------------
rem FREESHAPE_BOOTSTRAPPED=1 makes FreeShape NOT auto-install if something is
rem missing; it reports it instead (run install.bat to fix).
set FREESHAPE_BOOTSTRAPPED=1

"%VPY%" -m freeshape %*
if errorlevel 1 pause
endlocal
