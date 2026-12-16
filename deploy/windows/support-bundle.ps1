<#
  Collect what a helper needs to see into one zip file: versions, IIS state,
  recent logs, health results, and the settings WITH EVERY SECRET REMOVED.
  Logs can still name people (sign-ins, email addresses), so open the zip and
  look before sending it anywhere.

  Run in an ADMINISTRATOR PowerShell window, from the Syllabrary folder:
    cd C:\Syllabrary
    powershell -ExecutionPolicy Bypass -File .\deploy\windows\support-bundle.ps1

  Attach the zip when you ask for help: https://github.com/mrothlis/syllabrary/issues
#>
$ErrorActionPreference = 'Continue'

$AppDir  = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Python  = Join-Path $AppDir 'venv\Scripts\python.exe'
$EnvFile = Join-Path $AppDir '.env'
$Stamp   = Get-Date -Format 'yyyy-MM-dd-HHmm'
$Work    = Join-Path ([System.IO.Path]::GetTempPath()) "syllabrary-support-$Stamp"
$Out     = Join-Path $AppDir "support-bundle-$Stamp.zip"

New-Item -ItemType Directory -Force $Work | Out-Null

# System and version.
$system = @(
    "Syllabrary support bundle, made $(Get-Date) on $env:COMPUTERNAME"
    ''
    "version: $(git -C $AppDir describe --tags --always 2>$null)"
    "windows: $([System.Environment]::OSVersion.VersionString)"
    "python:  $(& $Python --version 2>&1)"
    ''
    'Disk space:'
    (Get-PSDrive -PSProvider FileSystem | Out-String)
)
$system | Set-Content (Join-Path $Work 'system.txt')

# IIS state.
try {
    Import-Module WebAdministration
    Get-Website | Out-String | Set-Content (Join-Path $Work 'iis-sites.txt')
    Get-IISAppPool | Out-String | Add-Content (Join-Path $Work 'iis-sites.txt')
} catch { "IIS state could not be read: $_" | Set-Content (Join-Path $Work 'iis-sites.txt') }

# Recent app logs (the newest files in logs\).
$logDir = Join-Path $AppDir 'logs'
if (Test-Path $logDir) {
    Get-ChildItem $logDir -File | Sort-Object LastWriteTime -Descending | Select-Object -First 3 | ForEach-Object {
        Get-Content $_.FullName -Tail 400 | Set-Content (Join-Path $Work ("log-" + $_.Name))
    }
}

# Settings, with every secret removed.
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        if ($_ -match '^([A-Za-z0-9_]*(SECRET|PASSWORD|PASSPHRASE|TOKEN|KEY)[A-Za-z0-9_]*)=.+') { "$($Matches[1])=[hidden]" } else { $_ }
    } | Set-Content (Join-Path $Work 'settings-redacted.env')
}

# Health and smoke test, if the app's Python works.
if (Test-Path $Python) {
    & $Python (Join-Path $AppDir 'manage.py') check_health --no-email *> (Join-Path $Work 'health.txt')
    & $Python (Join-Path $AppDir 'manage.py') smoke_test *> (Join-Path $Work 'smoke-test.txt')
}

if (Test-Path $Out) { Remove-Item $Out -Force }
Compress-Archive -Path (Join-Path $Work '*') -DestinationPath $Out
Remove-Item $Work -Recurse -Force

Write-Host "Support bundle saved: $Out"
Write-Host ''
Write-Host 'It holds NO passwords or secrets (they are replaced with [hidden]), but the'
Write-Host 'logs can mention people''s names and addresses. Open the zip and look before'
Write-Host 'you send it. Attach it when you ask for help:'
Write-Host 'https://github.com/mrothlis/syllabrary/issues'
