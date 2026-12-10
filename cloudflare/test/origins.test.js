// The Workers' CORS rule against every site address the game knows (test/sites.json, also read by
// test/hosts.py for the page side): each site is let in by its own environment's Worker and by no other.
//   node --test test/origins.test.js        (no Worker needed; reads wrangler.jsonc)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { originAllowed } from '../origins.js';

const here = new URL('.', import.meta.url);
const jsonc = (text) => JSON.parse(text.replace(/("(?:[^"\\]|\\.)*")|\/\/[^\n]*|\/\*[\s\S]*?\*\//g, (m, str) => str || '').replace(/,(\s*[}\]])/g, '$1'));
const config = jsonc(readFileSync(new URL('../wrangler.jsonc', here), 'utf8'));
const lists = {
  staging: config.vars.ALLOWED_ORIGINS.split(','),
  production: config.env.production.vars.ALLOWED_ORIGINS.split(','),
  event: config.env.event.vars.ALLOWED_ORIGINS.split(','),
};
const { sites } = JSON.parse(readFileSync(new URL('sites.json', here), 'utf8'));

test('every site is let in by its own Worker only', () => {
  for (const [site, env] of Object.entries(sites))
    for (const [worker, list] of Object.entries(lists))
      assert.equal(originAllowed(site, list), worker === env, `${site} on the ${worker} Worker`);
});

test('only https, no port, no path, no look-alikes', () => {
  const list = lists.staging;
  for (const bad of [
    'http://abc.songla.pages.dev',
    'https://abc.songla.pages.dev:8443',
    'https://abc.songla.pages.dev/',
    'https://user@abc.songla.pages.dev',
    'https://-abc.songla.pages.dev',
    'https://ABC.songla.pages.dev',
    'https://.songla.pages.dev',
    'null',
    '',
  ])
    assert.equal(originAllowed(bad, list), false, bad);
  assert.equal(originAllowed('https://abc-123.songla.pages.dev', list), true);
});
