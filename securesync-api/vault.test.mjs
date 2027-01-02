import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { once } from 'node:events';
import test from 'node:test';
import { BlobPreconditionFailedError } from '@vercel/blob';
import { createHandler, vaultPath } from './api/vault.mjs';

test('encrypted vaults enforce credential isolation and conditional writes', async () => {
  const items = new Map();
  let revision = 0;
  const storage = {
    async get(path, options) {
      assert.equal(options.access, 'private');
      const object = items.get(path);
      if (!object) return null;
      if (options.ifNoneMatch === object.etag) return { statusCode: 304, blob: object };
      return { statusCode: 200, blob: { ...object, size: 0 },
        stream: new ReadableStream({ start(controller) { controller.enqueue(object.data); controller.close(); } }) };
    },
    async put(path, data, options) {
      assert.equal(options.access, 'private');
      const existing = items.get(path);
      if (options.ifMatch ? options.ifMatch !== existing?.etag : existing)
        throw new BlobPreconditionFailedError();
      const object = { data, size: data.length, etag: `"${++revision}"` };
      items.set(path, object);
      return object;
    }
  };
  const server = createServer(createHandler(storage)).listen(0,'127.0.0.1');
  await once(server,'listening');
  const url = `http://127.0.0.1:${server.address().port}/api/vault`;
  const headers = { Authorization: 'Bearer ' + 'A'.repeat(43) };
  const body = Buffer.concat([Buffer.from('ShiftSyncVault\x01'),Buffer.alloc(32)]);
  try {
    assert.equal((await fetch(url)).status, 401);
    const send = condition => fetch(url,{ method:'PUT',
      headers:{...headers,'Content-Type':'application/octet-stream',...condition}, body });
    assert.equal((await send({})).status, 428);
    const created = await send({ 'If-None-Match':'*' });
    assert.equal(created.status,204);
    assert.equal((await send({ 'If-None-Match':'*' })).status,412);
    const result = await fetch(url,{headers});
    assert.deepEqual(Buffer.from(await result.arrayBuffer()), body);
    assert.equal((await fetch(url,{headers:{...headers,'If-None-Match':created.headers.get('etag')}})).status,304);
    assert.equal((await send({ 'If-Match':'"stale"' })).status,412);
    assert.equal((await send({ 'If-Match':created.headers.get('etag') })).status,204);
    assert.equal((await fetch(url,{headers:{Authorization:'Bearer '+'B'.repeat(43)}})).status,404);
    assert.ok(!vaultPath(headers.Authorization).includes('A'.repeat(43)));
  } finally {
    server.close();
  }
});

test('account enforcement permits legacy access during rollout and restricts linked vaults after cutover', async () => {
  const credential = 'A'.repeat(43);
  const path = vaultPath('Bearer ' + credential);
  const binding = path.replace(/^v1\//, 'account-link/').replace(/\.vault$/, '.json');
  const body = Buffer.concat([Buffer.from('ShiftSyncVault\x01'), Buffer.alloc(32)]);
  const blobs = new Map([[path, body]]);
  const storage = {
    async get(name) {
      const content = blobs.get(name);
      return content ? { blob: { etag: '"revision"' }, stream: new Response(content).body } : null;
    },
    async put(name, content) { blobs.set(name, content); return { etag: '"created"' }; }
  };
  let enforcing = false;
  const handler = createHandler(storage, {
    required: () => enforcing, identify: async token => ({ first: 'user_first', second: 'user_second' })[token]
  });
  const server = createServer(handler).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const url = `http://127.0.0.1:${server.address().port}/api/vault`;
  const headers = { Authorization: 'Bearer ' + credential };
  try {
    assert.equal((await fetch(url, { headers })).status, 200);
    enforcing = true;
    assert.equal((await fetch(url, { headers })).status, 428);
    assert.equal((await fetch(url, { method: 'PUT', headers: { ...headers, 'x-shiftsync-account': 'first',
      'If-None-Match': '*', 'Content-Type': 'application/octet-stream' }, body })).status, 428);
    blobs.set(binding, JSON.stringify({ owner: 'user_first' }));
    assert.equal((await fetch(url, { headers })).status, 403);
    assert.equal((await fetch(url, { headers: { ...headers, 'x-shiftsync-account': 'second' } })).status, 403);
    assert.equal((await fetch(url, { headers: { ...headers, 'x-shiftsync-account': 'first' } })).status, 200);
  } finally { server.close(); }
});

test('the rollout counts down and starts enforcement at the exact UTC deadline', async () => {
  const { rolloutStatus } = await import('./api/account-policy.mjs');
  const deadline = '2027-01-09T11:00:00Z';
  const env = { SECURESYNC_ACCOUNT_LINK_ENABLED: '1', SECURESYNC_ACCOUNT_REQUIRED_AFTER: deadline };
  const end = Date.parse(deadline);
  assert.deepEqual(rolloutStatus(end - 7 * 86400000, env, true),
    { required: false, deadline, daysRemaining: 7 });
  assert.deepEqual(rolloutStatus(end - 1, env, true), { required: false, deadline, daysRemaining: 1 });
  assert.deepEqual(rolloutStatus(end, env, true), { required: true, deadline, daysRemaining: 0 });
  assert.equal(rolloutStatus(end + 1, env, false).required, false);
  assert.equal(rolloutStatus(end + 1, { ...env, SECURESYNC_ACCOUNT_REQUIRED_AFTER: '2027-02-30T11:00:00Z' }, true).required, false);
});
