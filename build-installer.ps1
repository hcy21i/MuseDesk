param([string]$Package = "release/MuseDesk-Windows.zip")
$ErrorActionPreference = "Stop"
$bundle = Join-Path $PSScriptRoot "build/setup-assets"
$runtime = Join-Path $PSScriptRoot "build/MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
& .venv/Scripts/python.exe scripts/release.py metadata
if ($LASTEXITCODE) { throw "Invalid version" }
(Get-Content build/version.txt -Raw).Replace("MuseDesk.exe", "MuseDesk-Setup-x64.exe").Replace("Muse Desk'", "Muse Desk Setup'") | Set-Content build/setup-version.txt -Encoding utf8
$loader = "webview/lib/runtimes/win-x64/native/WebView2Loader.dll"
New-Item -ItemType Directory -Force "$bundle/webview/lib/runtimes/win-x64/native" | Out-Null
if (!(Test-Path -LiteralPath $runtime)) {
    Invoke-WebRequest "https://go.microsoft.com/fwlink/?linkid=2124701" -OutFile $runtime
}
$sig = Get-AuthenticodeSignature $runtime
if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "^CN=Microsoft Corporation,") { throw "Invalid runtime signature" }
Copy-Item -LiteralPath $runtime -Destination "$bundle/WebView2Setup.exe" -Force
Copy-Item -LiteralPath $Package -Destination "$bundle/MuseDesk-Windows.zip" -Force
(Get-FileHash $Package).Hash.ToLowerInvariant() | Set-Content "$bundle/package.sha256" -Encoding ascii
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path $Package).Path)
try {
    $entry = $zip.Entries | Where-Object { $_.FullName.Replace('\','/') -eq "MuseDesk/_internal/$loader" }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, "$bundle/$loader", $true)
} finally { $zip.Dispose() }
& .venv/Scripts/python.exe -m PyInstaller --noconfirm --onefile --windowed --version-file "$PSScriptRoot/build/setup-version.txt" --name MuseDesk-Setup-x64 --icon "$PSScriptRoot/assets/musedesk.ico" --specpath build --workpath build --distpath release --add-data "$bundle;." setup_windows.py
if ($LASTEXITCODE) { throw "Installer build failed" }
$hash = (Get-FileHash release/MuseDesk-Setup-x64.exe).Hash.ToLowerInvariant()
"$hash  MuseDesk-Setup-x64.exe" | Set-Content release/MuseDesk-Setup-x64.exe.sha256 -Encoding ascii
