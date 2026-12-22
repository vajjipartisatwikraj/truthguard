# Starts the backend with the values from .env (KEY=value per line, # for comments).
Set-Location $PSScriptRoot
Get-Content .env | Where-Object { $_ -match '^\s*[^#\s][^=]*=' } | ForEach-Object {
    $name, $value = $_ -split '=', 2
    Set-Item -Path "Env:$($name.Trim())" -Value $value.Trim()
}
python -W ignore -m uvicorn truthguard.api.main:create_app --factory --port 8000 --log-level info
