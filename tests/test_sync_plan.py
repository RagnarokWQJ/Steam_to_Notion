"""Deterministic, offline Notion request measurements for real sync plans."""

import os
import unittest
from random import Random
from unittest.mock import patch
from uuid import UUID

import main as m
import sync_plan as sp
from test_sync import PowerLoss, Database, game, stamp


def make_sample(config, rng, kind, count):
    steam = []
    existing = {}
    for i in range(count):
        app_id = rng.randint(100000, 90000000)
        item = game(app_id, rng.randint(1, 5000))
        item.name = "Game " + rng.randbytes(10).hex() + " steam"
        item.store_url = f"https://store.steampowered.com/app/{app_id}/"
        item.icon_image_url = m.build_icon_image_url(app_id, rng.randbytes(20).hex())
        item.header_image_url = m.build_fallback_header_image_url(app_id)
        if kind == "update":
            props = m.build_game_properties(item, True, 0)
            page_id = str(UUID(int=rng.getrandbits(128)))
            existing[app_id] = m.parse_notion_game_page({"id": page_id, "properties": props})
            item.total_playtime_minutes += rng.randint(1, 240)
            item.header_image_url = None  # Already present in Notion.
        if kind == "mixed":
            item.name = f'游戏 {i}, "冒険" 🎮 ' + rng.randbytes(5).hex()
            total = rng.randint(0, 150)
            item.achievement_info = m.AchievementInfo(total, rng.randint(0, total))
            item.header_image_url = (f"https://assets.example.org/store/{app_id}/"
                                     f"{rng.randbytes(12).hex()}/header.jpg?t={rng.randint(10**9, 2*10**9)}")
        steam.append(item)

    state = m.SyncLogState()
    if kind in ("new", "update"):
        state = m.SyncLogState(1, stamp("2026-12-31T05:20"))
    with patch.object(m, "ensure_header_image_url", lambda *args: None):
        return m.make_plan(config, state, stamp("2027-01-01T05:20"), existing, steam)


def samples(config):
    # Keep the first six samples in order to reproduce the previous measurements.
    rng = Random(0)
    for kind, count in (("new", 5), ("new", 100), ("initial", 1000), ("initial", 3000),
                        ("initial", 5000), ("initial", 6000), ("initial", 100), ("update", 100),
                        ("update", 1000), ("mixed", 3000), ("initial", 8000)):
        yield kind, count, make_sample(config, rng, kind, count)


def contents(blocks):
    return "".join(part["text"]["content"] for block in blocks for part in block["code"]["rich_text"])


def sizes(config, plan):
    # Measure both encodings independently of the automatic selection.
    body = {
        "parent": {"type": "data_source_id", "data_source_id": config.notion_sync_log_data_source_id},
        "properties": m.log_properties(plan, "Running"),
    }
    text = sp.serialize(plan)
    lengths = []
    for encoding in ("plain", "zlib+base64"):
        body["children"] = sp.plan_blocks(plan, text, encoding)
        lengths.append(len(m.requests.Request("POST", "https://api.notion.com/v1/pages", json=body).prepare().body))
    return lengths


def prepare(config, plan):
    return sp.prepare_request(plan, config.notion_sync_log_data_source_id, m.log_properties(plan, "Running"))


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.cfg = Database().cfg
        self.enterContext(patch.dict(os.environ, {"SYNC_EXPECTED_DATE": ""}))
        self.enterContext(patch.object(m.requests.sessions.Session, "send",
                                      side_effect=AssertionError("Network not allowed")))

    def test_round_trip(self):
        for kind, count in (("new", 0), ("new", 8), ("initial", 8), ("update", 8), ("mixed", 8)):
            plan = make_sample(self.cfg, Random(0), kind, count)
            plan["clear_recent"] = [11, 15]
            names = ['中文、日本語 🎮', 'The "Chef", Part II', 'A\nB\r\n\nC\rD', '  0  ', '', '@',
                     '"游戏"', '[SHA256]\n\n[恢复数据]']
            for change, name in zip(plan["changes"], names):
                change["game"]["name"] = name
            if count:
                games = [c["game"] for c in plan["changes"]]
                games[0].update(store_url=None, header_image_url="", icon_image_url=None,
                                recent_played=0, recent_played_time_minutes=None, achievement_info=None)
                games[1].update(store_url="", header_image_url=None, icon_image_url="",
                                recent_played_time_minutes=0,
                                achievement_info={"total_achievement": 0, "achieved_achievement": 0})
                games[2].update(store_url="@", header_image_url='"', icon_image_url="@abc")
                games[3]["header_image_url"] = (games[3]["header_image_url"] or "") + "?extra=1"
                games[4]["icon_image_url"] = games[5]["icon_image_url"]
                games[6]["store_url"] += "?lang=zh_CN"
                games[6]["icon_image_url"] += "?size=128"
                games[7]["icon_image_url"] = m.build_icon_image_url(games[7]["app_id"], "ABCd" * 10)
            text = sp.serialize(plan)
            for encoding in ("plain", "zlib+base64"):
                with self.subTest(kind=kind, count=count, encoding=encoding):
                    blocks = sp.plan_blocks(plan, text, encoding)
                    self.assertEqual(sp.decode_plan(blocks), plan)

    def test_readable_rows_and_exact_urls(self):
        plan = make_sample(self.cfg, Random(0), "initial", 1)
        item = plan["changes"][0]["game"]
        app_id, name = item["app_id"], item["name"]
        minutes = item["total_playtime_minutes"]
        body, _ = prepare(self.cfg, plan)
        text = contents(body["children"])
        self.assertIn(f"{app_id},{name},0,0,{minutes},,{minutes},3,5", text)
        self.assertIn("同步日期  2027-01-01\n归属日期  2026-12-31", text)
        self.assertNotIn("http", text)
        self.assertIn(",@,@,@" + item["icon_image_url"].split("/")[-1][:-4], text)
        special = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{app_id}/header.jpg?t=12"
        item["header_image_url"] = special
        self.assertIn(special, sp.serialize(plan))
        self.assertEqual(sp.decode_plan(prepare(self.cfg, plan)[0]["children"]), plan)

    def test_damaged_or_unknown_format(self):
        plan = make_sample(self.cfg, Random(0), "new", 5)
        for encoding in ("plain", "zlib+base64"):
            blocks = sp.encode_plan(sp.serialize(plan), encoding)
            text = contents(blocks)
            header, payload = text.split("\n", 1)
            data, digest = payload.rsplit("\n[SHA256]\n", 1)
            for bad in ("", text[:-1], data, text.replace(header, "UNKNOWN", 1),
                        text.replace(encoding, "other", 1), text.replace(data, data[:-4]),
                        text.replace(digest, "0" * 64), text.replace(data, "!" + data[1:])):
                with self.subTest(encoding=encoding, length=len(bad)), self.assertRaises(ValueError):
                    sp.decode_plan(sp._blocks(bad))
            with self.assertRaises(ValueError):
                sp.decode_plan(blocks + [{"type": "paragraph"}])

    def test_fragmented_blocks(self):
        plan = make_sample(self.cfg, Random(0), "initial", 3000)
        plan["changes"][0]["game"]["name"] = "🎮" * 1931
        for encoding in ("plain", "zlib+base64"):
            blocks = sp.encode_plan(sp.serialize(plan), encoding)
            self.assertGreater(len(blocks), 1)
            self.assertLessEqual(len(blocks), 100)
            for block in blocks:
                parts = block["code"]["rich_text"]
                self.assertLessEqual(len(parts), 100)
                for part in parts:
                    content = part["text"]["content"]
                    self.assertLessEqual(len(content.encode("utf-16-le")) // 2, 2000)
            self.assertEqual(sp.decode_plan(blocks), plan)
            with self.assertRaises(ValueError):
                sp.decode_plan(blocks[1:])
            with self.assertRaises(ValueError):
                sp.decode_plan(blocks[::-1])
            blocks[0]["code"]["rich_text"].pop(1)
            with self.assertRaises(ValueError):
                sp.decode_plan(blocks)

    def test_exact_limit_and_one_byte_over(self):
        plan = make_sample(self.cfg, Random(0), "mixed", 100)
        plain, compressed = sizes(self.cfg, plan)
        for limit, target in ((plain, "plain"), (plain - 1, "zlib+base64"), (compressed, "zlib+base64")):
            with patch.object(sp, "MAX_BYTES", limit):
                body, info = prepare(self.cfg, plan)
                self.assertIn(f"encoding={target} ", info)
                self.assertLessEqual(sp.request_size(body), limit)
                self.assertEqual(sp.decode_plan(body["children"]), plan)
        with patch.object(sp, "MAX_BYTES", compressed - 1), self.assertRaisesRegex(ValueError, "exceeds"):
            prepare(self.cfg, plan)

    def test_real_cutoff_includes_parent_and_properties(self):
        plan = make_sample(self.cfg, Random(0), "initial", 3925)
        # Grow only the last game name, keeping the JSON structure the same.
        last = plan["changes"][-1]["game"]
        last["name"] += "X" * (500000 - sizes(self.cfg, plan)[0])
        body, info = prepare(self.cfg, plan)
        self.assertEqual(sp.request_size(body), 500000)
        self.assertIn("encoding=plain ", info)
        last["name"] += "X"
        body, info = prepare(self.cfg, plan)
        self.assertIn("plain_request_bytes=500001 ", info)
        self.assertIn("encoding=zlib+base64 ", info)
        self.assertEqual(sp.decode_plan(body["children"]), plan)

    def test_large_initial_resumes_before_next_steam_request(self):
        db = Database(initialized=False)
        plan = make_sample(db.cfg, Random(0), "initial", 5000)
        steam = [m.planned_game(c) for c in plan["changes"]]
        db.stop = ("after", 2501)
        with self.assertRaises(PowerLoss):
            db.sync(steam=steam)
        self.assertEqual(len(db.tables["games"]), 2500)
        blocks = db.blocks["log-1"]
        self.assertTrue(contents(blocks).startswith(sp.HEADER + "zlib+base64"))
        self.assertEqual(sp.decode_plan(blocks), plan)
        db.stop = None
        # Even with Steam now offline, the old snapshot must be fully restored first.
        with self.assertRaisesRegex(RuntimeError, "Steam game list unavailable"):
            db.sync("2027-01-02T05:20", totals=None)
        self.assertEqual(db.tables["log"]["log-1"]["Status"]["select"]["name"], "Success")
        self.assertEqual(len(db.tables["log"]), 1)
        self.assertEqual(db.daily(), [])
        self.assertEqual(len(db.tables["games"]), 5000)
        actual = {p["AppID"]["number"]: p["UnrecordPlaytimeMinutes"]["number"]
                  for p in db.tables["games"].values()}
        self.assertEqual(actual, {g.app_id: g.total_playtime_minutes for g in steam})

    def test_capacity(self):
        print("\nPlan sizes in bytes (full JSON request)")
        print("sample      games     plain    compressed   chosen")
        for kind, count, plan in samples(self.cfg):
            with self.subTest(kind=kind, count=count):
                self.assertEqual(len(plan["changes"]), count)
                plain, compressed = sizes(self.cfg, plan)
                chosen = "plain" if plain <= 500000 else "zlib+base64" if compressed <= 500000 else "blocked"
                print(f"{kind:10} {count:6} {plain:9} {compressed:13}   {chosen}")
                if kind == "initial" and count <= 3000:
                    self.assertEqual(chosen, "plain")
                if kind == "initial" and count == 5000:
                    self.assertEqual(chosen, "zlib+base64")
                if chosen == "blocked":
                    with self.assertRaisesRegex(ValueError, "exceeds"):
                        prepare(self.cfg, plan)
                    continue
                body, info = prepare(self.cfg, plan)
                self.assertIn(f"encoding={chosen} ", info)
                self.assertIn(f"plain_request_bytes={plain} ", info)
                self.assertIn(f"final_request_bytes={sp.request_size(body)} ", info)
                self.assertEqual(sp.request_size(body), plain if chosen == "plain" else compressed)
                self.assertEqual(sp.decode_plan(body["children"]), plan)

    def test_real_limit_refuses_before_writing(self):
        db = Database(initialized=False)
        plan = make_sample(db.cfg, Random(0), "initial", 8000)
        steam = [m.planned_game(change) for change in plan["changes"]]
        with self.assertRaisesRegex(ValueError, "exceeds") as failure:
            db.sync(steam=steam)
        self.assertEqual(db.writes, [])
        plain, compressed = sizes(db.cfg, plan)
        self.assertGreater(compressed, 500000)
        for field in ("mode=Initial", "steam_games=8000", "changed_games=8000", "max_request_bytes=500000",
                      f"plain_request_bytes={plain}", f"final_request_bytes={compressed}"):
            self.assertIn(field, str(failure.exception))
