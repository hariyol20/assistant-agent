# Jalankan pytest di PostgreSQL LOKAL (bukan Neon). Argumen diteruskan ke pytest, mis.:
#   .\scripts\test_local.ps1
#   .\scripts\test_local.ps1 tests/test_sprint4.py -q
#
# Butuh binari resmi di %USERPROFILE%\pgsql-test\pgsql (versi mayor sama dengan Neon: 18).
# Server hanya mendengarkan 127.0.0.1, tanpa kata sandi (trust), isinya hanya data tes,
# dan dimatikan lagi setelah tes selesai.

$bin = Join-Path $env:USERPROFILE "pgsql-test\pgsql\bin"
$root = Join-Path $env:USERPROFILE "pgsql-test"
$data = Join-Path $root "data"
$port = 54329
$project = Split-Path $PSScriptRoot -Parent

if (-not (Test-Path "$bin\pg_ctl.exe")) {
    Write-Host "PostgreSQL lokal belum ada di $bin (lihat README bagian tes)."
    exit 1
}

if (-not (Test-Path "$data\PG_VERSION")) {
    & "$bin\initdb.exe" -D $data -U postgres -A trust -E UTF8 --locale=C | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Host "initdb gagal"; exit 1 }
}

# Start-Process + jendela tersembunyi: agar server tidak menahan keluaran terminal ini.
function Invoke-PgCtl([string[]]$Arguments) {
    $p = Start-Process -FilePath "$bin\pg_ctl.exe" -ArgumentList $Arguments -WindowStyle Hidden -PassThru
    $null = $p.Handle  # PowerShell 5.1: tanpa ini ExitCode kosong
    $p.WaitForExit()
    return $p.ExitCode
}

$started = $false
& "$bin\pg_isready.exe" -h 127.0.0.1 -p $port | Out-Null
if ($LASTEXITCODE -ne 0) {
    $opts = "`"-p $port -c listen_addresses=127.0.0.1 -c timezone=UTC -c fsync=off -c synchronous_commit=off -c full_page_writes=off`""
    if ((Invoke-PgCtl @("-D", "`"$data`"", "-l", "`"$root\server.log`"", "-o", $opts, "-w", "start")) -ne 0) {
        Write-Host "Server Postgres lokal gagal start, lihat $root\server.log"
        exit 1
    }
    $started = $true
}

$code = 1
$previousUrl = $env:TEST_DATABASE_URL
Push-Location $project
try {
    $exists = & "$bin\psql.exe" -h 127.0.0.1 -p $port -U postgres -d postgres -tAc "select 1 from pg_database where datname='assistant_test'"
    if ($exists -ne "1") {
        & "$bin\createdb.exe" -h 127.0.0.1 -p $port -U postgres assistant_test
        if ($LASTEXITCODE -ne 0) { throw "createdb gagal" }
    }
    # Variabel lingkungan menang atas .env, jadi tes dan alembic -x target=dev memakai database lokal.
    $env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:$port/assistant_test"
    & "$project\.venv\Scripts\python.exe" -m alembic -x target=dev upgrade head
    if ($LASTEXITCODE -ne 0) { throw "migrasi database tes gagal" }
    & "$project\.venv\Scripts\python.exe" -m pytest @args
    $code = $LASTEXITCODE
}
finally {
    $env:TEST_DATABASE_URL = $previousUrl
    Pop-Location
    if ($started) { Invoke-PgCtl @("-D", "`"$data`"", "-m", "fast", "-w", "stop") | Out-Null }
}
exit $code
