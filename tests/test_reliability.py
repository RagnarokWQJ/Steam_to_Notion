"""Offline regressions for real failure modes. No user data or live clients."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, call, patch

import main as m
import notion_tools as tools
import sync_plan as sp
from test_sync import Database, PowerLoss, game


def result(data):
    return m.RequestResult(True, data, 200, "")


def status(db, index=2):
    props = db.tables["log"][f"log-{index}"]
    return props["Status"]["select"]["name"], props["ErrorNum"]["number"]


def totals(db, table):
    field = "PlayTimeMinutes" if table == "period" else "TotalPlayTimeMinutes"
    return sorted(p[field]["number"] for p in db.tables[table].values())


def hide(db, predicate):
    original = db.request

    def filtered(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/query") and response.ok:
            table = url.split("/")[-2]
            condition = kwargs["json_body"].get("filter") or {}
            rows = response.data["results"]
            rows[:] = [r for r in rows if not predicate(table, condition, r)]
        return response

    return patch.object(db, "request", side_effect=filtered)


class Offline(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"SYNC_EXPECTED_DATE": "", "NOTION_SYNC_LOG_DATA_SOURCE_ID": "log"}))
        self.enterContext(patch.object(m.requests.sessions.Session, "send", side_effect=AssertionError("Network disabled")))
        self.enterContext(patch.object(m, "retry_budget", m.RetryBudget()))
        self.sleep = self.enterContext(patch.object(m.time, "sleep"))
        self.enterContext(redirect_stdout(io.StringIO()))


class ReliabilityTest(Offline):
    def test_160_invalid_historical_summary_never_creates_replacement(self):
        for extra in (None, "Month", "Year"):
            with self.subTest(extra=extra):
                db = Database()
                for kind in ("Year", extra):
                    if kind:
                        db.add("summary", {"Period": m.build_title_property("2026-08"),
                                           "Type": m.build_select_property(kind),
                                           "TotalPlayTimeMinutes": {"number": 237},
                                           "备注": m.build_rich_text_property("manual")})
                original = deepcopy(db.tables["summary"])
                db.sync(totals=(160,))
                self.assertEqual(status(db), ("Success", 1))
                self.assertEqual(db.daily(), [(1, "2026-12-31", 60)])
                self.assertEqual(len(db.tables["summary"]), len(original) + 2)
                self.assertTrue(all(db.tables["summary"][key] == props for key, props in original.items()))
                self.assertIn("2026-08", db.output.getvalue())
                self.assertEqual(sp.decode_record(db.blocks["log-2"])[1]["repairs"], [])
                db.sync("2027-01-02T05:20", (170,))
                self.assertEqual(db.daily()[-1], (1, "2027-01-01", 10))

    def test_162_missing_after_write_then_targeted_read_recovers(self):
        db = Database()
        omissions = 0

        def stale(table, condition, row):
            nonlocal omissions
            if table == "daily" and row["id"] == "daily-3" and omissions < 4:
                omissions += 1
                return True
            return False

        with hide(db, stale):
            db.sync(totals=(113, 179, 7))
        self.assertEqual(omissions, 4)
        self.assertEqual(status(db), ("Success", 0))
        self.assertEqual([row[2] for row in db.daily()], [13, 179, 7])
        self.assertEqual(totals(db, "summary"), [199, 199])
        self.assertEqual(db.writes.count(("POST", "daily")), 3)
        self.assertIn("DAILY_READBACK recovered attempt=4/4", db.output.getvalue())

    def test_170_missing_game_after_commit_recovers_without_full_rescan(self):
        db = Database()
        with hide(db, lambda table, cond, row: table == "games" and not cond and row["id"] == "games-2"):
            db.sync(totals=(100, 6))
        self.assertEqual(status(db), ("Success", 0))
        self.assertEqual(db.daily(), [(2, "2026-12-31", 6)])
        self.assertEqual(db.writes.count(("POST", "games")), 1)

    def test_missing_after_commit_never_becomes_140(self):
        db = Database()
        with hide(db, lambda table, cond, row: table == "daily"):
            with self.assertRaises(m.Unconfirmed):
                db.sync("2027-01-02T05:20", (160,))
            self.assertEqual(status(db), ("Running", 0))
            for _ in range(2):
                with self.assertRaises(m.Conflict):
                    db.sync("2027-01-02T14:00", (170,))
                self.assertEqual(status(db), ("Running", 1))
                self.assertEqual(db.writes.count(("POST", "daily")), 1)
        db.sync("2027-01-03T05:20", (180,))
        self.assertEqual(db.daily(), [(1, "2027-01-01", 60), (1, "2027-01-02", 20)])
        self.assertEqual(totals(db, "period"), [80, 80])
        self.assertEqual(totals(db, "summary"), [80, 80])
        self.assertEqual(status(db), ("Success", 0))

    def test_history_omission_preserves_60_and_repairs_on_idle_day(self):
        db = Database()
        db.sync("2027-01-02T05:20", (160,))
        with hide(db, lambda table, cond, row: table == "daily" and len(cond.get("and", [])) == 3
                  and row["id"] == "daily-1"):
            db.sync("2027-01-03T05:20", (180,))
            self.assertEqual(status(db, 3)[0], "Success")
            self.assertGreater(status(db, 3)[1], 0)
            self.assertEqual(len(sp.decode_record(db.blocks["log-3"])[1]["repairs"]), 1)
            self.assertEqual(totals(db, "period"), [60, 60])
            self.assertEqual(totals(db, "summary"), [60, 60])
        db.sync("2027-01-04T05:20", (180,))
        self.assertEqual(status(db, 4), ("Success", 0))
        self.assertEqual(totals(db, "period"), [80, 80])
        self.assertEqual(totals(db, "summary"), [80, 80])
        self.assertEqual(sp.decode_record(db.blocks["log-4"])[1]["repairs"], [])
        self.assertEqual(len(db.daily()), 2)

    def test_equal_delta_is_not_evidence_of_a_replay(self):
        db = Database()
        db.sync("2027-01-02T05:20", (160,))
        with hide(db, lambda table, cond, row: table == "daily" and len(cond.get("and", [])) == 3
                  and row["id"] == "daily-1"):
            db.sync("2027-01-03T05:20", (220,))
        self.assertGreater(status(db, 3)[1], 0)
        self.assertEqual(totals(db, "period"), [60, 60])
        db.sync("2027-01-04T05:20", (233,))
        self.assertEqual(status(db, 4), ("Success", 0))
        self.assertEqual(totals(db, "period"), [133, 133])
        self.assertEqual(totals(db, "summary"), [133, 133])
        self.assertEqual([r[2] for r in db.daily()], [60, 60, 13])

    def test_equal_delta_missing_twice_stays_pending_until_verified(self):
        db = Database()
        db.sync("2027-01-02T05:20", (160,))
        with hide(db, lambda table, cond, row: table == "daily" and len(cond.get("and", [])) == 3
                  and row["id"] == "daily-1"):
            for day in (3, 4):
                db.sync(f"2027-01-0{day}T05:20", (220,))
                self.assertGreater(status(db, day)[1], 0)
                self.assertEqual(len(sp.decode_record(db.blocks[f"log-{day}"])[1]["repairs"]), 1)
                self.assertEqual(totals(db, "period"), [60, 60])
        db.sync("2027-01-05T05:20", (220,))
        self.assertEqual(status(db, 5), ("Success", 0))
        self.assertEqual(totals(db, "period"), [120, 120])
        self.assertEqual(totals(db, "summary"), [120, 120])
        self.assertEqual(len(db.daily()), 2)

    def test_link_repair_after_period_update_with_smaller_new_delta(self):
        db = Database()
        with patch.object(m, "build_game_summary_properties", side_effect=ValueError("links")):
            db.sync("2027-01-02T05:20", (160,))
        self.assertGreater(status(db)[1], 0)
        self.assertEqual(totals(db, "period"), [60, 60])
        db.sync("2027-01-03T05:20", (180,))
        self.assertEqual(status(db, 3), ("Success", 0))
        self.assertEqual(totals(db, "period"), [80, 80])
        self.assertEqual(totals(db, "summary"), [80, 80])
        self.assertEqual(sp.decode_record(db.blocks["log-3"])[1]["repairs"], [])

    def test_stale_previous_repairs_must_not_be_discarded(self):
        db = Database()
        with patch.object(m, "build_game_summary_properties", side_effect=ValueError("links")):
            db.sync("2027-01-02T05:20", (160,))
        _, progress = sp.decode_record(db.blocks["log-2"])
        self.assertTrue(progress["repairs"])
        original = db.request
        writes = list(db.writes)

        def stale(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if url.endswith("/log-2/children"):
                block = sp.progress_block(progress["digest"], progress["started"], [])
                response.data["results"][-1] = dict(block, id=progress["block_id"])
            return response

        with patch.object(db, "request", side_effect=stale), self.assertRaises(m.Unconfirmed):
            db.sync("2027-01-03T05:20", (160,))
        self.assertEqual(db.writes, writes)
        db.sync("2027-01-03T05:20", (160,))
        self.assertEqual(status(db, 3), ("Success", 0))
        self.assertEqual(totals(db, "summary"), [60, 60])

    def test_missing_body_of_known_repeat_plan_cannot_skip_repairs(self):
        db = Database()
        db.sync(totals=(100,))
        db.sync("2027-01-01T14:00", (100, 930))
        original = db.request
        writes = list(db.writes)

        def missing(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if url.endswith("/log/query"):
                response.data["results"][-1]["has_children"] = True
            if url.endswith("/log-3/children"):
                response.data["results"] = []
            return response

        with patch.object(db, "request", side_effect=missing), self.assertRaises(m.Unconfirmed):
            db.sync("2027-01-02T05:20", (100, 937))
        self.assertEqual(db.writes, writes)
        db.sync("2027-01-02T05:20", (100, 937))
        self.assertEqual(db.daily(), [(2, "2027-01-01", 7)])

    def test_hidden_existing_period_and_summary_are_not_recreated(self):
        db = Database()
        db.sync("2027-01-02T05:20", (160,))
        with hide(db, lambda table, cond, row: table in ("period", "summary")
                  and cond.get("property") in ("PeriodID", "Period")):
            db.sync("2027-01-03T05:20", (180,))
        self.assertEqual(status(db, 3), ("Success", 0))
        for table in ("period", "summary"):
            self.assertEqual(db.writes.count(("POST", table)), 2)
            self.assertEqual(totals(db, table), [80, 80])

    def test_summary_issue_without_period_failure_does_not_queue_game(self):
        db = Database()
        with patch.object(m, "sync_summary_count_fields", side_effect=m.Unconfirmed("summary timeout")):
            db.sync(totals=(160,))
        self.assertEqual(status(db), ("Success", 1))
        self.assertEqual(sp.decode_record(db.blocks["log-2"])[1]["repairs"], [])
        db.sync(totals=(160,))
        self.assertEqual(status(db, 3), ("Success", 0))
        self.assertEqual(totals(db, "summary"), [60, 60])

    def test_late_duplicate_daily_is_critical(self):
        db = Database()
        original = db.request

        def duplicate(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if "/daily/query" in url and len(kwargs["json_body"]["filter"].get("and", [])) == 3:
                response.data["results"].append(deepcopy(response.data["results"][0]))
            return response

        with patch.object(db, "request", side_effect=duplicate), self.assertRaises(m.DailyConflict):
            db.sync(totals=(160,))
        self.assertEqual(status(db), ("Running", 1))
        self.assertFalse(db.tables["period"])

    def test_conflicting_daily_during_final_link_check_is_critical(self):
        for issue in ("duplicate", "delta", "game"):
            with self.subTest(issue=issue):
                db = Database()
                original = db.request

                def conflict(method, url, **kwargs):
                    response = original(method, url, **kwargs)
                    if url.endswith("/daily/query") and db.tables["period"]:
                        rows = response.data["results"]
                        if issue == "duplicate":
                            rows.append(deepcopy(rows[0]))
                        elif issue == "delta":
                            rows[0]["properties"]["DeltaMinutes"]["number"] += 1
                        else:
                            rows[0]["properties"]["GameLogRelation"]["relation"] = [{"id": "wrong-game"}]
                    return response

                with patch.object(db, "request", side_effect=conflict), self.assertRaises(m.DailyConflict):
                    db.sync(totals=(160,))
                self.assertEqual(status(db), ("Running", 1))
                db.sync(totals=(160,))
                self.assertEqual(status(db), ("Success", 0))
                self.assertEqual(db.daily(), [(1, "2026-12-31", 60)])

    def test_missing_period_preserves_existing_summary(self):
        db = Database()
        db.sync(totals=(160,))
        with hide(db, lambda table, cond, row: table == "period" and not cond):
            db.sync(totals=(160,))
        self.assertEqual(totals(db, "summary"), [60, 60])
        self.assertGreater(status(db, 3)[1], 0)
        db.sync(totals=(160,))
        self.assertEqual(status(db, 4), ("Success", 0))

    def test_ambiguous_new_game_blocks_until_visible(self):
        db = Database()
        db.stop = ("after", 3)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 30))
        db.stop = None
        self.assertEqual(db.writes[-1], ("POST", "games"))
        with hide(db, lambda table, cond, row: row["id"] == "games-2"):
            with self.assertRaises(m.Conflict):
                db.sync(totals=(100, 60))
        self.assertEqual(status(db), ("Running", 1))
        db.sync(totals=(100, 60))
        self.assertEqual(db.writes.count(("POST", "games")), 1)
        self.assertEqual(db.daily(), [(2, "2026-12-31", 30)])

    def test_power_loss_after_marker_before_post_requires_manual_confirmation(self):
        for kind, pos, values in (("games", 2, (100, 30)), ("daily", 3, (160,))):
            db = Database()
            db.stop = ("after", pos)
            with self.assertRaises(PowerLoss):
                db.sync(totals=values)
            db.stop = None
            original = deepcopy(db.blocks["log-2"])
            manual = deepcopy(db)
            for _ in range(2):
                with self.assertRaises(m.Conflict):
                    db.sync(totals=values)
                self.assertEqual(status(db), ("Running", 1))
                self.assertNotIn(("POST", kind), db.writes)
                self.assertEqual(db.blocks["log-2"], original)
            manual.resolve_interrupted_create()
            db.tables[kind] = manual.tables[kind]
            db.sync(totals=values)
            self.assertEqual(status(db), ("Success", 0))
            self.assertEqual(len(db.daily()), 1)

    def test_progress_must_be_confirmed_before_create(self):
        db = Database()
        original = db.request

        def refuse(method, url, **kw):
            if method == "PATCH" and "/blocks/" in url:
                return m.RequestResult(False, {}, 503, "")
            return original(method, url, **kw)

        with patch.object(db, "request", side_effect=refuse), self.assertRaises(m.Unconfirmed):
            db.sync(totals=(100, 10))
        self.assertEqual(db.writes, [("POST", "log")])
        db.sync(totals=(100, 10))
        self.assertEqual(db.daily(), [(2, "2026-12-31", 10)])

    def test_outdated_children_cursor_prevents_create(self):
        db = Database()
        db.stop = ("after", 4)
        with self.assertRaises(PowerLoss):
            db.sync()
        db.stop = None
        original = db.request
        _, progress = sp.decode_record(db.blocks["log-2"])
        writes = list(db.writes)

        def stale(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if url.endswith("/log-2/children"):
                response.data["results"][-1] = dict(sp.progress_block(progress["digest"], 0, []),
                                                    id=progress["block_id"])
            return response

        with patch.object(db, "request", side_effect=stale), self.assertRaises(m.Unconfirmed):
            db.sync()
        self.assertEqual(db.writes, writes)
        db.sync()
        self.assertEqual(db.writes.count(("POST", "daily")), 2)

    def test_wrong_missing_or_truncated_progress_rejected(self):
        db = Database()
        db.stop = ("after", 1)
        with self.assertRaises(PowerLoss):
            db.sync()
        blocks = db.blocks["log-2"]
        digest = sp.decode_record(blocks)[1]["digest"]
        broken = sp._blocks(sp.block_text(blocks[-1])[:-1])
        for tail in ([], broken, [sp.progress_block("0"*64, 1, [])],
                     [sp.progress_block(digest, 5, [])], blocks[-1:] * 2):
            db.blocks["log-2"] = blocks[:-1] + tail
            with self.assertRaises(ValueError):
                db.sync()
            self.assertEqual(status(db), ("Running", 1))
            self.assertTrue(all(table == "log" for _, table in db.writes))

    def test_old_v2_fixture_can_resume_without_rewriting_body(self):
        fixtures = json.loads(Path(__file__).with_name("legacy_v2.json").read_text(encoding="utf-8"))
        for fixture in fixtures:
            db = Database()
            blocks = sp._blocks(fixture)
            plan, marker = sp.decode_record(blocks)
            self.assertIsNone(marker)
            key = db.add("log", m.log_properties(plan, "Running"))
            db.blocks[key] = deepcopy(blocks)
            db.tables["games"]["games-1"]["TotalPlaytimeMinutes"]["number"] = 160
            db.add("daily", m.build_playtime_properties(game(1, 160), 60, plan["record_date"], "games-1"))
            for change in plan["changes"][1:]:
                game_id = db.add("games", m.build_game_properties(m.planned_game(change), True, change["unrecord"]))
                if change["delta"]:
                    db.add("daily", m.build_playtime_properties(m.planned_game(change), change["delta"],
                                                               plan["record_date"], game_id))
            db.sync("2027-01-02T05:20", (190, 40, 620))
            self.assertEqual(db.blocks[key], blocks)
            self.assertEqual(status(db), ("Success", 0))
            self.assertEqual([r[2] for r in db.daily()], [60, 30, 30, 10])
            self.assertEqual(db.writes.count(("POST", "daily")), 2)

    def test_legacy_unstarted_v2_with_baseline_evidence(self):
        for fixture in json.loads(Path(__file__).with_name("legacy_v2.json").read_text(encoding="utf-8")):
            db = Database()
            blocks = sp._blocks(fixture)
            key = db.add("log", m.log_properties(sp.decode_plan(blocks), "Running"))
            db.blocks[key] = deepcopy(blocks)
            db.sync()
            self.assertEqual(status(db), ("Success", 0))
            self.assertEqual(db.blocks[key], blocks)
            self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])
            self.assertEqual(totals(db, "summary"), [90, 90])

    def test_legacy_target_without_daily_is_ambiguous(self):
        db = Database()
        fixture = json.loads(Path(__file__).with_name("legacy_v2.json").read_text(encoding="utf-8"))[0]
        blocks = sp._blocks(fixture)
        key = db.add("log", m.log_properties(sp.decode_plan(blocks), "Running"))
        db.blocks[key] = blocks
        db.tables["games"]["games-1"]["TotalPlaytimeMinutes"]["number"] = 160
        with self.assertRaises(m.Conflict):
            db.sync()
        self.assertFalse(db.daily())
        self.assertEqual(status(db), ("Running", 1))

    def test_same_day_baselines_and_rollover(self):
        db = Database()
        db.sync(totals=(100,))
        db.sync("2027-01-01T14:00", (900, 930, 480, 481, 0))
        self.assertEqual(db.daily(), [])
        self.assertEqual([p["TotalPlaytimeMinutes"]["number"] for p in db.tables["games"].values()],
                         [100, 930, 0, 481, 0])
        self.assertEqual(sp.decode_record(db.blocks["log-3"])[1]["started"], 4)
        db.sync("2027-01-02T05:20", (900, 937, 550, 481, 620))
        self.assertEqual(db.daily(), [(1, "2027-01-01", 800), (2, "2027-01-01", 7),
                                      (3, "2027-01-01", 550), (5, "2027-01-01", 620)])

    def test_interrupted_same_day_creation_preserves_frozen_baseline(self):
        db = Database()
        db.sync(totals=(100,))
        db.writes.clear()
        db.stop = ("after", 3)
        with self.assertRaises(PowerLoss):
            db.sync("2027-01-01T14:00", (100, 930, 480))
        self.assertEqual(db.writes[-1], ("POST", "games"))
        self.assertEqual(db.daily(), [])
        db.stop = None
        db.sync("2027-01-02T05:20", (100, 937, 525))
        self.assertEqual(db.writes.count(("POST", "games")), 2)
        self.assertEqual(db.daily(), [(2, "2027-01-01", 7), (3, "2027-01-01", 525)])
        self.assertEqual(status(db, 3), ("Success", 0))
        self.assertEqual(status(db, 4), ("Success", 0))

    def test_pre_upgrade_blank_baseline_has_no_history(self):
        for same_day in (False, True):
            for first in (480, 930):
                db = Database()
                db.add("games", m.build_game_properties(game(2, first), False))
                db.tables["games"]["games-2"].update(TotalPlaytimeMinutes={"number": None},
                                                     UnrecordPlaytimeMinutes={"number": None})
                when = "2026-12-31T17:00" if same_day else "2027-01-01T05:20"
                db.stop = ("after", 1)
                with self.assertRaises(PowerLoss):
                    db.sync(when, (100, first))
                self.assertIsNone(sp.decode_plan(db.blocks["log-2"])["changes"][0]["before"])
                db.stop = None
                db.sync(when, (100, first))
                self.assertEqual(status(db), ("Success", 0))
                self.assertEqual(len(db.tables["games"]), 2)
                self.assertEqual(len(db.daily()), int(first == 480 and not same_day))
                db.sync("2027-01-02T05:20", (100, first + 7))
                self.assertEqual(sum(r[2] for r in db.daily()), 487 if first == 480 else 7)

    def test_blank_total_with_prior_history_requires_review(self):
        db = Database()
        db.tables["games"]["games-1"].update(TotalPlaytimeMinutes={"number": None},
                                             UnrecordPlaytimeMinutes={"number": None})
        db.add("daily", m.build_playtime_properties(game(1, 100), 50, "2026-12-30", "games-1"))
        with self.assertRaisesRegex(m.Conflict, "existing history"):
            db.sync(totals=(160,))
        self.assertFalse(db.writes)

    def test_scope_excludes_tokens_and_skips_empty_repeat(self):
        db = Database()
        db.sync()
        db.cfg.steam_api_key = db.cfg.notion_api_key = "rotated"
        db.sync()
        self.assertFalse(db.blocks["log-3"])
        for attr in ("steam_id64", "notion_period_data_source_id"):
            original = getattr(db.cfg, attr)
            setattr(db.cfg, attr, "other")
            before = len(db.writes)
            with self.assertRaises(m.ScopeConflict):
                db.sync("2027-01-02T05:20")
            self.assertEqual(len(db.writes), before)
            setattr(db.cfg, attr, original)

    def test_same_source_twice_refused_before_writes(self):
        db = Database(False)
        db.cfg.notion_game_data_source_id = db.cfg.notion_playtime_data_source_id
        with self.assertRaises(m.Conflict):
            db.sync()
        self.assertFalse(db.writes)

    def test_empty_log_does_not_reinitialize_existing_data(self):
        for table in ("games", "daily", "period", "summary", "log"):
            db = Database(False)
            if table == "log":
                db.tables[table] = Database().tables[table]
            elif table == "games":
                db.tables[table] = Database().tables[table]
            else:
                db.add(table, {})
            with self.assertRaises(m.Conflict):
                db.sync()
            self.assertFalse(db.writes)

    def test_formula_loss_does_not_zero_valid_count(self):
        db = Database()
        row = db.tables["games"]["games-1"]
        row["BuyYear"] = {"formula": {"type": "string", "string": "2026"}}
        db.sync(totals=(120,))
        self.assertEqual(db.tables["summary"]["summary-1"]["NewGameNum"]["number"], 1)
        del row["BuyYear"]
        db.sync(totals=(120,))
        self.assertEqual(db.tables["summary"]["summary-1"]["NewGameNum"]["number"], 1)
        self.assertGreater(status(db, 3)[1], 0)

    def test_user_fields_and_private_logs(self):
        db = Database()
        row = db.tables["games"]["games-1"]
        row["个人评价"] = m.build_rich_text_property("privateNote")
        db.sync(steam=[game(1, 130), game(4171850, 171)])
        self.assertEqual(row["个人评价"], m.build_rich_text_property("privateNote"))
        for token in ("4171850", "privateNote", "Game 1", "games-1", "daily-1", "fake"):
            self.assertNotIn(token, db.output.getvalue())
        self.assertIn("plan=2 item=1/2", db.output.getvalue())


class InputTest(Offline):
    def test_owned_schema(self):
        good = {"appid": 33, "playtime_forever": 0, "name": "demo"}
        for data in ({}, {"game_count": 0}, {"game_count": 0, "games": []},
                     {"game_count": 2, "games": [good]}, {"game_count": 2, "games": [good, good]},
                     {"game_count": 1, "games": [{"appid": 33}]},
                     *({"game_count": 1, "games": [{**good, key: value}]}
                       for key in ("appid", "playtime_forever") for value in (-1, None, "5", 0.5, True))):
            with patch.object(m, "send_http_request", return_value=result({"response": data})):
                self.assertIsNone(m.fetch_owned_steam_game_list(Database().cfg))
        with patch.object(m, "send_http_request", return_value=result(
                {"response": {"game_count": 1, "games": [good]}})):
            self.assertEqual(m.fetch_owned_steam_game_list(Database().cfg)[0].total_playtime_minutes, 0)
        with patch.object(m, "send_http_request", return_value=result({"response": {"total_count": 0}})):
            self.assertEqual(m.fetch_recent_steam_game_list(Database().cfg), [])

    def test_owned_required_and_large_drop_rechecked(self):
        cfg = Database().cfg
        with patch.object(m, "fetch_owned_steam_game_list", return_value=None), self.assertRaises(m.Unconfirmed):
            m.fetch_steam_game_list(cfg)
        with patch.object(m, "fetch_owned_steam_game_list", side_effect=[[game(1, 123)], [game(2, 123)]]), \
                patch.object(m, "fetch_recent_steam_game_list", return_value=[]), self.assertRaises(m.Unconfirmed):
            m.fetch_steam_game_list(cfg, previous_count=744)

    def test_recent_failure_keeps_owned_and_extra_recent_flags(self):
        db = Database()
        db.add("games", m.build_game_properties(game(2, 200), True, 0))
        old = m.parse_game_rows(db.cfg, [{"id": k, "properties": v} for k, v in db.tables["games"].items()])
        with patch.object(m, "fetch_owned_steam_game_list", return_value=[game(1, 130)]), \
                patch.object(m, "fetch_recent_steam_game_list", return_value=None):
            games, ok = m.fetch_steam_game_list(db.cfg, games=old)
            self.assertFalse(ok)
            with self.assertRaises(m.Unconfirmed):
                m.fetch_steam_game_list(db.cfg, initial=True)
        db.sync(steam=games, recent_ok=ok)
        self.assertEqual([p["RecentPlayedTimeMinutes"]["number"] for p in db.tables["games"].values()], [100, 200])
        self.assertFalse(sp.decode_plan(db.blocks["log-2"])["clear_recent"])

    def test_achievements_keep_unknown_separate_from_zero(self):
        db = Database()
        for stats in ({"success": False}, {"success": True}, {"success": True, "achievements": [{}]},
                      {"success": True, "achievements": [{"achieved": False}]}):
            with patch.object(m, "send_http_request", return_value=result({"playerstats": stats})):
                self.assertIsNone(m.fetch_game_achievement_info(db.cfg, game(1, 0)))
        with patch.object(m, "send_http_request", return_value=result(
                {"playerstats": {"success": True, "achievements": []}})):
            self.assertEqual(m.fetch_game_achievement_info(db.cfg, game(1, 0)), m.AchievementInfo(0, 0))
        current = game(1, 140)
        current.achievement_info = None
        db.sync(steam=[current])
        self.assertEqual(db.tables["games"]["games-1"]["AchievedAchievement"]["number"], 3)

    def test_shared_wait_budget_and_limit(self):
        def missing():
            return None
        for _ in range(4):
            with self.assertRaises(m.Unconfirmed):
                m.reread("VISIBILITY", missing)
        self.assertEqual(self.sleep.call_args_list, [call(2), call(5), call(10)] * 3 + [call(2), call(5)])
        failure = Mock(status_code=429, headers={"Retry-After": "30"})
        failure.json.return_value = {}
        with patch.object(m.requests, "request", return_value=failure) as request:
            for url in ("pages/test", "blocks/test"):
                with self.assertRaises(m.RateLimited):
                    m.send_http_request("GET", "https://api.notion.com/v1/" + url)
        self.assertEqual(request.call_count, 1)

    def test_final_cursor_and_incomplete_results_never_pass(self):
        for page in ({"results": [1]}, {"results": None}, {"request_status": {"type": "incomplete"}},
                     {"has_more": 0}, {"next_cursor": "orphan"}, {"has_more": True},
                     {"has_more": True, "next_cursor": "loop"}):
            invalid = {"results": [], "has_more": False, **page}
            for module in (tools, m):
                with self.subTest(module=module.__name__, page=page), \
                        patch.object(module, "notion_request", return_value=result(invalid)), self.assertRaises(ValueError):
                    module.query_all_notion_pages(Database().cfg, "test")

    def test_relation_pagination(self):
        db = Database()
        row = {"id": "games-1", "properties": db.tables["games"]["games-1"]}
        row["properties"]["MonthSummaryRelation"] = {"id": "p", "has_more": True, "relation": [{"id": "a"}]}
        pages = [result({"results": [{"relation": {"id": "a"}}], "has_more": True, "next_cursor": "next"}),
                 result({"results": [{"relation": {"id": "b"}}], "has_more": False})]
        with patch.object(m, "send_http_request", side_effect=pages):
            game = m.parse_game_rows(db.cfg, [row])[1]
            m.complete_game_links(db.cfg, game)
            self.assertEqual(game.month_summary_page_id_list, ["a", "b"])


class MaintenanceTest(Offline):
    def setUp(self):
        super().setUp()
        self.db = Database()
        props = self.db.tables["games"]["games-1"]
        for prefix in ("Buy", "Complete", "FullAchievement"):
            for suffix in ("Year", "Month"):
                props[prefix + suffix] = {"formula": {"type": "string", "string": ""}}
        self.db.sync(totals=(160,))
        self.db.writes.clear()
        self.cfg = tools.NotionConfig("fake", "test", game_data_source_id="games",
                                      playtime_data_source_id="daily", period_data_source_id="period",
                                      summary_data_source_id="summary")

    def test_maintenance_pending_missing_ambiguous_inputs(self):
        for case in ("missing", "pending", "orphan", "mistyped", "duplicate", "incomplete", "relation"):
            db = deepcopy(self.db)
            if case == "pending":
                db.tables["log"]["log-2"]["Status"]["select"]["name"] = "Running"
            elif case == "orphan":
                db.tables["daily"].clear()
            elif case == "mistyped":
                db.tables["summary"]["summary-2"]["Type"]["select"]["name"] = "Year"
            elif case == "duplicate":
                db.add("period", db.tables["period"]["period-1"])
            elif case == "relation":
                db.tables["daily"]["daily-1"]["GameLogRelation"] = m.build_relation_property("wrong")

            def request(method, url, **kwargs):
                response = db.request(method, url, **kwargs)
                if case == "incomplete" and "/daily/query" in url:
                    response.data["request_status"] = {"type": "incomplete"}
                return response

            env = {"NOTION_SYNC_LOG_DATA_SOURCE_ID": ""} if case == "missing" else {}
            with self.subTest(case=case), patch.dict(os.environ, env), \
                    patch.object(tools, "send_http_request", side_effect=request), self.assertRaises(ValueError):
                tools.run_rebuild_derived_stats(self.cfg)
            self.assertFalse(db.writes)

    def test_link_repair_never_replaces_conflicting_link_or_runs_during_sync(self):
        db = self.db
        cfg = tools.NotionConfig("fake", "test", game_data_source_id="games", playtime_data_source_id="daily")
        row = db.tables["daily"]["daily-1"]
        row["GameLogRelation"] = m.build_relation_property("another-game")
        with patch.object(tools, "send_http_request", side_effect=db.request):
            with self.assertRaisesRegex(ValueError, "conflicts"):
                tools.run_repair_relations(cfg)
            row["GameLogRelation"] = {"relation": []}
            log = db.tables["log"]["log-2"]
            log["Status"]["select"]["name"] = "Running"
            with self.assertRaisesRegex(ValueError, "unfinished"):
                tools.run_repair_relations(cfg)
            self.assertFalse(db.writes)
            log["Status"]["select"]["name"] = "Success"
            tools.run_repair_relations(cfg)
            tools.run_repair_relations(cfg)
        self.assertEqual(db.writes, [("PATCH", "daily")])

    def test_maintenance_skips_unavailable_formula(self):
        db = self.db
        db.tables["summary"]["summary-1"]["NewGameNum"] = {"number": 7}
        del db.tables["games"]["games-1"]["BuyYear"]
        with patch.object(tools, "send_http_request", side_effect=db.request):
            tools.run_rebuild_derived_stats(self.cfg)
        self.assertEqual(db.tables["summary"]["summary-1"]["NewGameNum"]["number"], 7)

    def test_invalid_update_index_cannot_authorize_maintenance(self):
        db = self.db
        db.tables["log"]["log-1"]["Index"] = db.tables["log"]["log-2"]["Index"]
        with patch.object(tools, "send_http_request", side_effect=db.request), self.assertRaises(ValueError):
            tools.run_rebuild_derived_stats(self.cfg)
        self.assertFalse(db.writes)

    def test_confirmed_manual_change_in_rebuild(self):
        self.db.tables["daily"]["daily-1"]["DeltaMinutes"]["number"] = 40
        with patch.object(tools, "send_http_request", self.db.request):
            self.cfg.dry_run = True
            tools.run_rebuild_derived_stats(self.cfg)
            self.assertFalse(self.db.writes)
            self.cfg.dry_run = False
            tools.run_rebuild_derived_stats(self.cfg)
        self.assertEqual(totals(self.db, "summary"), [40, 40])
        self.assertEqual(totals(self.db, "period"), [40, 40])

    def test_maintenance_create_unclear_never_reposts(self):
        for failure in (m.requests.ReadTimeout(), Mock(status_code=503)):
            with patch.object(m.requests, "request", side_effect=[failure]) as send:
                response = tools.send_http_request("POST", "https://api.notion.com/v1/pages")
                self.assertFalse(response.ok)
                self.assertEqual(send.call_count, 1)
