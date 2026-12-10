#!/usr/bin/env python3
"""Publish the daily ranking as static JSON using bounded Firebase REST queries."""

from collections import Counter
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
TAIPEI = timezone(timedelta(hours=8))
FINAL_TIME = time(0, 15)
PAGE_SIZE = 100
KEEP_DAYS = 7  # the game only shows today's rank; snapshots older than this are removed


def firebase_url():
    source = (ROOT / "src/battle.js").read_text(encoding="utf-8")
    return re.search(r"^const FB_DEFAULT = '([^']+)';", source, re.MULTILINE).group(1)


def score_rows(database, day):
    endpoint = f"{database}/daily/{day:%Y%m%d}.json"
    params = {"orderBy": '"k"', "limitToFirst": PAGE_SIZE}
    cursor = None
    while True:
        if cursor is not None:
            # Firebase orders ties by child key, so the cursor must include both values.
            params["startAfter"] = f"{json.dumps(cursor[0])},{json.dumps(cursor[1])}"
        with urlopen(f"{endpoint}?{urlencode(params)}", timeout=30) as response:
            page = json.load(response)
        # Firebase can return a short page at a score tie even when more rows remain.
        if not page:
            return
        rows = sorted(page.items(), key=lambda row: (row[1]["k"], row[0]))
        for player, score in rows:
            position = (score["k"], player)
            if cursor is not None and position <= cursor:
                raise ValueError("Firebase did not advance the ranking cursor")
            cursor = position
            yield score


def snapshot(database, day, cutoff, status):
    timestamp = int(cutoff.timestamp() * 1000)
    counts = Counter(score["k"] for score in score_rows(database, day) if score["ts"] < timestamp)
    total = 0
    ranks = []
    for score, count in sorted(counts.items(), reverse=True):
        ranks.append([score, total + 1])
        total += count
    return {"date": day.isoformat(), "source": database, "status": status, "asOf": timestamp,
            "total": total, "ranks": ranks}


def publish(database, day, cutoff, status, output):
    path = output / f"{day:%Y%m%d}.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if previous.get("source") == database and previous.get("status") == "final":
        return
    current = snapshot(database, day, cutoff, status)
    if not previous and status == "provisional" and not current["total"]:
        return
    if all(value == previous.get(key) for key, value in current.items() if key != "asOf"):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{day} {status}: {current['total']} scores, {len(current['ranks'])} distinct ranks")


def prune(today, output):
    oldest = (today - timedelta(days=KEEP_DAYS)).strftime("%Y%m%d")
    for path in sorted(output.glob("*.json")) if output.is_dir() else []:
        if re.fullmatch(r"20\d{6}", path.stem) and path.stem < oldest:
            path.unlink()
            print(f"{path.stem}: older than {KEEP_DAYS} days, removed")


def export(database, now, output):
    local = now.astimezone(TAIPEI)
    today = local.date()
    prune(today, output)
    cutoff = datetime.combine(today, FINAL_TIME, TAIPEI)
    if local >= cutoff:
        publish(database, today - timedelta(days=1), cutoff, "final", output)
    publish(database, today, local, "provisional", output)


if __name__ == "__main__":
    export(firebase_url(), datetime.now(TAIPEI), ROOT / "rankings")
