import { accountConfig, rolloutStatus } from './account-policy.mjs';

export default function health(_request, response) {
  response.setHeader('Cache-Control', 'no-store');
  response.setHeader('Content-Type', 'application/json');
  const ready = Boolean(process.env.BLOB_READ_WRITE_TOKEN);
  response.statusCode = ready ? 200 : 503;
  const config = accountConfig();
  const account = config && process.env.SECURESYNC_ACCOUNT_LINK_ENABLED === '1'
    ? { issuer: config.issuer, portal: config.portal, clientId: config.clientId } : null;
  const rollout = rolloutStatus(Date.now(), process.env, Boolean(account));
  response.end(JSON.stringify({ service: 'SecureSync', version: 1, ready,
    accountRequired: rollout.required, account, accountDeadline: rollout.deadline,
    accountDaysRemaining: rollout.daysRemaining }));
}
