param(
    [Parameter(Mandatory)][string]$Stage,
    [Parameter(Mandatory)][string]$Install,
    [Parameter(Mandatory)][int]$DesktopPid,
    [Parameter(Mandatory)][int]$EnginePid,
    [switch]$Recover
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = [Windows.Forms.Form]::new()
$form.Text = 'Shift Sync Software Update'
$form.StartPosition = 'CenterScreen'
$form.ClientSize = [Drawing.Size]::new(470, 172)
$form.FormBorderStyle = 'FixedDialog'
$form.ControlBox = $false
$form.BackColor = [Drawing.Color]::FromArgb(238, 244, 255)
$title = [Windows.Forms.Label]::new()
$title.Font = [Drawing.Font]::new('Segoe UI', 17)
$title.SetBounds(24, 22, 420, 38)
$title.Text = 'Updating Shift Sync'
$progress = [Windows.Forms.ProgressBar]::new()
$progress.SetBounds(25, 80, 420, 15)
$detail = [Windows.Forms.Label]::new()
$detail.SetBounds(24, 110, 425, 40)
$detail.Text = 'Waiting for Shift Sync to close…'
$form.Controls.AddRange(@($title,$progress,$detail))

function Show-Progress([int]$Percent, [string]$Status) {
    $progress.Value = $Percent
    $detail.Text = $Status
    [Windows.Forms.Application]::DoEvents()
}

function Check-Path([string]$Relative) {
    if ($Relative -notmatch '^[A-Za-z0-9_.+@ /-]+$' -or
        $Relative -match '(^|/)(\.{1,2}|[^/]*[. ])(/|$)' -or
        $Relative -match '(?i)^unins' -or $Relative.Contains('//') -or
        $Relative.StartsWith('/') -or $Relative.EndsWith('/')) {
        throw 'Invalid update file path.'
    }
    $path = $Install
    foreach ($part in $Relative.Split('/')) {
        $path = Join-Path $path $part
        $existing = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        if ($existing -and ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The installation contains a redirected update path.'
        }
    }
    return $path
}

function Get-Hash([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        $algorithm = [Security.Cryptography.SHA256]::Create()
        $stream = [IO.File]::OpenRead($Path)
        try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
        finally {
            $stream.Dispose()
            $algorithm.Dispose()
        }
    }
    return $null
}

$form.Show()
[Windows.Forms.Application]::DoEvents()
$journal = Join-Path $Install "ShiftSync.update-pending"
$clock = [Diagnostics.Stopwatch]::StartNew()
$backupRoot = Join-Path $Stage 'backup'
$canRestart = $false
$completed = $false
$mutex = $null
$ownsMutex = $false

function Restore-Backup($Changes) {
    foreach ($change in $Changes) {
        $destination = Check-Path $change.path
        if ($change.before) {
            $backup = Join-Path $backupRoot $change.path
            if ((Get-Hash $backup) -ne $change.before) { throw 'An update backup failed verification.' }
            [IO.File]::Copy($backup, $destination, $true)
        } else {
            [IO.File]::Delete($destination)
        }
    }
    [IO.File]::Delete($journal)
}

try {
    foreach ($processId in @($DesktopPid,$EnginePid)) {
        if ($processId -le 0) { continue }
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if ($process -and !$process.WaitForExit(12000)) { throw 'Shift Sync is still running.' }
    }
    $mutex = [Threading.Mutex]::new($false, 'LocalShiftSyncDesktop')
    try { $ownsMutex = $mutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (!$ownsMutex) { throw 'Shift Sync reopened before the update could start. Quit and retry.' }
    $canRestart = $true
    $manifest = Get-Content -LiteralPath (Join-Path $Stage 'patch.json') -Raw | ConvertFrom-Json
    if ($Recover) {
        Show-Progress 0 'Restoring the previous version…'
        Restore-Backup $manifest.files
        Show-Progress 100 'Restored. Reopening Shift Sync…'
        $completed = $true
    } else {
    Show-Progress 0 "Checking the files for version $($manifest.version)…"
    foreach ($change in $manifest.files) {
        $destination = Check-Path $change.path
        if ((Get-Hash $destination) -ne $change.before) {
            throw 'An installed file differs from the expected version. Use the full installer from GitHub.'
        }
        if ($change.after -and (Get-Hash (Join-Path (Join-Path $Stage 'files') $change.path)) -ne $change.after) {
            throw 'An update file failed verification.'
        }
    }
    foreach ($change in $manifest.files) {
        $destination = Check-Path $change.path
        $backup = Join-Path $backupRoot $change.path
        if ($change.before) {
            [IO.Directory]::CreateDirectory((Split-Path -Parent $backup)) | Out-Null
            [IO.File]::Copy($destination, $backup)
        }
    }
    $marker = "$journal.tmp"
    $stream = [IO.File]::Open($marker, [IO.FileMode]::Create, [IO.FileAccess]::Write)
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Stage)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
    [IO.File]::Move($marker, $journal)
    $clock.Restart()
    $processed = 0
    foreach ($change in $manifest.files) {
        $destination = Check-Path $change.path
        if ($change.after) {
            [IO.Directory]::CreateDirectory((Split-Path -Parent $destination)) | Out-Null
            $temporary = "$destination.shiftsync-update"
            try {
                [IO.File]::Copy((Join-Path (Join-Path $Stage 'files') $change.path), $temporary)
                if ([IO.File]::Exists($destination)) {
                    [IO.File]::Replace($temporary, $destination, [NullString]::Value)
                } else {
                    [IO.File]::Move($temporary, $destination)
                }
            } finally {
                if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
            }
        } else {
            [IO.File]::Delete($destination)
        }
        $processed++
        $fraction = $processed / $manifest.files.Count
        $percent = [int][Math]::Floor(100 * $fraction)
        $seconds = [Math]::Ceiling($clock.Elapsed.TotalSeconds * (1 - $fraction) / $fraction)
        Show-Progress $percent "$percent% installed · about $seconds seconds remaining"
    }
    [IO.File]::Delete($journal)
    Show-Progress 100 'Update complete. Reopening Shift Sync…'
    $completed = $true
    }
} catch {
    $failure = $_.Exception.Message
    $restoreFailed = $false
    if ($ownsMutex -and [IO.File]::Exists($journal)) {
        try { Restore-Backup $manifest.files }
        catch { $restoreFailed = $true }
    }
    if ($restoreFailed) {
        $failure += " Rollback was incomplete. Run the full installer. Backups are in $backupRoot."
        $canRestart = $false
    }
    [Windows.Forms.MessageBox]::Show($form, $failure, 'Shift Sync update could not finish') | Out-Null
} finally {
    $form.Dispose()
    if ($ownsMutex) { $mutex.ReleaseMutex() }
    if ($mutex) { $mutex.Dispose() }
}
if ($completed) {
    $revolution = Join-Path $Install 'Revolution/ShiftSync.WinUI.exe'
    if (Test-Path -LiteralPath $revolution -PathType Leaf) {
        try {
            $programs = [Environment]::GetFolderPath('Programs')
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut((Join-Path $programs 'Shift Sync Revolution (Beta).lnk'))
            $shortcut.TargetPath = $revolution
            $shortcut.WorkingDirectory = Split-Path -Parent $revolution
            $shortcut.Save()
        } catch {
            Write-Warning 'Could not create the Revolution shortcut. Open it from the Shift Sync tray menu.'
        }
    }
}
if ($canRestart) { Start-Process -FilePath (Join-Path $Install 'ShiftSyncDesktop.exe') }

if ($completed) {
    foreach ($name in @('files','backup')) {
        $dir = Join-Path $Stage $name
        if ([IO.Directory]::Exists($dir)) {
            try { [IO.Directory]::Delete($dir, $true) } catch [IO.IOException] {}
        }
    }
}
