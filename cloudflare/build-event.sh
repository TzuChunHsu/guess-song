#!/bin/sh
# Builds the event site (Pages project songla-event, output folder dist-event) from the same files as the
# production site: the game page knows from its own address (songla-event.pages.dev) that it talks to the
# guess-song-event Worker, so nothing is changed or injected. Only the public files are copied: no tests,
# tools, backups, Worker code or rank snapshots.
#   Pages build command: sh cloudflare/build-event.sh      Build output directory: dist-event
set -eu
cd "$(dirname "$0")/.."
rm -rf dist-event
mkdir -p dist-event
for f in index.html previews.json manifest.webmanifest og.png codegi.png apple-touch-icon.png icon-192.png icon-512.png; do
  cp "$f" dist-event/
done
cp -R brand dist-event/brand
grep -q "songla-event.pages.dev" dist-event/index.html || { echo "index.html has no event backend" >&2; exit 1; }
echo "dist-event: $(ls dist-event | tr '\n' ' ')"
