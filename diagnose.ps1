# Diagnostico de carro-inventor-mcp. Corré:
#   powershell -ExecutionPolicy Bypass -File .\diagnose.ps1
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$v = "$env:LOCALAPPDATA\carro-inventor-mcp\.venv\Scripts\python.exe"
$s = Join-Path $root "src\server.py"

Write-Host "=== 1. version de mcp ===" -ForegroundColor Cyan
& $v -m pip show mcp 2>&1 | Select-String "^(Name|Version):"

Write-Host ""
Write-Host "=== 2. arranca el server? ===" -ForegroundColor Cyan
$err = "$env:TEMP\inv_err.txt"; $out = "$env:TEMP\inv_out.txt"
Remove-Item $err,$out -ErrorAction SilentlyContinue
$p = Start-Process $v -ArgumentList "`"$s`"" -PassThru -NoNewWindow `
     -RedirectStandardError $err -RedirectStandardOutput $out
Start-Sleep -Seconds 6
if ($p.HasExited) {
    Write-Host "CRASHEO (exit $($p.ExitCode))" -ForegroundColor Red
    Get-Content $err -ErrorAction SilentlyContinue | Select-Object -Last 20
} else {
    Write-Host "ARRANCA OK (sigue vivo esperando stdio)" -ForegroundColor Green
    $p.Kill()
}

Write-Host ""
Write-Host "=== 3. donde estan configurados los MCP ===" -ForegroundColor Cyan
$dc = "$env:APPDATA\Claude\claude_desktop_config.json"
Write-Host "-- claude_desktop_config.json --"
if (Test-Path $dc) { (Get-Content $dc -Raw) } else { "no existe" }

$cj = "$env:USERPROFILE\.claude.json"
Write-Host "-- ~/.claude.json (solo claves de nivel 1 + mcpServers) --"
if (Test-Path $cj) {
    try {
        $j = Get-Content $cj -Raw | ConvertFrom-Json
        "claves: " + ($j.PSObject.Properties.Name -join ", ")
        if ($j.PSObject.Properties.Name -contains "mcpServers") {
            "mcpServers: " + (($j.mcpServers.PSObject.Properties.Name) -join ", ")
        } else { "mcpServers: (no tiene)" }
    } catch { "no pude parsear: $_" }
} else { "no existe" }

Write-Host ""
Write-Host "=== 4. logs MCP ===" -ForegroundColor Cyan
$lg = "$env:APPDATA\Claude\logs"
if (Test-Path $lg) {
    Get-ChildItem $lg -Filter "*.log" | Sort-Object LastWriteTime -Descending |
        Select-Object -First 8 Name, Length, LastWriteTime | Format-Table -AutoSize
    $cl = Get-ChildItem $lg -Filter "*carro*" -ErrorAction SilentlyContinue |
          Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($cl) {
        Write-Host "-- ultimas 25 lineas de $($cl.Name) --"
        Get-Content $cl.FullName -Tail 25
    } else { Write-Host "(no hay log de carro-inventor: la app nunca intento arrancarlo)" -ForegroundColor Yellow }
} else { "no existe carpeta de logs" }

Write-Host ""
Read-Host "Enter para salir"
