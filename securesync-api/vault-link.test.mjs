import assert from 'node:assert/strict';
import test from 'node:test';
import { createLinkHandler } from './api/vault-link.mjs';

test('vault linking requires the feature flag, an authenticated user, and access to an existing vault', async () => {
  const bindings = new Map();
  let user = 'user_first';
  let enabled = false;
  const storage = {
    async get(file) {
      if (file.startsWith('v1/')) return { stream: new ReadableStream() };
      return bindings.has(file) ? { stream: new Response(bindings.get(file)).body } : null;
    },
    async put(file, value, options) {
      assert.equal(options.allowOverwrite, false);
      if (bindings.has(file)) throw new Error('already exists');
      bindings.set(file, value);
    }
  };
  const handler = createLinkHandler({ enabled: () => enabled, storage, authenticate: async () => user });
  const request = { method: 'POST', headers: {
    origin: 'https://shiftsync-securesync.vercel.app', authorization: 'Bearer test.token',
    'x-shiftsync-vault-credential': 'A'.repeat(43),
  }};
  async function send(overrides = {}) {
    const reply = { setHeader() {}, end() {} };
    await handler({ ...request, ...overrides }, reply);
    return reply.statusCode;
  }
  assert.equal(await send(), 404);
  enabled = true;
  assert.equal(await send({ headers: { ...request.headers, origin: 'https://other.example' } }), 403);
  user = null;
  assert.equal(await send(), 401);
  user = 'user_first';
  assert.equal(await send(), 204);
  assert.equal(await send(), 204);
  user = 'user_second';
  assert.equal(await send(), 409);
  assert.equal(bindings.size, 1);
  assert.deepEqual([...bindings.values()].map(JSON.parse), [{ owner: 'user_first' }]);
});
