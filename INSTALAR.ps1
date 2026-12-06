# Windows PowerShell 5.1+. All changes are scoped to the current user/project.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$ProjectRoot = $PSScriptRoot
$TranscriptStarted = $false
$OldAutomaticInstall = [Environment]::GetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL', 'Process')
$OldLauncherInstall = [Environment]::GetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL', 'Process')

function Test-Python {
    param([string]$Executable, [string[]]$Prefix = @())
    if ([string]::IsNullOrWhiteSpace($Executable)) { return $null }
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    if ($Executable -match '\\Microsoft\\WindowsApps\\') { return $null }
    $Probe = "import sys,struct,json,venv,ensurepip,tkinter as tk; assert (3,10)<=sys.version_info[:2]<(3,15); assert struct.calcsize('P')==8; r=tk.Tk(); r.withdraw(); r.update_idletasks(); r.destroy(); print('__SANTTOS_PY__'+json.dumps({'exe':sys.executable,'version':sys.version.split()[0]}))"
    try {
        $Response = @(& $Executable @Prefix '-c' $Probe 2>$null)
        if ($LASTEXITCODE -ne 0) { return $null }
        $Line = $Response | Where-Object { $_ -is [string] -and $_.StartsWith('__SANTTOS_PY__') } | Select-Object -Last 1
        if (-not $Line) { return $null }
        $Info = $Line.Substring('__SANTTOS_PY__'.Length) | ConvertFrom-Json
        if (-not (Test-Path -LiteralPath $Info.exe -PathType Leaf)) { return $null }
        return [string]$Info.exe
    } catch { return $null }
}

function Find-Python {
    param([string]$ManagedDirectory)
    $Candidates = New-Object 'System.Collections.Generic.List[string]'
    $Candidates.Add((Join-Path $ManagedDirectory 'python.exe'))
    $PythonRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python'
    foreach ($Directory in @(Get-ChildItem -LiteralPath $PythonRoot -Directory -ErrorAction SilentlyContinue)) {
        $Candidates.Add((Join-Path $Directory.FullName 'python.exe'))
    }
    foreach ($RegistryRoot in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore', 'HKLM:\Software\WOW6432Node\Python\PythonCore')) {
        foreach ($Key in @(Get-ChildItem -LiteralPath $RegistryRoot -ErrorAction SilentlyContinue)) {
            try {
                $InstallKey = Get-Item -LiteralPath (Join-Path $Key.PSPath 'InstallPath') -ErrorAction Stop
                $Location = [string]$InstallKey.GetValue('')
                if ($Location) { $Candidates.Add((Join-Path $Location 'python.exe')) }
            } catch { }
        }
    }
    foreach ($Folder in @($env:ProgramFiles, [Environment]::GetEnvironmentVariable('ProgramFiles(x86)'))) {
        if ($Folder) {
            foreach ($Directory in @(Get-ChildItem -LiteralPath $Folder -Directory -Filter 'Python*' -ErrorAction SilentlyContinue)) {
                $Candidates.Add((Join-Path $Directory.FullName 'python.exe'))
            }
        }
    }
    foreach ($CommandName in @('python.exe', 'python3.exe')) {
        foreach ($Command in @(Get-Command $CommandName -CommandType Application -All -ErrorAction SilentlyContinue)) {
            $Candidates.Add($Command.Source)
        }
    }
    $Seen = @{}
    foreach ($Candidate in $Candidates) {
        if ($Seen.ContainsKey($Candidate)) { continue }
        $Seen[$Candidate] = $true
        $Found = Test-Python -Executable $Candidate
        if ($Found) { return $Found }
    }
    # The launcher is a fallback; automatic runtime downloads are disabled above.
    foreach ($Launcher in @(Get-Command 'py.exe' -CommandType Application -All -ErrorAction SilentlyContinue)) {
        foreach ($Selector in @('-3.14', '-3.13', '-3.12', '-3.11', '-3.10', '-3')) {
            $Found = Test-Python -Executable $Launcher.Source -Prefix @($Selector)
            if ($Found) { return $Found }
        }
    }
    return $null
}

function Install-OfficialPython {
    param([string]$RuntimeDirectory, [string]$CacheDirectory)
    $Manifest = Get-Content -LiteralPath (Join-Path $ProjectRoot 'python-runtime.json') -Raw | ConvertFrom-Json
    $Uri = [Uri]$Manifest.url
    if ($Uri.Scheme -ne 'https' -or $Uri.Host -ne 'www.python.org' -or $Uri.AbsolutePath -notmatch '^/ftp/python/[0-9.]+/python-[0-9.]+-amd64\.exe$') {
        throw 'A origem do instalador Python nao e valida.'
    }
    if ($Manifest.sha256 -notmatch '^[a-fA-F0-9]{64}$') { throw 'Checksum Python invalido.' }
    New-Item -ItemType Directory -Path $CacheDirectory -Force | Out-Null
    $Installer = Join-Path $CacheDirectory ('python-' + $Manifest.version + '-amd64.exe')
    $Expected = [string]$Manifest.sha256
    $Verified = $false
    if (Test-Path -LiteralPath $Installer) {
        $Verified = (Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash -eq $Expected
    }
    if (-not $Verified) {
        Write-Host ('Baixando Python oficial ' + $Manifest.version + ' com Tkinter...') -ForegroundColor Cyan
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $Partial = $Installer + '.download'
        Invoke-WebRequest -Uri $Manifest.url -OutFile $Partial -UseBasicParsing -TimeoutSec 300
        if ((Get-FileHash -LiteralPath $Partial -Algorithm SHA256).Hash -ne $Expected) {
            Remove-Item -LiteralPath $Partial -Force
            throw 'O download nao corresponde ao checksum oficial. A instalacao foi interrompida.'
        }
        Move-Item -LiteralPath $Partial -Destination $Installer -Force
    }
    Write-Host 'Instalando Python para este usuario. Aguarde a janela de progresso...' -ForegroundColor Cyan
    $RuntimeLog = Join-Path $CacheDirectory 'python-install.log'
    $InstallerArguments = @('/passive', '/norestart', 'InstallAllUsers=0', 'Include_launcher=0',
        'InstallLauncherAllUsers=0', 'AssociateFiles=0', 'PrependPath=0', 'AppendPath=0',
        'Include_tcltk=1', 'Include_pip=1', 'Include_test=0', 'Include_doc=0', 'Shortcuts=0',
        ('TargetDir="' + $RuntimeDirectory + '"'), '/log', ('"' + $RuntimeLog + '"'))
    $Process = Start-Process -FilePath $Installer -ArgumentList $InstallerArguments -Wait -PassThru
    if ($Process.ExitCode -notin @(0, 3010)) {
        throw ('O instalador Python terminou com codigo ' + $Process.ExitCode + '. Log: ' + $RuntimeLog)
    }
}

try {
    Set-Location -LiteralPath $ProjectRoot
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {
        throw 'Este pacote e para Windows 10/11 em processador Intel/AMD de 64 bits.'
    }
    try {
        Start-Transcript -LiteralPath (Join-Path $ProjectRoot 'instalacao.log') -Force | Out-Null
        $TranscriptStarted = $true
    } catch { }
    # These settings affect this process only, not the account or the machine.
    $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'
    $env:PYLAUNCHER_ALLOW_INSTALL = $null
    $UserRuntimeRoot = Join-Path $env:LOCALAPPDATA 'SanTTosFarm'
    $ManagedPython = Join-Path $UserRuntimeRoot 'Python314'
    $VenvDirectory = Join-Path $ProjectRoot '.venv'
    $VenvPython = Join-Path $VenvDirectory 'Scripts\python.exe'
    Write-Host 'SanTTos Farm 0.6.8 - instalar ou corrigir dependencias' -ForegroundColor Cyan
    Write-Host 'Procurando Python completo com Tkinter, inclusive fora do PATH...'
    $EnvironmentPython = Test-Python -Executable $VenvPython
    if (-not $EnvironmentPython) {
        if (Test-Path -LiteralPath $VenvDirectory) {
            $Backup = '.venv-anterior-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
            Rename-Item -LiteralPath $VenvDirectory -NewName $Backup
            Write-Host ('Ambiente anterior preservado em ' + $Backup)
        }
        $BasePython = Find-Python -ManagedDirectory $ManagedPython
        if (-not $BasePython) {
            Install-OfficialPython -RuntimeDirectory $ManagedPython -CacheDirectory (Join-Path $UserRuntimeRoot 'instaladores')
            $BasePython = Find-Python -ManagedDirectory $ManagedPython
        }
        if (-not $BasePython) { throw 'Python com Tkinter ainda nao ficou disponivel. Envie o arquivo instalacao.log.' }
        Write-Host ('Python encontrado: ' + $BasePython)
        & $BasePython '-m' 'venv' $VenvDirectory
        if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel criar o ambiente local do aplicativo.' }
        $EnvironmentPython = Test-Python -Executable $VenvPython
        if (-not $EnvironmentPython) { throw 'O ambiente local nao passou no teste de Python/Tkinter.' }
    }
    Write-Host 'Instalando dependencias do aplicativo...' -ForegroundColor Cyan
    & $EnvironmentPython '-m' 'pip' '--isolated' '--disable-pip-version-check' 'install' '--no-input' '--index-url' 'https://pypi.org/simple' '-r' (Join-Path $ProjectRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependencias. Confira a conexao e o arquivo instalacao.log.' }
    & $EnvironmentPython '-c' "import tkinter; from PIL import Image, ImageTk; import mss; from prototype.core import WarlockPolicy; print('Dependencias verificadas.')"
    if ($LASTEXITCODE -ne 0) { throw 'O teste final de dependencias falhou. Envie instalacao.log.' }
    Write-Host ''
    Write-Host 'Instalacao concluida. Abra INICIAR.bat.' -ForegroundColor Green
} catch {
    Write-Host ''
    Write-Host ('FALHA: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'Se precisar de ajuda, envie instalacao.log e a mensagem acima.'
    exit 1
} finally {
    [Environment]::SetEnvironmentVariable('PYTHON_MANAGER_AUTOMATIC_INSTALL', $OldAutomaticInstall, 'Process')
    [Environment]::SetEnvironmentVariable('PYLAUNCHER_ALLOW_INSTALL', $OldLauncherInstall, 'Process')
    if ($TranscriptStarted) { Stop-Transcript | Out-Null }
}
