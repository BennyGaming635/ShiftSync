async function showAccountDeadline() {
  try {
    const response = await fetch('/api/health', { cache: 'no-store' });
    if (!response.ok) return;
    const { accountDeadline, accountRequired } = await response.json();
    const cutoff = new Date(accountDeadline ?? '');
    if (!Number.isFinite(cutoff.getTime())) return;
    const date = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short' }).format(cutoff);
    const notice = document.querySelector('#account-deadline');
    notice.textContent = accountRequired ? 'A Shift Sync account is now required for SecureSync.' :
      'SecureSync will require a Shift Sync account from ' + date + '. You can upgrade now in the app.';
    notice.hidden = false;
  } catch {
    // The account links still work if status is temporarily unavailable.
  }
}
showAccountDeadline();
