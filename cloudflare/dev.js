// Keep the local game and diagnostics on separate origins to exercise CORS.
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const assets = new Map([
  ['/', 'text/html'],
  ['/index.html', 'text/html'],
  ['/codegi.png', 'image/png'],
  ['/icon-192.png', 'image/png'],
  ['/icon-512.png', 'image/png'],
  ['/apple-touch-icon.png', 'image/png'],
  ['/manifest.webmanifest', 'application/manifest+json'],
  ['/previews.json', 'application/json'],
  ['/cloudflare/public/', 'text/html'],
  ['/cloudflare/public/check.js', 'text/javascript'],
]);
const server = createServer(async (req, res) => {
  const path = req.url.split('?')[0];
  if ((path === '/' || path === '/index.html') && !new URL(req.url, 'http://localhost').searchParams.has('cf')) {
    return res.writeHead(302, { Location: '/cloudflare/public/' }).end();
  }
  if (!assets.has(path)) return res.writeHead(404).end();
  try {
    const file = '..' + path + (path.endsWith('/') ? 'index.html' : '');
    const data = await readFile(file);
    res.writeHead(200, { 'Content-Type': assets.get(path), 'Cache-Control': 'no-store' }).end(data);
  } catch {
    res.writeHead(500).end();
  }
});
server.listen(8888, '127.0.0.1', () => {
  const cli = fileURLToPath(new URL('./node_modules/wrangler/bin/wrangler.js', import.meta.url));
  const wrangler = spawn(
    process.execPath,
    [cli, 'dev', '--local', '--ip', '127.0.0.1', '--port', '8787'],
    { stdio: 'inherit' },
  );
  console.log('Wait for Wrangler to be ready, then open http://127.0.0.1:8787/');
  for (const sig of ['SIGINT', 'SIGTERM']) process.once(sig, () => wrangler.kill(sig));
  wrangler.once('exit', (code) => {
    server.close();
    process.exitCode = code ?? 0;
  });
});
