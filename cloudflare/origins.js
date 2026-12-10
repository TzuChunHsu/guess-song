/* Which sites may call a Worker from a browser. ALLOWED_ORIGINS (wrangler.jsonc, one list per
   environment) holds exact origins ("https://songla.pages.dev") and Pages-project patterns
   ("https://*.songla.pages.dev": any branch or deployment address of that one project, one label deep,
   never the project's own address). Only https, no port, no path; anything else is refused.
   The game picks its backend with the same rule (src/battle.js), so a page and its Worker agree. */
const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
export const originList = (env) =>
  String(env?.ALLOWED_ORIGINS || env?.PAGES_ORIGIN || '')
    .split(',')
    .map((o) => o.trim())
    .filter(Boolean);
export function originAllowed(origin, list) {
  let u;
  try {
    u = new URL(origin);
  } catch {
    return false;
  }
  if (u.protocol !== 'https:' || u.port || u.username || u.password || u.origin !== origin) return false;
  const host = u.hostname;
  return list.some((rule) => {
    const m = /^https:\/\/\*\.([a-z0-9.-]+)$/.exec(rule);
    if (!m) return rule === origin;
    if (!host.endsWith('.' + m[1])) return false;
    return LABEL.test(host.slice(0, -m[1].length - 1)); // exactly one label in front of the project
  });
}
