# Shift Sync

A local Windows app for bringing McDonald’s MyJob rosters and time punches into Apple Calendar and an Excel pay tracker. Shift Sync is an independent project.

[Download the Windows installer](https://github.com/BennyGaming635/ShiftSync/releases/latest/download/ShiftSync-Setup.exe) · [Release notes](https://github.com/BennyGaming635/ShiftSync/releases) · [User guide](docs/user-guide.md)

## Quick setup

1. Run **ShiftSync-Setup.exe** on a 64-bit Windows PC. The installer runs for your Windows user and may download Microsoft WebView2. The installer is unsigned. Windows may show a publisher warning.
2. Open **Shift Sync** and choose **Australia** or **New Zealand** in Setup Assistant. To revisit these choices, use **Settings → Run setup again**.
3. Choose **Open MyJob** and sign in inside the app’s pop-up. Open **My Roster** and select **Import this page**. For worked times, open **My Time Punches**, choose the week, then select **Import this page** again.
4. To estimate pay, choose **Create simple workbook** in setup. Open the workbook in desktop Excel, enter your rates on **Rates**, then save and close it. Review the estimate in **Pay** before the first Excel sync.
5. For calendar sync, create a dedicated iCloud calendar named **Work Shifts** in Australia or **Work Shifts NZ** in New Zealand. Use **Connect Apple Calendar** with an app-specific password, then review which destinations should sync automatically. [Apple’s app-specific password instructions](https://support.apple.com/en-us/102654)

You can skip Excel and iCloud during setup. The roster still works locally, and you can download an ICS file for manual calendar import.

## Everyday use

- **Today** shows the next shift, directions, this week’s pay estimate, and sync issues.
- **Roster** aligns scheduled and worked times in a week timeline. Open a shift to review breaks, notes, and estimated wages.
- **Review** puts unmatched punches, missing worked times, roster alerts, and failed syncs together.
- **Pay** previews hours, penalties, breaks and dollar estimates using your workbook’s saved inputs. Close a finished week to save its hours, estimate, and payslip comparison.
- **Activity** shows roster changes and successful sync times. Close the window to keep Shift Sync running in the tray. Use the tray menu to enable **Start with Windows** or quit.

## Data and source

Shift Sync stores roster history, settings and saved sign-ins locally under your Windows account using Windows DPAPI. Calendar sync sends event data to iCloud when enabled. Workbook files are stored separately in Downloads. **Settings → Backup and restore** creates a passphrase-protected portable backup of work history and settings. If you report a bug, redact names, employee identifiers, sign-in details and private feed URLs.

[Build and test from source](docs/development.md)
