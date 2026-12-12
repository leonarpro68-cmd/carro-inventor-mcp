# =====================================================================
#  carro-inventor-mcp  ·  instalador  (v2)
#  Uso:  powershell -ExecutionPolicy Bypass -File .\install.ps1
# =====================================================================
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "==> carpeta del servidor: $root" -ForegroundColor Cyan

# ---------------------------------------------------------------------
# 1. Buscar un Python 3.10+ real
# ---------------------------------------------------------------------
function Resolve-Python {
    param([string]$Exe, [string[]]$Pre = @())
    try {
        if (-not (Get-Command $Exe -ErrorAction SilentlyContinue) -and -not (Test-Path $Exe)) {
            return $null
        }
        $ver = (& $Exe @Pre --version 2>&1 | Out-String).Trim()
    } catch { return $null }
    if ($ver -notmatch "Python 3\.(\d+)") { return $null }
    if ([int]$Matches[1] -lt 10) { return $null }
    try {
        $real = (& $Exe @Pre -c "import sys; print(sys.executable)" 2>&1 | Out-String).Trim()
    } catch { return $null }
    if ($real -and (Test-Path $real) -and $real -notmatch "WindowsApps") {
        return [pscustomobject]@{ Path = $real; Version = $ver }
    }
    return $null
}

function Find-Python {
    $cands = @(
        @{ Exe = "py";      Pre = @("-3.13") },
        @{ Exe = "py";      Pre = @("-3.12") },
        @{ Exe = "py";      Pre = @("-3.11") },
        @{ Exe = "py";      Pre = @("-3.10") },
        @{ Exe = "py";      Pre = @("-3")    },
        @{ Exe = "python";  Pre = @()        },
        @{ Exe = "python3"; Pre = @()        }
    )
    foreach ($c in $cands) {
        $r = Resolve-Python -Exe $c.Exe -Pre $c.Pre
        if ($r) { return $r }
    }
    # instalaciones que no estan en PATH
    $globs = @(
        "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe",
        "$env:ProgramFiles\Python3*\python.exe",
        "${env:ProgramFiles(x86)}\Python3*\python.exe",
        "C:\Python3*\python.exe"
    )
    foreach ($g in $globs) {
        $hits = Get-ChildItem $g -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending
        foreach ($h in $hits) {
            $r = Resolve-Python -Exe $h.FullName
            if ($r) { return $r }
        }
    }
    return $null
}

Write-Host "==> buscando Python 3.10+ ..." -ForegroundColor Cyan
$py = Find-Python

if (-not $py) {
    Write-Host "No encontre Python 3.10+ en este equipo." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $r = Read-Host "Lo instalo ahora con winget (Python 3.12, solo para tu usuario)? [s/N]"
        if ($r -match "^[sSyY]") {
            winget install -e --id Python.Python.3.12 --scope user `
                --accept-source-agreements --accept-package-agreements
            Write-Host "==> re-buscando Python ..." -ForegroundColor Cyan
            Start-Sleep -Seconds 3
            $py = Find-Python
        }
    } else {
        Write-Host "winget tampoco esta disponible." -ForegroundColor Yellow
    }
}

if (-not $py) {
    Write-Host ""
    Write-Host "Instala Python 3.12 a mano desde https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "IMPORTANTE: marca 'Add python.exe to PATH' en la primera pantalla." -ForegroundColor Red
    Write-Host "Despues volve a correr este script."
    Read-Host "Enter para salir"; exit 1
}
Write-Host "==> python: $($py.Version)  ->  $($py.Path)" -ForegroundColor Green

# ---------------------------------------------------------------------
# 2. venv (fuera de OneDrive para no sincronizar miles de archivos)
# ---------------------------------------------------------------------
$venvRoot = Join-Path $env:LOCALAPPDATA "carro-inventor-mcp"
$venv     = Join-Path $venvRoot ".venv"
$vpy      = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $vpy)) {
    New-Item -ItemType Directory -Force -Path $venvRoot | Out-Null
    Write-Host "==> creando venv en $venv" -ForegroundColor Cyan
    & $py.Path -m venv $venv
}
if (-not (Test-Path $vpy)) {
    Write-Host "Fallo la creacion del venv." -ForegroundColor Red
    Read-Host "Enter para salir"; exit 1
}

Write-Host "==> instalando dependencias..." -ForegroundColor Cyan
& $vpy -m pip install --upgrade pip --quiet --disable-pip-version-check
& $vpy -m pip install --quiet --disable-pip-version-check "mcp[cli]>=1.2,<2" pywin32
$post = Join-Path $venv "Scripts\pywin32_postinstall.py"
if (Test-Path $post) { & $vpy $post -install -silent | Out-Null }

Write-Host "==> prueba de humo..." -ForegroundColor Cyan
& $vpy -c "import win32com.client, mcp; print('deps OK')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Las dependencias no importan bien." -ForegroundColor Red
    Read-Host "Enter para salir"; exit 1
}

# ---------------------------------------------------------------------
# 3. Registro en Claude Desktop
# ---------------------------------------------------------------------
$cfgDir  = Join-Path $env:APPDATA "Claude"
$cfgPath = Join-Path $cfgDir "claude_desktop_config.json"
New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null

if (Test-Path $cfgPath) {
    Copy-Item $cfgPath "$cfgPath.bak" -Force
    $raw = Get-Content $cfgPath -Raw
    if ([string]::IsNullOrWhiteSpace($raw)) { $cfg = [pscustomobject]@{} }
    else { $cfg = $raw | ConvertFrom-Json }
} else {
    $cfg = [pscustomobject]@{}
}
if (-not ($cfg.PSObject.Properties.Name -contains "mcpServers")) {
    $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{})
}

$entry = [pscustomobject]@{
    command = $vpy
    args    = @((Join-Path $root "src\server.py"))
    cwd     = (Join-Path $root "src")
}
if ($cfg.mcpServers.PSObject.Properties.Name -contains "carro-inventor") {
    $cfg.mcpServers."carro-inventor" = $entry
} else {
    $cfg.mcpServers | Add-Member -NotePropertyName "carro-inventor" -NotePropertyValue $entry
}
$cfg | ConvertTo-Json -Depth 12 | Set-Content $cfgPath -Encoding UTF8

Write-Host ""
Write-Host "LISTO." -ForegroundColor Green
Write-Host "  interprete : $vpy"
Write-Host "  config     : $cfgPath   (backup: $cfgPath.bak)"
Write-Host ""
Write-Host "Ahora:" -ForegroundColor Yellow
Write-Host "  1. Cerra Claude Desktop DEL TODO (icono de la bandeja > Quit)."
Write-Host "  2. Abri Autodesk Inventor 2027."
Write-Host "  3. Abri Claude Desktop y pedime: 'corre inv_status'."
Write-Host ""
Read-Host "Enter para salir"
