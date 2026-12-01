@echo off
rem build.bat - double-click to build HomeLibrary for Windows (runs build.ps1).
rem Arguments are passed through, e.g.:  build.bat -SkipTests
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
echo.
pause
