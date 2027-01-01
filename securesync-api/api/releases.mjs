const repo = 'BennyGaming635/ShiftSync';
const api = 'https://api.github.com/repos/' + repo + '/releases';
const project = 'https://github.com/' + repo;
const headers = { Accept: 'application/vnd.github+json', 'User-Agent': 'ShiftSync release tracker' };

export function summarizeReleases(latest, history) {
  const releases = new Map();
  for (const row of [latest, ...history]) {
    const tag = row?.tag_name;
    if (!/^v\d+\.\d+\.\d+(?:-beta\.\d+)?$/.test(tag || '') || row.draft ||
        !Number.isFinite(Date.parse(row.published_at))) continue;
    const beta = tag.includes('-beta.');
    if (Boolean(row.prerelease) !== beta) continue;
    const installer = project + '/releases/download/' + tag + '/ShiftSync-Setup.exe';
    releases.set(tag, {
      version: tag,
      channel: beta ? 'beta' : 'reg',
      published: row.published_at,
      notes: project + '/releases/tag/' + tag,
      installer: row.assets?.some(asset => asset.name === 'ShiftSync-Setup.exe' &&
        asset.state === 'uploaded' && asset.browser_download_url === installer) ? installer : null
    });
  }
  return [...releases.values()].sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
}

async function github(url) {
  const response = await fetch(url, { headers, signal: AbortSignal.timeout(6500) });
  if (!response.ok) throw new Error('GitHub release feed unavailable');
  return response.json();
}

export default async function releases(request, response) {
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.setHeader('X-Content-Type-Options', 'nosniff');
  if (request.method !== 'GET') {
    response.setHeader('Allow', 'GET');
    response.statusCode = 405;
    return response.end(JSON.stringify({ error: 'Use GET.' }));
  }
  try {
    const [latest, history] = await Promise.all([github(api + '/latest'), github(api + '?per_page=30')]);
    if (!Array.isArray(history)) throw new Error('Unexpected GitHub response');
    const items = summarizeReleases(latest, history);
    response.setHeader('Cache-Control', 'public, max-age=60, s-maxage=600, stale-while-revalidate=900');
    return response.end(JSON.stringify({ releases: items }));
  } catch {
    response.statusCode = 503;
    response.setHeader('Cache-Control', 'no-store');
    return response.end(JSON.stringify({ error: 'GitHub releases are temporarily unavailable.' }));
  }
}
