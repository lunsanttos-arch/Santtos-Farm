@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call "%~dp0INSTALAR.bat"
if not exist ".venv\Scripts\python.exe" exit /b 1
if not exist "data" mkdir "data"
echo Rodando cenarios simulados (sem WoW, sem teclado)...
echo.
".venv\Scripts\python.exe" -m prototype.sim_scenarios --json "data\simulacao.json" %*
echo.
echo Relatorio completo com todas as transicoes: data\simulacao.json
pause
