import { createHash } from 'node:crypto';
import { bindingPath, enforcementEnabled, linkedOwner, nativeAccount } from './account-policy.mjs';
import { get, put, BlobPreconditionFailedError } from '@vercel/blob';

export const maxSnapshot = 3 * 1024 * 1024;
const header = Buffer.from('ShiftSyncVault\x01');
const revision = /^"[^"\r\n]{1,128}"$/;

export function vaultPath(authorization) {
  const bearer = typeof authorization === 'string' && /^Bearer ([A-Za-z0-9_-]{43})$/.exec(authorization);
  if (!bearer) return null;
  return 'v1/' + createHash('sha256').update(bearer[1]).digest('hex') + '.vault';
}

export function requestCondition(headers) {
  const match = headers['if-match'];
  const absent = headers['if-none-match'];
  if (absent === '*' && !match) return { allowOverwrite: false };
  if (!absent && typeof match === 'string' && revision.test(match))
    return { ifMatch: match, allowOverwrite: true };
  return null;
}

function reply(response, code, error) {
  response.statusCode = code;
  if (error) {
    response.setHeader('Content-Type', 'application/json');
    response.end(JSON.stringify({ error }));
  } else response.end();
}

async function readUpload(request) {
  if (request.headers['content-type'] !== 'application/octet-stream') return null;
  const length = Number(request.headers['content-length']);
  if (!Number.isSafeInteger(length) || length > maxSnapshot || length < header.length + 28) return null;
  const chunks = [];
  let count = 0;
  for await (const chunk of request) {
    count += chunk.length;
    if (count > length) return null;
    chunks.push(chunk);
  }
  if (count !== length) return null;
  const content = Buffer.concat(chunks);
  return content.subarray(0, header.length).equals(header) ? content : null;
}

export function createHandler(storage = { get, put }, policy = {}) {
  const required = policy.required ?? enforcementEnabled;
  const identify = policy.identify ?? nativeAccount;
  return async function handleVault(request, response) {
    response.setHeader('Cache-Control', 'private, no-store');
    response.setHeader('X-Content-Type-Options', 'nosniff');
    if (request.method !== 'GET' && request.method !== 'PUT') {
      response.setHeader('Allow', 'GET, PUT');
      return reply(response, 405);
    }
    const file = vaultPath(request.headers.authorization);
    if (!file) return reply(response, 401, 'A vault access credential is required.');
    try {
      if (required()) {
        const owner = await linkedOwner(file, storage);
        const account = await identify(request.headers['x-shiftsync-account']);
        if (owner && owner !== account)
          return reply(response, 403, 'Sign in to the account linked to this vault.');
        if (!owner) {
          const creating = request.method === 'PUT' && requestCondition(request.headers)?.allowOverwrite === false;
          if (!account || !creating)
            return reply(response, 428, 'Upgrade SecureSync and link your recovery key to your account.');
          const existing = await storage.get(file, { access: 'private', useCache: false });
          if (existing) {
            await existing.stream?.cancel();
            return reply(response, 428, 'Link this existing vault before continuing.');
          }
          const content = await readUpload(request);
          if (!content) return reply(response, 400, 'Invalid encrypted snapshot.');
          await storage.put(bindingPath(file), JSON.stringify({ owner: account }), {
            access: 'private', addRandomSuffix: false, allowOverwrite: false, contentType: 'application/json'
          });
          const saved = await storage.put(file, content, { access: 'private', addRandomSuffix: false,
            contentType: 'application/octet-stream', allowOverwrite: false });
          response.setHeader('ETag', saved.etag);
          return reply(response, 204);
        }
      }
      if (request.method === 'GET') {
        const previous = request.headers['if-none-match'];
        const blob = await storage.get(file, { access: 'private', useCache: false, headers: { 'Accept-Encoding': 'identity' },
          ...(typeof previous === 'string' && revision.test(previous) ? { ifNoneMatch: previous } : {}) });
        if (!blob) return reply(response, 404);
        response.setHeader('ETag', blob.blob.etag);
        if (blob.statusCode === 304) return reply(response, 304);
        const chunks = [];
        let size = 0;
        for await (const chunk of blob.stream) {
          size += chunk.length;
          if (size > maxSnapshot) return reply(response, 502, 'Vault size exceeds its limit.');
          chunks.push(chunk);
        }
        if (size < header.length + 28) return reply(response, 502, 'Vault contents are incomplete.');
        response.setHeader('Content-Type', 'application/octet-stream');
        response.setHeader('Content-Length', size);
        response.end(Buffer.concat(chunks, size));
        return;
      }
      const condition = requestCondition(request.headers);
      if (!condition) return reply(response, 428, 'A snapshot revision is required.');
      const content = await readUpload(request);
      if (!content) return reply(response, 400, 'Invalid encrypted snapshot.');
      const saved = await storage.put(file, content, { access: 'private', addRandomSuffix: false,
        contentType: 'application/octet-stream', ...condition });
      response.setHeader('ETag', saved.etag);
      return reply(response, 204);
    } catch (error) {
      if (response.headersSent) return response.destroy();
      if (error instanceof BlobPreconditionFailedError ||
          (error instanceof Error && /already exists/i.test(error.message)))
        return reply(response, 412, 'The snapshot revision changed.');
      return reply(response, 503, 'SecureSync storage is unavailable.');
    }
  };
}

export default createHandler();
