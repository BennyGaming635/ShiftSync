import assert from 'node:assert/strict';
import test from 'node:test';
import { summarizeReleases } from './api/releases.mjs';

test('release tracker separates channels, drops drafts, and verifies installer links', () => {
  const regular = { tag_name:'v1.6.2', published_at:'2027-01-01T12:00:00Z', assets:[
    { name:'ShiftSync-Setup.exe',state:'uploaded',
      browser_download_url:'https://github.com/BennyGaming635/ShiftSync/releases/download/v1.6.2/ShiftSync-Setup.exe' }
  ] };
  const beta = { tag_name:'v1.6.3-beta.202701010214',prerelease:true,published_at:'2027-01-01T13:00:00Z',assets:[
    { name:'ShiftSync-Setup.exe',state:'uploaded',browser_download_url:'https://example.test/somefile.exe' }
  ] };
  const rows = summarizeReleases(regular, [regular,beta,{ ...beta,tag_name:'v1.6.3-beta.123',draft:true }]);
  assert.deepEqual(rows.map(row => row.channel), ['beta','reg']);
  assert.equal(rows[0].installer,null);
  assert.ok(rows[1].installer.endsWith('v1.6.2/ShiftSync-Setup.exe'));
});
