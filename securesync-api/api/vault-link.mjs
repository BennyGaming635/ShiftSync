import { verifyToken } from '@clerk/backend';
import { get, put, BlobPreconditionFailedError } from '@vercel/blob';
import { vaultPath } from './vault.mjs';
import { bindingPath, nativeAccount } from './account-policy.mjs';

const site = 'https://shiftsync-securesync.vercel.app';
const privateBlob = { access: 'private', useCache: false };

async function account(token) {
  const { CLERK_SECRET_KEY, CLERK_ISSUER } = process.env;
  if (!CLERK_SECRET_KEY || !CLERK_ISSUER) return null;
  const session = await verifyToken(token, { secretKey: CLERK_SECRET_KEY, authorizedParties: [site] });
  if (session.iss !== CLERK_ISSUER || session.azp !== site || session.sts === 'pending' ||
      !/^sess_[A-Za-z0-9]+$/.test(session.sid ?? '') || !/^user_[A-Za-z0-9]+$/.test(session.sub ?? ''))
    return null;
  return session.sub;
}

function reply(response, status) {
  response.statusCode = status;
  response.end();
}

export function createLinkHandler({
  authenticate = account, authenticateNative = nativeAccount, storage = { get, put },
  enabled = () => process.env.SECURESYNC_ACCOUNT_LINK_ENABLED === '1'
} = {}) {
  return async (request, response) => {
    response.setHeader('Cache-Control', 'private, no-store');
    if (!enabled()) return reply(response, 404);
    if (request.method !== 'POST') {
      response.setHeader('Allow', 'POST');
      return reply(response, 405);
    }
    const browser = request.headers.origin === site;
    if (request.headers.origin && !browser) return reply(response, 403);
    const token = /^Bearer ([A-Za-z0-9_.-]{1,8192})$/.exec(request.headers.authorization ?? '')?.[1];
    const file = vaultPath('Bearer ' + request.headers['x-shiftsync-vault-credential']);
    if (!token || !file) return reply(response, 401);
    let owner;
    try { owner = await (browser ? authenticate : authenticateNative)(token); } catch { return reply(response, 401); }
    if (!owner) return reply(response, 401);
    const binding = bindingPath(file);
    try {
      const vault = await storage.get(file, privateBlob);
      if (!vault) return reply(response, 404);
      await vault.stream?.cancel();
      try {
        await storage.put(binding, JSON.stringify({ owner }), {
          access: 'private', addRandomSuffix: false, allowOverwrite: false, contentType: 'application/json'
        });
      } catch (error) {
        if (!(error instanceof BlobPreconditionFailedError) &&
            !(error instanceof Error && /already exists/i.test(error.message))) throw error;
        const attached = await storage.get(binding, privateBlob);
        if (!attached?.stream) return reply(response, 503);
        const record = await new Response(attached.stream).json();
        if (record.owner !== owner) return reply(response, 409);
      }
      return reply(response, 204);
    } catch {
      return reply(response, 503);
    }
  };
}

export default createLinkHandler();
