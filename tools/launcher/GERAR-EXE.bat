@echo off
rem Gera de novo o "SanTTos Farm.exe" (lancador com icone) usando o compilador do .NET Framework 4,
rem que ja vem no Windows. So e preciso se o arquivo SanTTosFarm.cs ou o icone mudarem.
setlocal
cd /d "%~dp0..\.."
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo Nao achei o csc.exe do .NET Framework 4.
    pause
    exit /b 1
)
"%CSC%" /nologo /target:winexe /optimize+ /win32icon:assets\santtos.ico /out:"SanTTos Farm.exe" tools\launcher\SanTTosFarm.cs
if errorlevel 1 (
    echo Falhou. Veja a mensagem acima.
    pause
    exit /b 1
)
echo Pronto: SanTTos Farm.exe
pause
