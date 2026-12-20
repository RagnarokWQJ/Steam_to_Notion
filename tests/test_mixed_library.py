"""Steam-only and mixed libraries must produce the same accounting."""
import io
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import call, patch

import main as m
import notion_tools as tools
import sync_plan as sp
from test_reliability import Offline, hide, status, totals
from test_sync import Database, PowerLoss, game


def dates(year, month):
    return {prefix + suffix: {"formula": {"type": "string", "string": value}}
            for prefix in ("Buy", "Complete", "FullAchievement")
            for suffix, value in (("Year", year), ("Month", month))}


def manual():
    return {
        "AppID": {"type": "number", "number": None}, "Name": m.build_title_property("Game 2"),
        "TotalPlaytimeMinutes": {"number": None}, "UnrecordPlaytimeMinutes": {"number": None},
        "MonthSummaryRelation": {"relation": [], "has_more": False}, "YearSummaryRelation": {"relation": []},
        "平台": m.build_select_property("Switch"), "评分": {"number": 0}, "难度评分": {"number": 9.5},
        "游戏类别": m.build_relation_property("other"), "个人标签": m.build_multi_select_property(["收藏"]),
        "入库日期": m.build_date_property("2026-12-31"), **dates("2026", "2026-12"),
        "RecentPlayed": {"number": 1}, "TotalAchievement": {"number": 12},
        "StoreUrl": {"url": "https://example.org"}, "IconImageUrl": {"url": "https://example.org/icon"},
    }


def steam_result(db):
    # Inserting a draft changes the mock's next page ID. Compare by AppID after checking real links.
    result = deepcopy(db.tables)
    games = {props["AppID"]["number"]: key for key, props in result["games"].items()
             if props["AppID"]["number"] is not None}
    result["games"] = {app: result["games"][key] for app, key in games.items()}
    for table in ("daily", "period"):
        for row in result[table].values():
            app = row["AppID"]["number"]
            if row.pop("GameLogRelation") != m.build_relation_property(games[app]):
                raise AssertionError("Wrong game link")
    return result


class MixedLibraryTest(Offline):
    def test_same_results_from_initialization_through_daily_and_repeat(self):
        for three_tables in (True, False):
            pure, mixed = Database(False), Database(False)
            if three_tables:
                for db in (pure, mixed):
                    db.cfg.notion_period_data_source_id = db.cfg.notion_summary_data_source_id = ""
            key = mixed.add("games", manual())
            draft = mixed.add("games", {"AppID": {"number": None}, "Name": {"title": []},
                                        "BuyYear": {"formula": "unusable"}})
            steps = [
                ("2026-12-30T05:20", (100, 0)), ("2026-12-31T05:20", (160, 30, 480, 481)),
                ("2026-12-31T17:00", (190, 50, 480, 481)), ("2027-01-01T05:20", (190, 50, 480)),
                ("2027-01-02T05:20", (190, 50, 480)),
            ]
            for index, (when, minutes) in enumerate(steps, 1):
                with self.subTest(three_tables=three_tables, when=when):
                    mixed.tables["games"][key]["评分"]["number"] = index - 1
                    before = {k: deepcopy(mixed.tables["games"][k]) for k in (key, draft)}
                    pure.sync(when, minutes)
                    mixed.sync(when, minutes)
                    self.assertEqual(before, {k: mixed.tables["games"][k] for k in before})
                    self.assertEqual(mixed.writes, pure.writes)
                    self.assertEqual(mixed.reads, pure.reads)
                    self.assertEqual(steam_result(mixed), steam_result(pure))
                    self.assertEqual(status(mixed, index), ("Success", 0))
                    if index == 1:
                        self.assertEqual(mixed.blocks["log-1"], pure.blocks["log-1"])
                        self.assertEqual(mixed.tables["log"]["log-1"]["NotionGameNum"]["number"], 0)
                    if index == 4:
                        plan = sp.decode_plan(mixed.blocks["log-4"])
                        self.assertEqual(plan["clear_recent"], [4])
                        self.assertEqual(plan["stats"]["skipped_extra_notion_game_count"], 1)
            self.assertEqual(sp.decode_plan(mixed.blocks["log-5"])["changes"], [])
            self.assertEqual(mixed.daily(), [(1, "2026-12-30", 60), (1, "2026-12-31", 30),
                                             (2, "2026-12-30", 30), (2, "2026-12-31", 20),
                                             (3, "2026-12-30", 480)])
            self.assertEqual(totals(mixed, "summary"), [] if three_tables else [620, 620])
            self.assertFalse(mixed.tables["games"][key]["MonthSummaryRelation"]["relation"])

    def test_manual_only_never_masks_history_or_library_loss(self):
        for source in ("daily", "period", "summary", "log"):
            db = Database(False)
            db.add("games", manual())
            if source == "log":
                db.tables[source] = Database().tables[source]
            else:
                db.add(source, {})
            with self.subTest(source=source), self.assertRaises(m.Conflict):
                db.sync()
            self.assertFalse(db.writes)
        db = Database()
        db.sync(totals=(100, 20))
        db.add("games", manual())
        db.writes.clear()
        with hide(db, lambda table, cond, row: row["id"] == "games-2"), self.assertRaises(m.Unconfirmed):
            db.sync("2027-01-02T05:20", (120, 35))
        self.assertFalse(db.writes)

    def test_invalid_identity_and_strong_evidence_stop_before_writes(self):
        broken = [{}, {"AppID": {}}, {"AppID": {"type": "number"}},
                  {"AppID": {"type": "rich_text", "number": None}},
                  {"AppID": {"type": "formula", "number": 8}}]
        broken.extend({"AppID": {"number": value}} for value in (0, -1, 2.5, True, "2", 1))
        for key in ("TotalPlaytimeMinutes", "UnrecordPlaytimeMinutes"):
            for value in ({"number": 0}, {"number": 20}, {"rich_text": []}):
                broken.append({**manual(), key: value})
        for key in ("MonthSummaryRelation", "YearSummaryRelation"):
            for value in (m.build_relation_property("linked"), {"relation": [], "has_more": True}):
                broken.append({**manual(), key: value})
        page_id = "11111111-2222-3333-4444-5555abcdef12"
        for index, props in enumerate(broken):
            db = Database()
            db.tables["games"][page_id] = props
            with self.subTest(index=index), self.assertRaisesRegex(m.Conflict, "page_end=abcdef12") as error:
                db.sync()
            self.assertNotIn(page_id, str(error.exception))
            self.assertFalse(db.writes)

    def test_targeted_read_cannot_return_a_draft_or_another_game(self):
        cfg = Database().cfg
        draft = {"id": "draft", "properties": manual()}
        for rows in ([draft], [{}], [draft, draft], [{"id": "different", "properties": {"AppID": {"number": 2}}}]):
            with patch.object(m, "query_all_notion_pages", return_value=rows), self.assertRaises(m.Conflict):
                m.lookup_game(cfg, 1)
        for row in ({"properties": manual()}, {"id": "a"}, {"id": "a", "object": "block", "properties": manual()}):
            with self.assertRaises(m.Conflict):
                m.parse_game_rows(cfg, [row])

    def test_full_pagination_required_even_if_first_page_only_has_drafts(self):
        cfg = Database().cfg
        first = {"results": [{"id": "a", "properties": manual()}], "has_more": True, "next_cursor": "next"}
        last = {"results": [{"id": "b", "properties": {"AppID": {"number": 2.0}}}], "has_more": False}
        for end in (last, first, {**last, "request_status": {"type": "incomplete"}}, {**last, "results": first["results"]}):
            replies = [m.RequestResult(True, data, 200, "") for data in (first, end)]
            with patch.object(m, "notion_request", side_effect=replies):
                if end is last:
                    self.assertEqual(list(m.load_games(cfg)), [2])
                else:
                    with self.assertRaises(ValueError):
                        m.load_games(cfg)

    def test_valid_id_with_blank_baseline_still_checks_history(self):
        db = Database()
        db.add("games", manual())
        db.add("games", m.build_game_properties(game(2, 480), False))
        db.add("daily", m.build_playtime_properties(game(2, 50), 50, "2026-12-29", "games-3"))
        with self.assertRaisesRegex(m.Conflict, "existing history"):
            db.sync(totals=(100, 480))
        self.assertFalse(db.writes)

    def test_pending_original_loses_identity_before_later_change(self):
        for damage in ("blank", "changed", "replacement", "blank_and_replaced"):
            db = Database()
            key = db.add("games", m.build_game_properties(game(2, 20), True, 0))
            db.stop = ("after", 1)
            with self.assertRaises(PowerLoss):
                db.sync(totals=(160, 30))
            db.stop = None
            original = db.tables["games"].pop(key)
            if damage != "replacement":
                db.tables["games"][key] = {"AppID": {"number": 3 if damage == "changed" else None}}
            if damage in ("replacement", "blank_and_replaced"):
                db.tables["games"]["games-replacement"] = original
            before = deepcopy(db.result())
            with self.subTest(damage=damage), self.assertRaisesRegex(m.Conflict, "GAME_IDENTITY"):
                db.sync(totals=(200, 70))
            self.assertEqual(status(db), ("Running", 1))
            self.assertEqual(db.result(), before)
            self.assertTrue(all(table == "log" for _, table in db.writes))

    def test_drafts_and_newly_created_games_cannot_replace_missing_original_library(self):
        db = Database()
        db.add("games", m.build_game_properties(game(2, 20), True, 0))
        db.stop = ("after", 3)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 20, 30))
        self.assertEqual(db.writes[-1], ("POST", "games"))
        db.stop = None
        db.add("games", manual())
        with hide(db, lambda table, cond, row: row["id"] == "games-2"), self.assertRaises(m.Unconfirmed):
            db.sync(totals=(100, 20, 50))
        self.assertFalse(db.daily())
        db.sync(totals=(100, 20, 50))
        self.assertEqual(db.daily(), [(3, "2026-12-31", 30)])
        self.assertEqual(db.writes.count(("POST", "games")), 1)

    def test_original_missing_from_full_read_is_verified_before_replay(self):
        db = Database()
        db.stop = ("after", 1)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(160,))
        db.stop = None
        db.add("games", manual())
        with hide(db, lambda table, cond, row: row["id"] == "games-1" and not cond and not db.daily()):
            db.sync(totals=(180,))
        self.assertEqual(status(db), ("Success", 0))
        self.assertEqual(db.daily(), [(1, "2026-12-31", 60)])
        self.assertNotIn(("POST", "games"), db.writes)

    def test_app_id_cleared_during_readback_is_a_conflict(self):
        db = Database()
        original = db.request

        def damaged(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if url.endswith("/games/query") and db.daily():
                response.data["results"][0]["properties"] = {"AppID": {"number": None}}
            return response

        with patch.object(db, "request", side_effect=damaged), self.assertRaisesRegex(m.Conflict, "GAME_IDENTITY"):
            db.sync(totals=(160,))
        self.assertEqual(status(db), ("Running", 1))
        db.sync(totals=(180,))
        self.assertEqual(status(db), ("Success", 0))
        self.assertEqual(db.daily(), [(1, "2026-12-31", 60)])
        self.assertEqual(db.writes.count(("POST", "daily")), 1)

    def test_legacy_plain_and_compressed_before_changed_snapshot(self):
        fixtures = json.loads(Path(__file__).with_name("legacy_v2.json").read_text(encoding="utf-8"))
        for fixture in fixtures:
            for same_day in (True, False):
                db = Database()
                blocks = sp._blocks(fixture)
                log = db.add("log", m.log_properties(sp.decode_plan(blocks), "Running"))
                db.blocks[log] = deepcopy(blocks)
                key = db.add("games", manual())
                before = deepcopy(db.tables["games"][key])
                if same_day:
                    db.sync("2027-01-01T14:00", (190, 40, 620))
                    self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])
                for _ in range(2):
                    db.sync("2027-01-02T05:20", (190, 40, 620))
                self.assertEqual(db.blocks[log], blocks)
                self.assertEqual(status(db), ("Success", 0))
                self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (1, "2027-01-01", 30),
                                              (2, "2026-12-31", 30), (2, "2027-01-01", 10)])
                self.assertEqual(totals(db, "summary"), [40, 40, 90, 90])
                self.assertEqual(db.tables["games"][key], before)
                self.assertEqual(db.writes.count(("POST", "games")), 2)
                self.assertEqual(db.writes.count(("POST", "daily")), 4)
                steam_result(db)

    def test_two_interruptions_and_manual_addition_while_pending(self):
        db = Database()
        db.stop = ("after", 3)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 30))
        self.assertEqual(db.writes[-1], ("POST", "games"))
        key = db.add("games", manual())
        before = deepcopy(db.tables["games"][key])
        db.stop = ("after", 5)
        with self.assertRaises(PowerLoss):
            db.sync("2027-01-01T14:00", (100, 40))
        self.assertEqual(db.writes[-1], ("POST", "daily"))
        db.stop = None
        for _ in range(2):
            db.sync("2027-01-02T05:20", (100, 55))
        self.assertEqual(db.daily(), [(2, "2026-12-31", 30), (2, "2027-01-01", 25)])
        self.assertEqual(db.writes.count(("POST", "games")), 1)
        self.assertEqual(db.writes.count(("POST", "daily")), 2)
        self.assertEqual(db.tables["games"][key], before)
        self.assertEqual(status(db), ("Success", 0))
        steam_result(db)

    def test_timeout_and_missing_readback_reuse_correct_game(self):
        for pos in (3, 5):
            db = Database()
            key = db.add("games", manual())
            before = deepcopy(db.tables["games"][key])
            db.stop = ("timeout", pos)
            with hide(db, lambda table, cond, row: row["id"] == "games-3" and not cond):
                db.sync(totals=(100, 30))
            self.assertEqual(status(db), ("Success", 0))
            db.sync(totals=(100, 60))
            self.assertEqual(db.daily(), [(2, "2026-12-31", 30)])
            self.assertEqual(db.tables["daily"]["daily-1"]["GameLogRelation"], m.build_relation_property("games-3"))
            self.assertEqual(db.tables["games"][key], before)
            self.assertEqual(db.writes.count(("POST", "games")), 1)
            self.assertEqual(db.writes.count(("POST", "daily")), 1)

    def test_manual_name_never_resolves_an_unknown_create(self):
        db = Database()
        db.stop = ("after", 2)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 30))
        db.stop = None
        db.add("games", manual())
        before = deepcopy(db.result())
        for _ in range(2):
            with self.assertRaises(m.Conflict):
                db.sync(totals=(100, 60))
            self.assertEqual(status(db), ("Running", 1))
            self.assertEqual(db.result(), before)
            self.assertNotIn(("POST", "games"), db.writes)


class MixedMaintenanceTest(Offline):
    def setUp(self):
        super().setUp()
        db = self.db = Database()
        self.key = db.add("games", manual())
        self.before = deepcopy(db.tables["games"][self.key])
        db.tables["games"]["games-1"].update(dates("2026", "2026-12"))
        db.sync(totals=(160,))
        db.writes.clear()
        db.reads.clear()
        self.cfg = tools.NotionConfig("fake", "test", data_source_id="games", game_data_source_id="games",
                                      playtime_data_source_id="daily", period_data_source_id="period",
                                      summary_data_source_id="summary", csv_file_path="mock.csv", template_id="tmpl")

    def test_manual_dates_excluded_before_and_after_confirmed_decrease(self):
        db = self.db
        db.tables["daily"]["daily-1"]["DeltaMinutes"]["number"] = 40
        for summary in db.tables["summary"].values():
            for field in ("NewGameNum", "CompleteGameNum", "FullAchievementGameNum"):
                self.assertEqual(summary[field]["number"], 1)
                summary[field]["number"] = 2

        def request(method, url, **kwargs):
            if url.endswith("/games/query") and "games" in db.reads:
                db.add("games", {"AppID": {"number": None}})
            return db.request(method, url, **kwargs)

        with patch.object(tools, "send_http_request", side_effect=request):
            tools.run_rebuild_derived_stats(self.cfg)
        for table in ("games", "daily", "period", "summary"):
            self.assertEqual(db.reads.count(table), 2)
        self.assertEqual(totals(db, "period"), [40, 40])
        self.assertEqual(totals(db, "summary"), [40, 40])
        for summary in db.tables["summary"].values():
            for field in ("NewGameNum", "CompleteGameNum", "FullAchievementGameNum"):
                self.assertEqual(summary[field]["number"], 1)
        self.assertEqual(db.tables["games"][self.key], self.before)
        self.assertEqual(db.writes.count(("PATCH", "games")), 1)

    def test_steam_edit_or_damaged_draft_during_decrease_blocks_rebuild(self):
        for target in ("games-1", self.key):
            db = deepcopy(self.db)
            db.tables["daily"]["daily-1"]["DeltaMinutes"]["number"] = 40

            def request(method, url, **kwargs):
                if url.endswith("/games/query") and "games" in db.reads:
                    db.tables["games"][target]["TotalPlaytimeMinutes"]["number"] = 0
                return db.request(method, url, **kwargs)

            with patch.object(tools, "send_http_request", side_effect=request), self.assertRaises(ValueError):
                tools.run_rebuild_derived_stats(self.cfg)
            self.assertFalse(db.writes)

    def test_repair_and_csv_use_only_steam_pages(self):
        db = self.db
        steam_id = db.add("games", m.build_game_properties(game(2, 0), True, 0))
        db.add("games", {"AppID": {"number": None}, "Name": m.build_title_property("Only manual")})
        row = db.tables["daily"]["daily-1"]
        row["GameLogRelation"] = {"relation": []}
        csv = io.StringIO("游戏名,入库日期\nGame 2 (Deluxe),29 May 2026\nOnly manual,2026 年 6 月 1 日\n")
        with patch.object(tools, "send_http_request", side_effect=db.request), patch("builtins.open", return_value=csv):
            tools.run_repair_relations(self.cfg)
            tools.run_sync_entry_dates(self.cfg)
        self.assertEqual(db.writes, [("PATCH", "daily"), ("PATCH", "games")])
        self.assertEqual(row["GameLogRelation"], m.build_relation_property("games-1"))
        self.assertEqual(db.tables["games"][steam_id]["入库日期"], m.build_date_property("2026-05-29"))
        self.assertEqual(db.tables["games"][self.key], self.before)

    def test_invalid_game_identity_blocks_all_steam_tools(self):
        for value in ({"number": 1}, {"number": -5}, {"type": "text"}, {"number": None}):
            for run in (tools.run_sync_entry_dates, tools.run_repair_relations, tools.run_rebuild_derived_stats):
                db = deepcopy(self.db)
                db.tables["games"][self.key]["AppID"] = value
                db.tables["games"][self.key]["TotalPlaytimeMinutes"] = {"number": 0}
                csv = io.StringIO("游戏名,入库日期\nGame 1,29 May 2026\n")
                with self.subTest(tool=run.__name__, value=value), patch("builtins.open", return_value=csv), \
                        patch.object(tools, "send_http_request", side_effect=db.request), self.assertRaises(ValueError):
                    run(self.cfg)
                self.assertFalse(db.writes)

    def test_apply_template_still_targets_every_page(self):
        with patch.object(tools, "send_http_request", side_effect=self.db.request), \
                patch.object(tools, "apply_template_to_page", return_value=True) as apply:
            tools.run_apply_template(self.cfg)
        self.assertEqual(apply.call_args_list, [call(self.cfg, key, "tmpl", False) for key in self.db.tables["games"]])
