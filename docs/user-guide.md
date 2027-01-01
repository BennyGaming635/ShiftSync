# User guide

## MyJob

Select **Open MyJob** in the Shift Sync window. Sign in at the McDonald's site in the pop-up, open **My Roster**, and select **Import this page**. Shift Sync reads dates, times and locations and checks the count against MyJob when available. The pop-up closes after a successful import. Scheduled pulls use the same session while Shift Sync stays open in the tray. Sign in again if MyJob requires it.

If your account offers a shift-only calendar subscription URL, paste it into the private roster feed setting. Shift Sync checks the feed or refreshes My Roster at your selected interval. If your sign-in expires, sign in again. The **Activity** page shows additions, moves, cancellations and the last successful sync for each destination. Enable Windows roster alerts in Settings. For a fallback, import a timed .ics file or CSV with `date,start,end` headers. Optional columns are `id,title,location,break_minutes,notes`.

## MyJob time punches

1. Open **Review → Open time punches** in Shift Sync.
2. In the MyJob pop-up, open **My Time Punches** and select the week.
3. Select **Import this page**. Import another week the same way. Background refresh can revisit the saved page while the MyJob session is active.

Matched punches supply clock-in, clock-out and recorded break duration to Pay and Excel. If MyJob supplies a break duration without its position, the estimate places the unpaid break in the middle of the worked interval. Use **Worked hours** to enter exact times. Manual edits take priority over imported punches. Review unmatched punches in the **Review** tab. Apple Calendar continues to use the published roster.

## New Zealand

Choose **New Zealand** in Setup Assistant or **Settings → Change country**. The NZ profile starts with Auckland time, the NZ MyJob portal, and a separate NZD Excel tracker. The Australian profile retains its own data and destination settings when you switch. Enter your workplace rates in the NZ workbook.

Select a local anniversary under **Settings → Local holiday areas** when applicable. Use **Weekend public holidays** to choose the date convention that applies to your schedule. The NZ calendar bundles published dates for 2026 and 2027. It does not use the Australian holiday refresh. A live NZ MyJob sign-in has yet to be verified.

[Employment New Zealand holiday dates](https://www.employment.govt.nz/leave-and-holidays/public-holidays/public-holidays-and-anniversary-dates) · [Employment New Zealand break guidance](https://www.employment.govt.nz/pay-and-hours/hours-and-breaks/rest-and-breaks)

## Apple Calendar

Create a dedicated **Work Shifts** calendar in iCloud. Use **Connect iCloud** to enter your Apple Account email and app-specific password. Shift Sync checks access before saving the sign-in. To remove it from this PC, use **Forget sign-in**. To revoke the password, use Apple Account settings.

When MyJob displays a complete roster week and its published shift count matches, Shift Sync can detect removals within that week. A confirmed cancellation is removed on the next calendar sync when Shift Sync can verify ownership. An unambiguous move keeps the same event. Ambiguous changes appear as an addition and a cancellation. Calendar feeds and imports require an explicit cancellation to remove an existing event. You can also download an .ics file for a one-time import.

Calendar events use the store as the location and include the roster notes and the line `synced by ShiftSync`. Consecutive shifts at the same store on the same day with a gap are marked as a combo shift on the roster and in each event. The gap is outside both paid segments.

Combo shift reminders show the start of the first segment and when to return after the gap. The default is 30 minutes before the first segment. Change the lead time or turn off reminders in Settings.

[Apple’s app-specific password instructions](https://support.apple.com/en-us/102654)

Shift Sync verifies the sign-in and checks for the exact calendar name before saving credentials. If iCloud signs in but the calendar is missing, create it in iCloud or update the name in Settings. A failed connection leaves any previous saved credentials in place.

## Weekly pay

For the Australian profile, the default work region is South Australia and the time zone is Australia/Adelaide. Shifts under 4 hours have no breaks. Shifts of 4 to under 5 hours get one paid 10-minute rest. Shifts of 5 to under 9 hours also get one unpaid meal. Shifts of 9 hours or more use either two paid rests and one unpaid meal or one paid rest and two unpaid meals. Meals default to 30 minutes and can be set to 30–60 minutes. Each rostered segment uses the table separately. Breaks without known timing are spaced within the shift, and **Edit** lets you enter the exact breaks. The **Pay** view shows ordinary hours, penalty categories, paid and unpaid breaks, and paid hours before Excel writes the estimate. Weekend and public holiday categories take precedence over late-night categories. Enter overtime in Excel. Tax, deductions and allowances use the workbook’s formulas and inputs.

### Australian public holidays

The bundled calendar covers published 2026 and 2027 dates for the six states, ACT, NT, Jervis Bay Territory, Norfolk Island, Christmas Island and the Cocos (Keeling) Islands, with selectable regional days. **Pay → Public holidays** shows the dates and local hours used by the estimate. **Settings → Work state or territory** controls the calendar. Selecting a local area applies its published days and any listed substitutions. Check that your workplace is within the declared locality before enabling it. Public-service-only days and bank-only days are excluded from the general workplace calendars. Island dates marked subject to change use the published provisional dates.

Only paid time within an active holiday window is counted in the public-holiday column. For example, South Australia’s New Year’s Eve begins at 19:00. Extra holidays may be entered in Settings as `YYYY-MM-DD` or `YYYY-MM-DD HH:MM-HH:MM`. A date-only entry leaves an existing official window in place. The app checks published Fair Work dates and NSW and Queensland regional lists daily. **Pay → Public holidays → Check for updates** runs the same check on demand. If a source is unavailable, saved dates stay in use. **Activity** flags changed dates in your area and shows any change to estimated public holiday minutes for your roster. Other regional and external-territory dates use the bundled snapshot.

[Fair Work 2026](https://www.fairwork.gov.au/employment-conditions/public-holidays/2026-public-holidays) · [Fair Work 2027](https://www.fairwork.gov.au/employment-conditions/public-holidays/2027-public-holidays) · [SafeWork SA](https://www.safework.sa.gov.au/resources/public-holidays)

[NSW local holidays](https://www.nsw.gov.au/about-nsw/public-holidays/local-public-holidays) · [NT public and regional holidays](https://nt.gov.au/nt-public-holidays) · [Queensland show holidays](https://www.qld.gov.au/recreation/travel/holidays/show) · [WorkSafe Tasmania](https://worksafe.tas.gov.au/topics/laws-and-compliance/public-holidays) · [Business Victoria](https://business.vic.gov.au/business-information/public-holidays/victorian-non-metropolitan-public-holidays-2026) · [Victorian Government Gazette](https://www.gazette.vic.gov.au/gazette/Gazettes2026/GG2026G024.pdf#page=33) · [Western Australia](https://www.wa.gov.au/service/employment/workplace-arrangements/public-holidays-western-australia)

[Jervis Bay Territory](https://www.infrastructure.gov.au/territories-regions-cities/territories/jervis_bay/community/bulletins/bulletins-2017/bulletin-2017-11) · [Norfolk Island 2026](https://www.nirc.gov.au/files/assets/public/v/1/your-council/documents/nirc-gazettes/2025/2025-07-11-gazette-no-26.pdf#page=3) · [Norfolk Island 2027](https://www.nirc.gov.au/files/assets/public/v/1/your-council/documents/nirc-gazettes/2026/2026-07-28-gazette-no-29.pdf) · [Christmas Island 2026](https://www.infrastructure.gov.au/sites/default/files/documents/community-bulletin-ci-public-holidays-2026.pdf) · [Cocos (Keeling) Islands 2026](https://www.infrastructure.gov.au/sites/default/files/documents/community-bulletin-cki-public-holidays-2026.pdf) · [Indian Ocean Territories 2027](https://www.infrastructure.gov.au/territories-regions/territories/indian-ocean-territories-christmas-island-and-cocos-keeling-islands/community-bulletins-updates-and-media-releases/indian-ocean-territories-community-bulletins-2026)

Close the Downloads workbook before writing. The app sends hours and shift counts to **Weekly pay**, and desktop Excel calculates the estimate using the workbook’s own rates. It updates blank weeks and weeks previously written by Shift Sync whose inputs still match its Notes marker. Manually edited and paid weeks are skipped. Weeks absent from the current roster keep their previous entries. The first successful update creates a backup beside the workbook.

Manual Calendar and Excel syncs show a preview before applying changes. If the plan changes before you confirm, refresh the preview. When a pay week ends, choose **Pay → Close pay week** to freeze its reviewed hours, workbook estimate, and any payslip entered in Shift Sync.


### Worked shifts

Use **Worked hours** on a past shift to enter the actual start, finish and paid or unpaid breaks. The Pay preview and Excel export use those edits. Apple Calendar and roster reminders continue to use the scheduled shift. Use **Clear worked edit** to clear a worked entry. Existing workbook weeks marked paid or manually maintained retain their protections.


Use **Settings → Store settings** to save its street address, time zone and regional holiday selections. Calendar locations use the saved address. Pay uses the store’s holiday windows when a jurisdiction is selected. Refresh the roster after changing a time zone so scheduled times are read again in that zone.


**Pay → Dollar breakdown** uses saved hourly rates for the relevant week, along with the workbook’s allowances and deductions. It shows category amounts and estimated gross and net pay before writing to Excel. Save rate changes in Excel before viewing the preview. Overtime rates remain available in the workbook for manual adjustments.


Use **Enter payslip** in Pay to record a weekly net payment and optional components. The comparison highlights differences in ordinary wages, penalty wages, allowances and deductions. Payslips stay encrypted on the PC and do not overwrite the workbook’s input cells.


When a scheduled MyJob fetch reaches a sign-in page, Shift Sync pauses that source and shows a Windows tray alert. Click the alert or choose **Sign in to MyJob** from the tray or roster page. After signing in, open **My Roster** and choose **Import this page** to resume background checks.


**Settings → App updates** shows the installed version, current release notes and an installer link when a newer release exists. From version 1.4.0, Shift Sync checks public GitHub Releases daily without a token. Open **View update** to see the release notes. When a matching incremental update is available, install it from the update sheet. Download progress and estimated time remaining appear before the Windows helper takes over and replaces the changed files. Use **Full installer** if the release has no update bundle for your installed version or the helper reports that installed files differ. If you saved a GitHub token in an older version, use **Remove old update token**. Version 1.3.0 and older need the full installer to upgrade to 1.4.0.


During setup, choose **Create simple workbook** to save a new tracker in Downloads. It has **Weekly pay** and **Rates** tabs. Enter your hourly rates in the Rates tab, then use Pay to preview and write the weekly hours. You can select the original workbook again in **Settings → Set up Excel**. Existing files are preserved. The simple template has weekly rows through 2030.


## Encrypted backups

In **Settings → Backup and restore**, enter a passphrase of at least 12 characters and download the backup. It contains both country profiles, work records, settings, and pay snapshots. Keep the passphrase separately. The app cannot recover it.

To restore, choose the backup file, enter its passphrase, and confirm replacement. The process pauses automatic Calendar and Excel writes. Apple sign-in, MyJob session cookies, private feed URLs, and Excel workbook files are excluded from the archive.
## SecureSync Beta

Open **Settings → SecureSync** and choose **Enable SecureSync**. Save the
recovery key somewhere private. On the second device, open the same screen,
choose **Connect to an existing vault**, then enter the key and confirm
replacement of that device's Shift Sync work data.

During normal use the desktop app checks for changes every five minutes while
it is running. You can check immediately with **Sync now**. If both devices
changed since their last sync, choose which copy to keep. Saving a local backup
first lets you retain both copies while deciding.

The encrypted snapshot includes roster and worked hours, breaks, holidays, pay
snapshots, and shared settings. MyJob and iCloud sign-ins, private roster feed
URLs, Excel workbook files, local sync history, and device-specific update
preferences remain on their devices. Download a passphrase-protected file from
**Backup and restore** if you prefer offline recovery.

A connected Windows device can reveal its recovery key. If you lose the key
and access to every connected device, Shift Sync cannot decrypt the online
snapshot for you. Disconnecting clears the connection on that device.
