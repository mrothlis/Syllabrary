<#
  Install or update Syllabrary on Windows Server with IIS.
  Full instructions: docs/install/windows-iis.md

  Run in an ADMINISTRATOR PowerShell window, from the Syllabrary folder:
    cd C:\Syllabrary
    powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1

  Run it again at any time to update after downloading a new version: it keeps
  your settings (.env) and database.

  To install without questions (for example from a deployment tool), give the
  three answers on the command line:
    .\deploy\windows\install.ps1 -HostName syllabus.example.edu `
        -DatabaseUrl 'mssql://LOGIN:PASSWORD@SQLSERVER-NAME:1433/syllabrary' `
        -TimeZone America/New_York
#>
param(
    [string]$HostName = '',
    [string]$DatabaseUrl = '',
    [string]$TimeZone = ''
)
$ErrorActionPreference = 'Stop'

$AppDir   = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Venv     = Join-Path $AppDir 'venv'
$Python   = Join-Path $Venv 'Scripts\python.exe'
$EnvFile  = Join-Path $AppDir '.env'
$SiteName = 'Syllabrary'
$PoolName = 'Syllabrary'

function Say($text) { Write-Host $text }
function Fail($text) { Write-Host ''; Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }
function Ask($prompt, $default) {
    if ($default) { $answer = Read-Host "$prompt [$default]" } else { $answer = Read-Host $prompt }
    if ([string]::IsNullOrWhiteSpace($answer)) { return $default } else { return $answer.Trim() }
}
function Get-Setting($name) {
    if (-not (Test-Path $EnvFile)) { return '' }
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^$name=" } | Select-Object -Last 1
    if ($line) { return $line.Substring($name.Length + 1) } else { return '' }
}
function New-RandomString($length) {
    $chars = [char[]]'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
    $bytes = New-Object byte[] $length
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}
function Invoke-Manage {
    & $Python (Join-Path $AppDir 'manage.py') @args
    if ($LASTEXITCODE -ne 0) { Fail "manage.py $($args -join ' ') failed (see the messages above)." }
}

# --- Checks ----------------------------------------------------------------
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'Open PowerShell with "Run as administrator", then run this again.'
}
if (-not (Test-Path (Join-Path $AppDir 'manage.py'))) { Fail "Can't find manage.py in $AppDir." }

$py = Get-Command py -ErrorAction SilentlyContinue
$systemPython = $null
if ($py) { $systemPython = @('py', '-3') } else {
    $p = Get-Command python -ErrorAction SilentlyContinue
    if ($p -and $p.Source -notlike '*WindowsApps*') { $systemPython = @($p.Source) }
}
if (-not $systemPython) { Fail 'Python is not installed. Install Python 3.14 from python.org (step 2.3 of the guide), then run this again.' }
$cmd = $systemPython[0]; $rest = @($systemPython | Select-Object -Skip 1)
$pyVersion = & $cmd @rest -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ($LASTEXITCODE -ne 0 -or [version]$pyVersion -lt [version]'3.10') {
    Fail "Syllabrary needs Python 3.10 or newer (found $pyVersion). Install Python 3.14 from python.org (step 2.3 of the guide), then run this again."
}
Say "Using Python $pyVersion."

Import-Module WebAdministration -ErrorAction SilentlyContinue
if (-not (Get-Module WebAdministration)) { Fail 'IIS is not installed. Do Part 2 of the guide first.' }
$handler = Get-WebGlobalModule | Where-Object { $_.Name -eq 'httpPlatformHandler' }
if (-not $handler) { Fail 'The IIS HttpPlatformHandler module is not installed. Do Part 2 of the guide first.' }

# --- Questions (first time only) --------------------------------------------
$firstTime = -not (Test-Path $EnvFile)
if ($firstTime) {
    Say 'Syllabrary setup. Press Enter to accept the suggestion in [brackets].'
    Say ''
    if (-not $HostName) {
        Say '1. Web address people will use, without https:// (for example syllabus.example.edu)'
        $HostName = Ask '   Web address' ''
    }
    if (-not $HostName) { Fail 'A web address is needed.' }
    $hostName = ($HostName -replace '^https?://', '') -replace '/.*$', ''
    $dbUrl = $DatabaseUrl
    if (-not $dbUrl) {
        Say ''
        Say '2. Database address (see docs\install\databases.md). For SQL Server, for example:'
        Say '   mssql://LOGIN:PASSWORD@SQLSERVER-NAME:1433/syllabrary'
        $dbUrl = Ask '   Database address' ''
    }
    if (-not $dbUrl) { Fail 'A database address is needed.' }
    $tz = $TimeZone
    if (-not $tz) {
        Say ''
        Say '3. Time zone, as a name such as America/Chicago, Europe/London or Asia/Singapore'
        $tz = Ask '   Time zone' 'UTC'
    }

    $secret = New-RandomString 64
    $content = @"
# Syllabrary settings, written by install.ps1 on $(Get-Date -Format yyyy-MM-dd).
# Explained in docs\install\linux-docker.md, Appendix B. After a change,
# restart the site: Restart-WebAppPool -Name $PoolName
DJANGO_ALLOWED_HOSTS=$hostName,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://$hostName
DJANGO_BEHIND_HTTPS_PROXY=true
DJANGO_SECRET_KEY=$secret
DJANGO_DEBUG=false
DATABASE_URL=$dbUrl
TIME_ZONE=$tz
SIS_ADAPTER=csv
SIS_CSV_DIR=$AppDir\data\schedule
"@
    [System.IO.File]::WriteAllText($EnvFile, $content, (New-Object System.Text.UTF8Encoding($false)))
    Say 'Settings saved in .env'
} else {
    $hostName = (Get-Setting 'DJANGO_ALLOWED_HOSTS').Split(',')[0]
    Say "Updating the existing install for $hostName (settings in .env are kept)."
}

# --- Python packages ---------------------------------------------------------
# On an update, stop the site first: Windows won't let pip replace files that
# the running site has open, which leaves a half-updated package behind.
if (Test-Path "IIS:\AppPools\$PoolName") {
    if ((Get-WebAppPoolState -Name $PoolName).Value -ne 'Stopped') {
        Say 'Stopping the site while it updates (it starts again at the end)...'
        Stop-WebAppPool -Name $PoolName
    }
    $venvPython = [regex]::Escape($Venv)
    for ($i = 0; $i -lt 30; $i++) {
        $running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -match "^$venvPython" -or $_.CommandLine -match 'waitress' }
        if ((Get-WebAppPoolState -Name $PoolName).Value -eq 'Stopped' -and -not $running) { break }
        Start-Sleep -Seconds 1
    }
}
Say 'Installing Python packages (a few minutes)...'
if (-not (Test-Path $Python)) {
    & $cmd @rest -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Fail 'Could not create the Python environment.' }
}
& $Python -m pip install --upgrade pip --quiet
# Exact versions with checksums: the same packages CI tests and Docker uses.
& $Python -m pip install --require-hashes -r (Join-Path $AppDir 'requirements-lock.txt')
if ($LASTEXITCODE -ne 0) { Fail 'Installing Python packages failed. Check internet access to pypi.org.' }
$dbUrl = Get-Setting 'DATABASE_URL'
if ($dbUrl -like 'mssql*') { & $Python -m pip install -r (Join-Path $AppDir 'requirements-sqlserver.txt') }
if ($dbUrl -like 'mysql*') { & $Python -m pip install -r (Join-Path $AppDir 'requirements-mysql.txt') }
if ($LASTEXITCODE -ne 0) { Fail 'Installing the database driver failed.' }

# --- Folders, database, static files ------------------------------------------
foreach ($d in 'data', 'data\schedule', 'data\import', 'logs', 'staticfiles') {
    New-Item -ItemType Directory -Force -Path (Join-Path $AppDir $d) | Out-Null
}
Say 'Setting up the database...'
Invoke-Manage migrate --noinput
Invoke-Manage collectstatic --noinput
Invoke-Manage setup_site

# --- IIS --------------------------------------------------------------------
# With the IIS URL Rewrite module, send http:// visitors to https:// (except
# local checks on this server). Without it, leave the rule out: IIS refuses a
# web.config that names a module it doesn't have.
$rewrite = ''
if (Get-WebGlobalModule | Where-Object { $_.Name -eq 'RewriteModule' }) {
    $rewrite = @'
    <rewrite>
      <rules>
        <rule name="Redirect to HTTPS" stopProcessing="true">
          <match url="(.*)" />
          <conditions>
            <add input="{HTTPS}" pattern="^OFF$" />
            <add input="{HTTP_HOST}" pattern="^(localhost|127\.0\.0\.1)(:\d+)?$" negate="true" />
          </conditions>
          <action type="Redirect" url="https://{HTTP_HOST}/{R:1}" redirectType="Permanent" />
        </rule>
      </rules>
    </rewrite>
'@
} else {
    Say 'Note: IIS URL Rewrite is not installed, so http:// visitors will not be sent to https:// (see step 5 of the guide).'
}
$webConfig = (Get-Content (Join-Path $PSScriptRoot 'web.config.template') -Raw).Replace('{{APP_DIR}}', $AppDir).Replace('{{REWRITE}}', $rewrite)
[System.IO.File]::WriteAllText((Join-Path $AppDir 'web.config'), $webConfig, (New-Object System.Text.UTF8Encoding($false)))

if (-not (Test-Path "IIS:\AppPools\$PoolName")) {
    New-WebAppPool -Name $PoolName | Out-Null
}
Set-ItemProperty "IIS:\AppPools\$PoolName" -Name managedRuntimeVersion -Value ''
Set-ItemProperty "IIS:\AppPools\$PoolName" -Name startMode -Value 'AlwaysRunning'
Set-ItemProperty "IIS:\AppPools\$PoolName" -Name processModel.identityType -Value 'ApplicationPoolIdentity'  # a low-privilege virtual account, never an administrator

if (-not (Test-Path "IIS:\Sites\$SiteName")) {
    $default = Get-Website | Where-Object { $_.Name -eq 'Default Web Site' }
    if ($default -and $default.State -eq 'Started') {
        Say 'Stopping the "Default Web Site" so Syllabrary can use port 80.'
        Stop-Website -Name 'Default Web Site'
    }
    New-Website -Name $SiteName -PhysicalPath $AppDir -ApplicationPool $PoolName -Port 80 | Out-Null
}

# The site's identity reads the app and writes logs and data.
$identity = "IIS AppPool\$PoolName"
icacls $AppDir /grant "${identity}:(OI)(CI)RX" /T /Q | Out-Null
foreach ($d in 'logs', 'data') { icacls (Join-Path $AppDir $d) /grant "${identity}:(OI)(CI)M" /T /Q | Out-Null }
# Administrators and SYSTEM by their fixed IDs, which work in every Windows language.
icacls $EnvFile /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' "${identity}:R" /Q | Out-Null

if ((Get-WebAppPoolState -Name $PoolName).Value -eq 'Stopped') { Start-WebAppPool -Name $PoolName } else { Restart-WebAppPool -Name $PoolName }
Start-Website -Name $SiteName -ErrorAction SilentlyContinue

# --- Check ------------------------------------------------------------------
Say 'Waiting for Syllabrary to answer...'
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1/healthz' -TimeoutSec 10
        if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch { Start-Sleep -Seconds 2 }
}
Say ''
if ($ok) {
    # The smoke test: the pages a visitor and an administrator need, every database
    # update applied, the security headers. See docs/operations.md.
    & $Python (Join-Path $AppDir 'manage.py') smoke_test --url http://127.0.0.1 --host localhost
    if ($LASTEXITCODE -ne 0) {
        Say ''
        Say 'Syllabrary started but did not pass its smoke test (the lines marked FAIL above).'
        Say "Look in $AppDir\logs for the error. To go back to the version you had, follow"
        Say '"Going back to an earlier version" in docs/install/windows-iis.md.'
        exit 1
    }
    Say "Syllabrary is running in IIS for $hostName."
    Say 'Next: add the HTTPS certificate (Part 5 of the guide), then create your administrator:'
    Say "  $AppDir\deploy\windows\manage.cmd createsuperuser"
} else {
    Say "Syllabrary did not answer. Look in $AppDir\logs for the error, and see Troubleshooting in the guide."
    exit 1
}
