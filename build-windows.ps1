param([switch]$PackageOnly, [string]$Tag)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
pnpm --dir frontend install --frozen-lockfile
if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
pnpm --dir frontend build
if ($LASTEXITCODE) { throw 'Frontend build failed.' }

New-Item -ItemType Directory -Force build, release | Out-Null
& $python scripts/release.py metadata $Tag
if ($LASTEXITCODE) { throw 'Release metadata validation failed.' }
$frontend = (Resolve-Path -LiteralPath 'frontend/dist').Path
$assets = (Resolve-Path -LiteralPath 'assets').Path
$icon = (Resolve-Path -LiteralPath 'assets/musedesk.ico').Path
& $python -m PyInstaller --noconfirm --windowed --onedir --name MuseDesk `
    --icon "$icon" --version-file "$PSScriptRoot/build/version.txt" `
    --specpath build --workpath build --distpath 'build/package' `
    --add-data "${frontend};frontend/dist" `
    --add-data "${assets};assets" app_main.py
if ($LASTEXITCODE) { throw 'Windows package build failed.' }

Copy-Item -LiteralPath README.md -Destination 'build/package/MuseDesk/README.md' -Force
Compress-Archive -LiteralPath 'build/package/MuseDesk' -DestinationPath 'release/MuseDesk-Windows.zip' -Force

& $python scripts/release.py verify
if ($LASTEXITCODE) { throw 'Release package validation failed.' }
if ($PackageOnly) { exit 0 }

$current = Join-Path (Resolve-Path -LiteralPath 'release').Path 'current'
if ((Test-Path -LiteralPath $current) -and ((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Unexpected current path.'
}
$releaseDir = Join-Path $current 'MuseDesk'
$releaseExe = Join-Path $releaseDir 'MuseDesk.exe'
if (Get-Process MuseDesk -ErrorAction SilentlyContinue | Where-Object Path -eq $releaseExe) {
    throw 'The ZIP is ready. Exit the unpacked Muse Desk and its browser windows before updating that folder.'
}
$staged = (Resolve-Path -LiteralPath 'build/package/MuseDesk').Path
$internal = Join-Path $releaseDir '_internal'
New-Item -ItemType Directory -Force $internal | Out-Null
foreach ($target in @($releaseDir, $internal)) {
    $item = Get-Item -LiteralPath $target -Force
    if ($item.FullName -ne $target -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected release path.'
    }
}
robocopy (Join-Path $staged '_internal') $internal /MIR /XJ /R:1 /W:1 /NFL /NDL /NJH /NJS /NP
if ($LASTEXITCODE -ge 8) { throw 'Failed to sync the unpacked Windows runtime.' }
Copy-Item -LiteralPath (Join-Path $staged 'MuseDesk.exe'), (Join-Path $staged 'README.md') -Destination $releaseDir -Force
exit 0

