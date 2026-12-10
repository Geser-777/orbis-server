# Orbis: запуск сервера и двух быстрых туннелей Cloudflare (trycloudflare) — каждый в своём свёрнутом окне,
# живут независимо от VS Code. Адреса туннелей при каждом запуске новые: скрипт сам пишет адрес WebSocket в
# data\.config.yaml, а OTA-адрес для стенда выводит и сохраняет в %LOCALAPPDATA%\orbis-server\logs\ota-url.txt.
# Постоянный адрес (свой домен) — потом, тогда этот скрипт не нужен.
$base = Join-Path $env:LOCALAPPDATA 'orbis-server'
$logs = Join-Path $base 'logs'
New-Item -ItemType Directory -Force $logs | Out-Null
$cf = Join-Path $base 'bin\cloudflared.exe'
$cfg = Join-Path $PSScriptRoot 'main\xiaozhi-server\data\.config.yaml'

# старые процессы сервера и туннелей — остановить
Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -eq 'cloudflared.exe') -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'app\.py')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

function Start-Tunnel($port, $name) {
    $log = Join-Path $logs "tunnel-$name.log"
    Remove-Item $log -ErrorAction SilentlyContinue
    Start-Process -FilePath $cf -ArgumentList @('tunnel', '--no-autoupdate', '--logfile', $log, '--url', "http://localhost:$port") -WindowStyle Minimized
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Path $log) {
            $m = Select-String -Path $log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1
            if ($m) { return $m.Matches[0].Value }
        }
    }
    throw "туннель $name не поднялся (лог: $log)"
}

$ota = Start-Tunnel 8003 'ota'
$ws = Start-Tunnel 8000 'ws'
$wss = $ws -replace '^https://', 'wss://'

# адрес WebSocket — в настройки сервера (строка «  websocket: …» в разделе server)
$text = [IO.File]::ReadAllText($cfg, [Text.Encoding]::UTF8)
$text = [regex]::Replace($text, '(?m)^  websocket: .*$', "  websocket: $wss/xiaozhi/v1/")
[IO.File]::WriteAllText($cfg, $text, (New-Object Text.UTF8Encoding $false))

$otaUrl = "$ota/xiaozhi/ota/"
Set-Content -Path (Join-Path $logs 'ota-url.txt') -Value $otaUrl -Encoding UTF8
Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'run-server.ps1')) -WindowStyle Minimized

Write-Output "WebSocket: $wss/xiaozhi/v1/"
Write-Output "OTA для стенда: $otaUrl"
