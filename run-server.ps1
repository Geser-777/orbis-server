# Orbis: запуск сервера голоса (xiaozhi-server) на этом компьютере; упал — перезапуск через 5 с.
# Окружение — вне Dropbox: %LOCALAPPDATA%\orbis-server\venv (Python 3.10), opus.dll, ffmpeg, cloudflared — в %LOCALAPPDATA%\orbis-server\bin.
# Настройки и ключи — main\xiaozhi-server\data\.config.yaml (не в git). Лог сервера — main\xiaozhi-server\tmp\server.log.
$base = Join-Path $env:LOCALAPPDATA 'orbis-server'
$env:PATH = (Join-Path $base 'bin') + ';' + $env:PATH
$env:PYTHONIOENCODING = 'utf-8'
Set-Location (Join-Path $PSScriptRoot 'main\xiaozhi-server')
while ($true) {
    & (Join-Path $base 'venv\Scripts\python.exe') app.py
    Add-Content -Path (Join-Path $base 'logs\restarts.log') -Value ("{0} сервер завершился (код {1}), перезапуск" -f (Get-Date -Format s), $LASTEXITCODE)
    Start-Sleep -Seconds 5
}
