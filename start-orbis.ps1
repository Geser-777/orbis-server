# Orbis: запуск сервера голоса и постоянного туннеля Cloudflare (orbis.yofico.net -> этот компьютер).
# Каждый — в скрытом окне (не закрыть случайно), независимо от VS Code; сервер сам перезапускается, если упал. Запускается сам при входе в Windows
# (ярлык Orbis-server.cmd в папке «Автозагрузка»). Повторный запуск — перезапуск: старые процессы гасятся.
# Туннель: %USERPROFILE%\.cloudflared\config.yml (туннель orbis); сервер: run-server.ps1.
# OTA для стенда (постоянный): https://orbis.yofico.net/xiaozhi/ota/
$base = Join-Path $env:LOCALAPPDATA 'orbis-server'
$logs = Join-Path $base 'logs'
New-Item -ItemType Directory -Force $logs | Out-Null
$cf = Join-Path $base 'bin\cloudflared.exe'

Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -eq 'cloudflared.exe') -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'app\.py') -or
    ($_.Name -eq 'powershell.exe' -and $_.CommandLine -match 'run-server\.ps1')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Start-Process -FilePath $cf -ArgumentList @('tunnel', '--no-autoupdate', '--logfile', (Join-Path $logs 'tunnel-orbis.log'), 'run', 'orbis') -WindowStyle Hidden
Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'run-server.ps1')) -WindowStyle Hidden
Write-Output 'Orbis: сервер и туннель orbis.yofico.net запущены. OTA для стенда: https://orbis.yofico.net/xiaozhi/ota/'
