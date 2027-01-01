param(
    [Parameter(Mandatory)][string]$InnoCompiler,
    [Parameter(Mandatory)][string]$WebViewBootstrapper,
    [string]$BuildDirectory = (Join-Path $PSScriptRoot 'build'),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '..'),
    [string]$PreviousPayload,
    [string]$PreviousVersion,
    [string]$SigningCertificateThumbprint
)

$ErrorActionPreference = 'Stop'
$compiler = (Resolve-Path -LiteralPath $InnoCompiler).Path
$bootstrapper = (Resolve-Path -LiteralPath $WebViewBootstrapper).Path
$build = (New-Item -ItemType Directory -Force -Path $BuildDirectory).FullName
$output = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName
$payload = (New-Item -ItemType Directory -Path (Join-Path $build ("payload-" + [guid]::NewGuid()))).FullName
if ([bool]$PreviousPayload -ne [bool]$PreviousVersion) { throw 'Provide both PreviousPayload and PreviousVersion.' }
if ($PreviousPayload) {
    $PreviousPayload = (Resolve-Path -LiteralPath $PreviousPayload).Path
    if ($PreviousVersion -notmatch '^\d+\.\d+\.\d+(-beta\.\d+)?$') { throw 'PreviousVersion must be a stable version or a numbered beta version.' }
}
$python = Join-Path $build 'venv/Scripts/python.exe'
$dashboardSources = @('index.html', 'ui.js', 'today.js')
$dashboardHashes = @{}
foreach ($file in $dashboardSources) {
    $dashboardHashes[$file] = (Get-FileHash -LiteralPath "$PSScriptRoot/$file").Hash
}

function Assert-BuildStep($Label) {
    if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit $LASTEXITCODE)." }
}

if (-not (Test-Path -LiteralPath $python)) {
    python -m venv (Join-Path $build 'venv')
    Assert-BuildStep 'Python environment setup'
}
& $python -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt') 'pyinstaller==6.22.3'
Assert-BuildStep 'Python dependency installation'

Push-Location $PSScriptRoot
try {
    & $python -m unittest discover -s tests
    Assert-BuildStep 'Calendar tests'
    dotnet run --project tests/MyJobRoutes/MyJobRoutes.csproj
    Assert-BuildStep 'MyJob page routing tests'
    $engineArguments = @(
        '--noconfirm', '--onedir', '--noconsole', '--name', 'ShiftSyncEngine',
        '--distpath', "$build/python", '--workpath', "$build/pyinstaller", '--specpath', $build,
        '--icon', "$PSScriptRoot/ShiftSync.ico", '--add-data', "$PSScriptRoot/index.html;.",
        '--add-data', "$PSScriptRoot/ui.js;.", '--add-data', "$PSScriptRoot/today.js;.", '--add-data', "$PSScriptRoot/australian_holidays.json;.",
        '--add-data', "$PSScriptRoot/templates/weekly-pay.xlsx;templates",
        '--add-data', "$PSScriptRoot/templates/weekly-pay-nz.xlsx;templates",
        '--add-data', "$PSScriptRoot/new_zealand_holidays.json;.",
        '--collect-data', 'tzdata', '--collect-submodules', 'caldav',
        '--hidden-import', 'win32timezone', '--copy-metadata', 'caldav', "$PSScriptRoot/app.py"
    )
    & $python -m PyInstaller @engineArguments
    Assert-BuildStep 'Engine build'
    foreach ($file in $dashboardSources) {
        $sourceHash = (Get-FileHash -LiteralPath "$PSScriptRoot/$file").Hash
        $engineHash = (Get-FileHash -LiteralPath "$build/python/ShiftSyncEngine/_internal/$file").Hash
        if ($sourceHash -ne $dashboardHashes[$file] -or $engineHash -ne $dashboardHashes[$file]) {
            throw "Dashboard source changed or did not match the packaged file: $file. Build from an isolated checkout."
        }
    }
    $engineFolder = New-Item -ItemType Directory -Force -Path "$payload/engine"
    Copy-Item -Path "$build/python/ShiftSyncEngine/*" -Destination $engineFolder.FullName -Recurse -Force
    $version = (Select-String -LiteralPath "$PSScriptRoot/Installer.iss" -Pattern '^AppVersion=(.+)$').Matches[0].Groups[1].Value
    $project = if ($version -match '-beta\.') { 'WinUI/ShiftSync.WinUI.csproj' } else { 'Desktop/ShiftSyncDesktop.csproj' }
    dotnet publish "$PSScriptRoot/$project" -c Release -r win-x64 --self-contained true -o $payload '-p:RestoreSources=https://api.nuget.org/v3/index.json'
    Assert-BuildStep 'Shift Sync app build'
    if ($project -like 'WinUI/*') {
        # Unpackaged WinUI resolves App.xaml through the executable's resource index.
        $resourceIndex = Join-Path $PSScriptRoot 'WinUI/bin/Release/net8.0-windows10.0.19041.0/win-x64/ShiftSyncDesktop.pri'
        Copy-Item -LiteralPath $resourceIndex -Destination $payload -Force
    }
    Copy-Item -LiteralPath "$PSScriptRoot/Apply-Update.ps1" -Destination $payload
    if ($PreviousPayload) {
        $version = (Select-String -LiteralPath "$PSScriptRoot/Installer.iss" -Pattern '^AppVersion=(.+)$').Matches[0].Groups[1].Value
        $patch = Join-Path $output "ShiftSync-Update-v$PreviousVersion-to-v$version.zip"
        & $python "$PSScriptRoot/update_bundle.py" $PreviousPayload $payload $PreviousVersion $version $patch
        Assert-BuildStep 'Incremental update build'
    }
    & $compiler "/DPayloadPath=$payload" "/DBootstrapPath=$bootstrapper" "/O$output" /Qp "$PSScriptRoot/Installer.iss"
    Assert-BuildStep 'Installer compilation'
    if ($SigningCertificateThumbprint) {
        $cert = Get-Item -LiteralPath "Cert:/CurrentUser/My/$SigningCertificateThumbprint"
        $signature = Set-AuthenticodeSignature -LiteralPath (Join-Path $output 'ShiftSync-Setup.exe') `
            -Certificate $cert -HashAlgorithm SHA256 -TimestampServer 'http://timestamp.digicert.com'
        if ($signature.Status -ne 'Valid') { throw "Installer signature status: $($signature.Status)" }
    }
} finally {
    Pop-Location
}
