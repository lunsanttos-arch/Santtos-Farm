@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto instalar
".venv\Scripts\python.exe" -c "import tkinter; from PIL import Image, ImageTk; import mss" >nul 2>&1
if errorlevel 1 goto instalar
goto abrir
:instalar
call "%~dp0INSTALAR.bat"
if errorlevel 1 exit /b 1
:abrir
".venv\Scripts\python.exe" -m prototype.app --demo
if errorlevel 1 (
    echo.
    echo Houve um erro. Copie a mensagem acima para diagnostico.
    pause
    exit /b 1
)
