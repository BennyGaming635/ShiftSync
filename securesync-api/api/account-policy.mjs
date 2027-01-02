import { createClerkClient } from '@clerk/backend';
import { get } from '@vercel/blob';

export const bindingPath = file => file.replace(/^v1\//, 'account-link/').replace(/\.vault$/, '.json');

export function accountConfig() {
  const { CLERK_SECRET_KEY: secret, CLERK_OAUTH_CLIENT_ID: clientId, CLERK_ISSUER: issuer,
          SECURESYNC_ACCOUNT_PORTAL: portal } = process.env;
  if (!secret || !clientId || !issuer || !portal) return null;
  try {
    for (const value of [issuer, portal]) {
      const url = new URL(value);
      if (url.protocol !== 'https:' || url.username || url.password || url.port ||
          url.pathname !== '/' || url.search || url.hash) return null;
    }
  } catch { return null; }
  return { secret, clientId, issuer: new URL(issuer).origin, portal: new URL(portal).origin };
}

export function rolloutStatus(now = Date.now(), env = process.env, configured = Boolean(accountConfig())) {
  if (!configured || env.SECURESYNC_ACCOUNT_LINK_ENABLED !== '1')
    return { required: false, deadline: null, daysRemaining: null };
  const value = env.SECURESYNC_ACCOUNT_REQUIRED_AFTER ?? '';
  const deadline = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value) ? Date.parse(value) : NaN;
  const valid = Number.isFinite(deadline) && new Date(deadline).toISOString().replace('.000Z', 'Z') === value;
  return {
    required: env.SECURESYNC_REQUIRE_ACCOUNT === '1' || (valid && now >= deadline),
    deadline: valid ? value : null,
    daysRemaining: valid ? Math.max(0, Math.min(7, Math.ceil((deadline - now) / 86400000))) : null,
  };
}

export function enforcementEnabled() {
  return rolloutStatus().required;
}

export async function nativeAccount(token) {
  const config = accountConfig();
  if (!config || !/^oat_[A-Za-z0-9_-]{8,4096}$/.test(token ?? '')) return null;
  const clerk = createClerkClient({ secretKey: config.secret });
  const request = new Request('https://shiftsync-securesync.vercel.app/api/vault', {
    headers: { Authorization: 'Bearer ' + token }
  });
  const state = await clerk.authenticateRequest(request, { acceptsToken: 'oauth_token' });
  const auth = state.toAuth();
  return auth?.clientId === config.clientId && /^user_[A-Za-z0-9]+$/.test(auth.userId ?? '') ? auth.userId : null;
}

export async function linkedOwner(file, storage = { get }) {
  const binding = await storage.get(bindingPath(file), { access: 'private', useCache: false });
  if (!binding?.stream) return null;
  const value = await new Response(binding.stream).json();
  return typeof value.owner === 'string' ? value.owner : null;
}
