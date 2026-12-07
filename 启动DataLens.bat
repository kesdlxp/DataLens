@echo off
rem DataLens one-click launcher. Keep this file ASCII-only to avoid code page issues.
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist "%~dp0launch.ps1" (
    echo [ERROR] launch.ps1 not found next to this .bat file.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch.ps1" %*
exit /b %ERRORLEVEL%

