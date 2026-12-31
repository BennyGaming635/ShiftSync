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
