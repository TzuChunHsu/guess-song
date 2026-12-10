from datetime import date, datetime
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tools import rank_snapshots as exporter


class RankSnapshotsTest(unittest.TestCase):
    def test_pagination_keeps_ties_and_excludes_late_scores(self):
        day = date(2026, 12, 9)
        cutoff = datetime(2026, 12, 10, 0, 15, tzinfo=exporter.TAIPEI)
        timestamp = int(cutoff.timestamp() * 1000)
        board = {f"dseed{i:06d}": {"k": 9000, "ts": timestamp - 1, "n": "秘密"} for i in range(211)}
        board["dbetter000"] = {"k": 9001, "ts": timestamp - 1}
        board["dlate00000"] = {"k": 9999, "ts": timestamp}
        board["dworse0000"] = {"k": 8000, "ts": timestamp - 1}
        requests = []

        def open_page(url, timeout):
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query["orderBy"], ['"k"'])
            self.assertEqual(query["limitToFirst"], ["100"])
            cursor = tuple(json.loads(f"[{query['startAfter'][0]}]")) if "startAfter" in query else (-1, "")
            requests.append(cursor)
            ordered = sorted((score["k"], player) for player, score in board.items())
            matching = [(key, board[key]) for k, key in ordered if (k, key) > cursor]
            # In production an exclusive cursor can return just 99 rows despite more matches.
            limit = 99 if 'startAfter' in query else 100
            return BytesIO(json.dumps(dict(reversed(matching[:limit])) or None).encode())

        with patch.object(exporter, "urlopen", open_page):
            result = exporter.snapshot("https://example.test", day, cutoff, "final")
        self.assertEqual(len(requests), 4)
        self.assertEqual(result["ranks"], [[9001, 1], [9000, 2], [8000, 213]])
        self.assertEqual(result["total"], 213)
        self.assertEqual(result["asOf"], timestamp)
        self.assertNotIn("dseed", json.dumps(result))

    def test_does_not_republish_unchanged_or_final_snapshots(self):
        first = datetime(2026, 12, 9, 20, 15, tzinfo=exporter.TAIPEI)
        second = datetime(2026, 12, 9, 23, 15, tzinfo=exporter.TAIPEI)
        with tempfile.TemporaryDirectory() as tmp, patch.object(exporter, "score_rows", return_value=[{"k": 5, "ts": 1}]) as read:
            output = Path(tmp)
            day = first.date()
            exporter.publish("https://example.test", day, first, "provisional", output)
            file = output / "20261209.json"
            original = file.read_bytes()
            exporter.publish("https://example.test", day, second, "provisional", output)
            self.assertEqual(original, file.read_bytes())
            exporter.publish("https://example.test", day, second, "final", output)
            self.assertEqual(json.loads(file.read_bytes())["status"], "final")
            exporter.publish("https://example.test", day, second, "final", output)
            self.assertEqual(read.call_count, 3)

    def test_taiwan_cutoff_is_fixed_when_the_runner_is_delayed(self):
        with patch.object(exporter, "publish") as publish, patch.object(exporter, "prune"):
            before = datetime(2026, 12, 10, 0, 14, tzinfo=exporter.TAIPEI)
            exporter.export("db", before, Path("rankings"))
            self.assertEqual([call.args[3] for call in publish.call_args_list], ["provisional"])
            publish.reset_mock()
            delayed = before.replace(hour=3)
            exporter.export("db", delayed, Path("rankings"))
            yesterday, today = [call.args for call in publish.call_args_list]
            self.assertEqual(yesterday[1:4], (date(2026, 12, 9), before.replace(minute=15), "final"))
            self.assertEqual(today[1:4], (date(2026, 12, 10), delayed, "provisional"))


class PruneTest(unittest.TestCase):
    def test_snapshots_older_than_seven_days_are_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            for day in ("20261202", "20261203", "20261209", "20261210", "notes"):
                (output / f"{day}.json").write_text("{}")
            exporter.prune(date(2026, 12, 10), output)
            self.assertEqual(sorted(p.stem for p in output.glob("*.json")), ["20261203", "20261209", "20261210", "notes"])
