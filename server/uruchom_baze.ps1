# SuperSecureLog - baza PostgreSQL + TimescaleDB w Dockerze (Windows / PowerShell)
#   .\uruchom_baze.ps1            start (tworzy baze i tabele, jesli ich nie ma)
#   .\uruchom_baze.ps1 schemat    wgraj ponownie db\init\01_schema.sql (bezpieczne, IF NOT EXISTS)
#   .\uruchom_baze.ps1 logi       ostatnie logi kontenera
#   .\uruchom_baze.ps1 stop       zatrzymanie (dane zostaja)
#   .\uruchom_baze.ps1 reset      USUWA wszystkie dane i tworzy baze od nowa
#   .\uruchom_baze.ps1 psql       konsola SQL
# Jesli PowerShell blokuje skrypty:  powershell -ExecutionPolicy Bypass -File .\uruchom_baze.ps1
# (komunikaty celowo bez polskich znakow - PowerShell 5.1 zle czyta UTF-8 bez BOM)
param([string]$Akcja = "start")
# "Continue": w PS 5.1 przy "Stop" komunikaty docker/psql na stderr przerywalyby skrypt;
# bledy sprawdzamy recznie przez $LASTEXITCODE
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$C = "ssl_timescaledb"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Brak Dockera - zainstaluj Docker Desktop." }

if (-not (Test-Path .env)) {
    $chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $pass = -join (1..20 | ForEach-Object { $chars | Get-Random })
    (Get-Content .env.example) -replace '^DB_PASSWORD=.*', "DB_PASSWORD=$pass" | Set-Content .env -Encoding ascii
    Write-Host "Utworzono .env z losowym haslem bazy. Uzupelnij w nim TB_HOST i TB_TOKEN."
}
$cfg = @{}
Get-Content .env | Where-Object { $_ -match '^\s*([A-Z_]+)=(.*)$' } | ForEach-Object { $cfg[$Matches[1]] = $Matches[2].Trim() }
$user = if ($cfg.DB_USER) { $cfg.DB_USER } else { "ssl" }
$db   = if ($cfg.DB_NAME) { $cfg.DB_NAME } else { "ssl" }
$port = if ($cfg.DB_PORT) { $cfg.DB_PORT } else { "5432" }

function Sql([string]$q) { docker exec $C psql -U $user -d $db -At -c $q 2>$null }

function Wgraj-Schemat {
    Write-Host "Wgrywam db\init\01_schema.sql ..."
    docker cp "db/init/01_schema.sql" "${C}:/tmp/01_schema.sql" | Out-Null
    docker exec $C psql -v ON_ERROR_STOP=1 -U $user -d $db -f /tmp/01_schema.sql
    if ($LASTEXITCODE -ne 0) { throw "Blad w schemacie (wyzej komunikat ERROR z psql)." }
}

function Czekaj {
    Write-Host -NoNewline "Czekam na baze"
    $st = "?"
    for ($i = 0; $i -lt 90; $i++) {
        $st = (docker inspect -f '{{.State.Health.Status}}' $C 2>$null)
        if ($st -eq "healthy") { break }
        Write-Host -NoNewline "."; Start-Sleep 2
    }
    Write-Host ""
    if ($st -ne "healthy") {
        docker logs --tail 40 $C
        throw "Baza nie wstala - logi powyzej."
    }
}

switch ($Akcja) {
    "start" {
        docker compose up -d
        if ($LASTEXITCODE -ne 0) { throw "docker compose up nie powiodlo sie." }
        Czekaj
        if ((Sql "SELECT to_regclass('public.zdarzenia') IS NOT NULL") -ne "t") {
            Write-Host "Brak tabel (inicjalizacja nie przeszla) - wgrywam schemat recznie."
            Wgraj-Schemat
        }
        docker exec $C psql -U $user -d $db -c "SELECT extversion AS timescaledb FROM pg_extension WHERE extname='timescaledb';" -c "SELECT hypertable_name FROM timescaledb_information.hypertables;"
        Write-Host "Baza gotowa: postgresql://$user@localhost:$port/$db"
    }
    "schemat" { Wgraj-Schemat }
    "logi"  { docker logs --tail 80 $C }
    "stop"  { docker compose stop }
    "reset" {
        if ((Read-Host "Usunac WSZYSTKIE dane bazy? wpisz TAK") -ne "TAK") { exit 1 }
        docker compose down -v
        & $PSCommandPath start
    }
    "psql"  { docker exec -it $C psql -U $user -d $db }
    default { Write-Host "uzycie: .\uruchom_baze.ps1 [start|schemat|logi|stop|reset|psql]"; exit 1 }
}
