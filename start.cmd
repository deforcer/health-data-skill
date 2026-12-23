@echo off
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
set "helper=%~dp0scripts\health.py"
if exist "%USERPROFILE%\health-tools\Scripts\python.exe" (
  "%USERPROFILE%\health-tools\Scripts\python.exe" -I "%helper%" wizard
  goto done
)
"%SystemRoot%\System32\where.exe" /q py.exe
if not errorlevel 1 (
  py.exe -3 -I "%helper%" wizard
  goto done
)
python.exe -I "%helper%" wizard
:done
if not errorlevel 1 exit /b 0
echo Check Python 3.11+ and references\setup.md.
pause
exit /b 2
