# Развёртывание БД АИС «Гостиница» из PowerShell.
# Нужен, когда встроенный терминал IDE не передаёт ввод пароля в getpass (python db/deploy.py «висит»
# или пароль не принимается). Пароль суперпользователя запрашивается здесь в скрытом виде и передаётся
# сценарию deploy.py через переменную окружения PGPASSWORD только на время выполнения.
#
#   .\db\deploy.ps1                 # пересоздать БД hotel с демо-данными (--drop)
#   .\db\deploy.ps1 -NoDrop         # создать, только если БД ещё нет
#   .\db\deploy.ps1 -Superuser postgres -DbHost 127.0.0.1 -Port 5432
param(
    [string]$Superuser = "postgres",
    [string]$DbHost = "127.0.0.1",
    [string]$Port = "5432",
    [switch]$NoDrop
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "config.ini")) {
    Copy-Item "config.example.ini" "config.ini"
    Write-Host "Создан config.ini из config.example.ini (пароли ролей можно поменять в нём)"
}

$secure = Read-Host "Пароль суперпользователя $Superuser (Enter — без пароля)" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))

# python из активного виртуального окружения, если оно есть (.venv в корне проекта)
$py = "python"
if (Test-Path ".venv\Scripts\python.exe") { $py = ".venv\Scripts\python.exe" }

$pyArgs = @("db/deploy.py", "--superuser", $Superuser, "--host", $DbHost, "--port", $Port)
if (-not $NoDrop) { $pyArgs += "--drop" }

try {
    $env:PGPASSWORD = $plain
    $env:PYTHONIOENCODING = "utf-8"
    & $py @pyArgs
    if ($LASTEXITCODE -ne 0) { throw "deploy.py завершился с ошибкой (код $LASTEXITCODE)" }
}
finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $plain = $null
}
