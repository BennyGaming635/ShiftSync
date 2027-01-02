import { accountConfig, enforcementEnabled } from './account-policy.mjs';

export default function health(_request, response) {
  response.setHeader('Cache-Control', 'no-store');
  response.setHeader('Content-Type', 'application/json');
  const ready = Boolean(process.env.BLOB_READ_WRITE_TOKEN);
  response.statusCode = ready ? 200 : 503;
  const config = accountConfig();
  const account = config && process.env.SECURESYNC_ACCOUNT_LINK_ENABLED === '1'
    ? { issuer: config.issuer, portal: config.portal, clientId: config.clientId } : null;
  response.end(JSON.stringify({ service: 'SecureSync', version: 1, ready,
    accountRequired: Boolean(account) && enforcementEnabled(), account }));
}
