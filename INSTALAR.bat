@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
echo SanTTos Farm 0.3.1 - instalacao automatica
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALAR.ps1"
set "SANTTOS_SETUP_CODE=%ERRORLEVEL%"
if not "%SANTTOS_SETUP_CODE%"=="0" echo Veja a mensagem acima e o arquivo instalacao.log.
pause
exit /b %SANTTOS_SETUP_CODE%
