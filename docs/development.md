# Build and test on Windows

The desktop shell uses .NET 8 and WebView2. The Python engine serves the dashboard on localhost and uses installed desktop Excel for workbook integration.

## Requirements

- Python 3.13 and the .NET 8 SDK or a compatible newer .NET SDK
- Inno Setup and the Microsoft Evergreen WebView2 bootstrapper for packaging
- Desktop Microsoft Excel for testing workbook reads and writes

## Tests

From the repository root in PowerShell:

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m unittest discover -s tests
```

## Windows installer

```powershell
.\Build-Installer.ps1 `
  -InnoCompiler 'C:\path\to\ISCC.exe' `
  -WebViewBootstrapper 'C:\path\to\MicrosoftEdgeWebView2Setup.exe' `
  -BuildDirectory '.\build' `
  -OutputDirectory '.\dist'
```

The script runs the tests, bundles the Python engine with its workbook templates, publishes the Windows desktop shell, and writes **dist/ShiftSync-Setup.exe**. The build does not require live MyJob, iCloud or GitHub credentials.

## Local development

For dashboard development, run `& .\.venv\Scripts\python.exe app.py` and open the localhost URL printed by the engine. Use the packaged desktop app to test the MyJob pop-up and tray integration. Set `SHIFTSYNC_HOME` to a separate test directory and `SHIFTSYNC_PORT` to an unused port when testing alongside the installed engine. Use test input files and keep real credentials, rosters and workbooks out of commits.

## Publish an incremental update

Keep the installer payload directory from each published release. To make a patch
for an older version, add the following arguments to the installer build command:

```powershell
-PreviousPayload 'C:\path\to\published-payload' -PreviousVersion '1.4.0'
```

The build compares the two complete payloads and writes a file such as
`ShiftSync-Update-v1.4.0-to-v1.5.0.zip`. Upload it to the matching GitHub Release
alongside the installer. GitHub must return its SHA-256 asset digest to enable
in-app installation. Publish the full installer for older versions and as a
fallback when a file fails verification. Use the actual payload shipped with
the previous installer so its file hashes match installed copies.


### Sign the release

After building the installer and all matching patch ZIPs, sign their metadata
with the Shift Sync release key. This key is stored outside Git and protected
by the Windows user's DPAPI. The application pins only its public key.

```powershell
python release_trust.py 'C:\path\to\release-key.dpapi' --version v1.5.0 `
  --output 'dist/ShiftSync-Release.json' 'dist/ShiftSync-Setup.exe' `
  'dist/ShiftSync-Update-v1.4.0-to-v1.5.0.zip'
```

Upload the signed manifest alongside the exact files it lists. Releases
missing trusted metadata are unavailable for in-app installation starting
with version 1.5.0. If a trusted code-signing certificate is available in
the current user's certificate store, pass its thumbprint to the installer
build with `-SigningCertificateThumbprint` before creating the release manifest.

## Regular and beta releases

The **reg** branch supplies Regular releases. The **beta** branch supplies
nightly Beta builds. **main** hosts the scheduled workflow and tracks Regular.
Users can change channels in **Settings → App updates** without a GitHub
account. Beta choices are stored locally. Returning from a beta build uses the
regular installer over the same application data folder.

The GitHub workflow queues nightly builds at 17:25 UTC and regular builds at
17:43 UTC on Sundays. Regular scheduled builds skip a branch with no commits
since its last release. For an urgent patch, update **reg** and manually run
**Channel releases** with the **reg** channel from **main**.

The publishing job uses a separate signing key in the main-only
**release-publishing** environment. The offline release key is not shared with
GitHub. A matching cached installer payload enables a small incremental
package. Every release also includes the full installer.

## SecureSync service

The versioned binary snapshot API lives in **securesync-api** and uses a private
Vercel Blob store. Deploy that directory with the Vercel CLI. Provision the
private store in the target project's production environment, then verify
**/api/health** returns a ready response. Keep preview and production storage
separate. Production limits bursts on **/api/vault** through Vercel Firewall.

The desktop client derives separate encryption and access material from
the device-generated recovery key. Only the derived access credential and
encrypted snapshot reach the service. The client keeps the original recovery
key in Windows DPAPI. Vault writes are conditional on an ETag. A future
mobile client would need the same envelope and key derivation plus its own
platform key store.

Use **SHIFTSYNC_SECURESYNC_ENDPOINT** to point a test build at a separate HTTPS
service. **SHIFTSYNC_DISABLE_FEATURES** accepts a comma-separated list of
`forecast`, `greeting`, and `secure_sync`. An unavailable SecureSync endpoint
leaves the local backup flow available.
