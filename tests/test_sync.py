"""Run the real sync against an in-memory Notion API. No credentials or network."""
import io
import os
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

import main as m
import sync_plan


class PowerLoss(BaseException):
    pass


def stamp(value):
    return datetime.fromisoformat(value + "+08:00")


def game(app, minutes):
    return m.SteamGame(app, f"Game {app}", minutes, 1, minutes, "https://example.org",
                       None, None, m.AchievementInfo(5, 3))


def normalize(props):
    props = deepcopy(props)
    for value in props.values():
        for key in ("title", "rich_text"):
            for part in value.get(key, []):
                part["plain_text"] = part["text"]["content"]
    return props


def matches(props, condition):
    if not condition:
        return True
    if "and" in condition:
        return all(matches(props, sub) for sub in condition["and"])
    prop = condition["property"]
    kind = next(k for k in condition if k != "property")
    op, target = next(iter(condition[kind].items()))
    if kind == "number":
        val = m.get_notion_number(props, prop)
    elif kind == "select":
        val = m.get_notion_select_name(props, prop)
    elif kind == "date":
        val = props[prop]["date"]["start"]
    elif kind == "title":
        val = m.get_notion_title(props, prop)
    else:
        val = m.get_notion_rich_text(props, prop)
    if op == "equals":
        return val == target
    if op == "on_or_after":
        return val >= target
    if op == "before":
        return val < target
    raise AssertionError(condition)


class Database:
    def __init__(self, initialized=True):
        self.cfg = m.Config("fake", "100", "fake", "games", "daily", "period", "summary", "log", "test")
        self.tables = {k: {} for k in ("games", "daily", "period", "summary", "log")}
        self.blocks = {}
        self.writes = []
        self.reads = []
        self.output = io.StringIO()
        self.stop = None
        self.fail_query = None
        if initialized:
            self.add("games", m.build_game_properties(game(1, 100), True, 100))
            self.add("log", m.build_sync_log_properties(
                "1", stamp("2026-12-31T05:20"), "Daily", "Success", m.SyncStats(), 1, 1))

    def add(self, table, props):
        key = table + "-" + str(len(self.tables[table]) + 1)
        self.tables[table][key] = normalize(props)
        return key

    def request(self, method, url, *, json_body=None, **kwargs):
        path = url.split("/v1/")[1].split("/")
        if path[0] == "blocks" and path[-1] != "children":
            block = next(b for blocks in self.blocks.values() for b in blocks if b.get("id") == path[1])
            if method == "PATCH":
                self.writes.append((method, "progress"))
                if self.stop == ("before", len(self.writes)):
                    raise PowerLoss
                block["code"].update(deepcopy(json_body["code"]))
                if self.stop == ("after", len(self.writes)):
                    raise PowerLoss
                if self.stop == ("timeout", len(self.writes)):
                    return m.RequestResult(False, {}, None, "timeout")
            return m.RequestResult(True, deepcopy(block), 200, "")
        if path[-1] in ("query", "children"):
            self.reads.append(path[1])
            if path[-1] == "query":
                if path[1] == self.fail_query:
                    return m.RequestResult(False, {}, 401, "unauthorized")
                results = [{"id": k, "properties": p} for k, p in self.tables[path[1]].items()
                           if matches(p, json_body.get("filter"))]
            else:
                results = self.blocks.get(path[1], [])
            return m.RequestResult(True, {"results": deepcopy(results), "has_more": False, "next_cursor": None}, 200, "")
        assert path[0] == "pages"
        props = json_body["properties"]
        table = json_body["parent"]["data_source_id"] if method == "POST" else path[1].split("-")[0]
        self.writes.append((method, table))
        if self.stop == ("before", len(self.writes)):
            raise PowerLoss
        if method == "POST":
            key = self.add(table, props)
            self.blocks[key] = deepcopy(json_body.get("children", []))
            for i, block in enumerate(self.blocks[key]):
                block["id"] = f"{key}-block-{i}"
        else:
            key = path[1]
            self.tables[table][key].update(normalize(props))
        if self.stop == ("after", len(self.writes)):
            raise PowerLoss
        if self.stop == ("timeout", len(self.writes)):
            return m.RequestResult(False, {}, None, "timeout after commit")
        return m.RequestResult(True, {"id": key}, 200, "")

    def sync(self, when="2027-01-01T05:20", totals=(160, 30, 620), steam=None, recent_ok=True):
        if steam is None and totals is not None:
            steam = [game(i + 1, t) for i, t in enumerate(totals)]
        with redirect_stdout(self.output), patch.object(m.time, "sleep"), patch.object(m.requests.sessions.Session, "request",
                side_effect=AssertionError("Network not allowed")), patch.multiple(
                m, load_config=lambda: self.cfg, get_beijing_now=lambda: stamp(when),
                send_http_request=self.request, fetch_steam_game_list=lambda _, **kw: (steam, recent_ok) if steam is not None else None,
                ensure_header_image_url=lambda *args: None, update_game_achievement_info_list=lambda *args: None):
            m.run_sync()

    def resolve_interrupted_create(self):
        """Simulate operator verification in the marker-before-POST power-loss window only."""
        if self.writes[-1] not in (("PATCH", "progress"), ("POST", "daily"), ("POST", "games")):
            return
        log_id = next(reversed(self.tables["log"]))
        if not self.blocks.get(log_id):
            return
        plan, progress = sync_plan.decode_record(self.blocks[log_id])
        if not progress or not progress["started"]:
            return
        operations = []
        for change in plan["changes"]:
            if not change["id"]:
                operations.append(("games", change))
            if change["delta"]:
                operations.append(("daily", change))
        table, change = operations[progress["started"] - 1]
        game = m.planned_game(change)
        game_id = next((key for key, props in self.tables["games"].items()
                        if props["AppID"]["number"] == game.app_id), None)
        if table == "games" and not game_id:
            self.add(table, m.build_game_properties(game, True, change["unrecord"]))
        if table == "daily" and not any(a == game.app_id and d == plan["record_date"] for a, d, _ in self.daily()):
            self.add(table, m.build_playtime_properties(game, change["delta"], plan["record_date"], game_id))

    def daily(self):
        return sorted((p["AppID"]["number"], p["Date"]["date"]["start"], p["DeltaMinutes"]["number"])
                      for p in self.tables["daily"].values())

    def result(self):
        return {k: v for k, v in self.tables.items() if k != "log"}


class RecoveryTest(unittest.TestCase):
    encoding = "plain"

    def setUp(self):
        env = patch.dict(os.environ, {"SYNC_EXPECTED_DATE": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_every_write(self):
        reference = Database()
        reference.sync()
        header = reference.blocks["log-2"][0]["code"]["rich_text"][0]["text"]["content"].splitlines()[0]
        self.assertEqual(header, sync_plan.HEADER + self.encoding)
        self.assertEqual(reference.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])
        self.assertEqual([p["TotalPlayTimeMinutes"]["number"] for p in reference.tables["summary"].values()], [90, 90])
        self.assertEqual(len(reference.tables["period"]), 4)
        self.assertEqual(reference.tables["games"]["games-3"]["UnrecordPlaytimeMinutes"]["number"], 620)
        for pos in range(1, len(reference.writes) + 1):
            for cut in ("before", "after", "timeout"):
                with self.subTest(pos=pos, step=reference.writes[pos - 1], cut=cut):
                    db = Database()
                    db.stop = (cut, pos)
                    if cut == "timeout":
                        # A committed write can be confirmed in the original run.
                        try:
                            db.sync()
                        except m.Unconfirmed:
                            pass
                    else:
                        with self.assertRaises(PowerLoss):
                            db.sync()
                        db.resolve_interrupted_create()
                    db.stop = None
                    db.sync()
                    db.sync()
                    self.assertEqual(db.result(), reference.result())
                    logs = [p for p in db.tables["log"].values()
                            if p["Mode"]["select"]["name"] == "Daily" and p["Index"]["title"][0]["plain_text"] != "1"]
                    self.assertEqual(len(logs), 1)
                    self.assertEqual(logs[0]["Status"]["select"]["name"], "Success")
                    self.assertEqual(logs[0]["CreatedPlaytimeRecordNum"]["number"], 2)

    def test_changed_steam_while_pending(self):
        reference = Database()
        reference.sync()
        for pos in range(1, len(reference.writes) + 1):
            for same_day in (True, False):
                with self.subTest(pos=pos, same_day=same_day):
                    db = Database()
                    db.stop = ("after", pos)
                    with self.assertRaises(PowerLoss):
                        db.sync()
                    db.stop = None
                    db.resolve_interrupted_create()
                    if same_day:
                        db.sync("2027-01-01T14:00", (190, 120, 720))
                        self.assertEqual(db.daily(), reference.daily())
                        self.assertEqual(db.tables["games"]["games-1"]["TotalPlaytimeMinutes"]["number"], 160)
                    db.sync("2027-01-02T05:20", (190, 120, 720))
                    self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (1, "2027-01-01", 30),
                                                  (2, "2026-12-31", 30), (2, "2027-01-01", 90),
                                                  (3, "2027-01-01", 100)])
                    totals = {m.get_notion_title(p, "Period"): p["TotalPlayTimeMinutes"]["number"]
                              for p in db.tables["summary"].values()}
                    self.assertEqual(totals, {"2026": 90, "2026-12": 90, "2027": 220, "2027-01": 220})

    def test_initial_and_threshold(self):
        db = Database(False)
        db.stop = ("after", 2)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 0))
        db.stop = None
        db.sync(totals=(120, 0))
        self.assertEqual(db.daily(), [])
        db.sync("2027-01-02T05:20", (120, 620, 480, 481))
        self.assertEqual(db.daily(), [(1, "2027-01-01", 20), (2, "2027-01-01", 620), (3, "2027-01-01", 480)])
        self.assertEqual(db.tables["games"]["games-4"]["UnrecordPlaytimeMinutes"]["number"], 481)

    def test_partial_history_and_optional_tables(self):
        db = Database()
        db.cfg.notion_period_data_source_id = ""
        db.cfg.notion_summary_data_source_id = ""
        db.sync()
        db.sync("2027-01-02T05:20", (160, 30, 620))
        self.assertEqual(len(db.daily()), 2)
        self.assertEqual(db.tables["period"], {})

    def test_pending_must_be_verified(self):
        db = Database()
        db.stop = ("after", 1)
        with self.assertRaises(PowerLoss):
            db.sync()
        db.blocks["log-2"][0]["code"]["rich_text"][0]["text"]["content"] = "damaged"
        with self.assertRaises(ValueError):
            db.sync()
        self.assertTrue(all(t == "log" for _, t in db.writes))

    def test_bad_first_readback_never_writes_games(self):
        db = Database()
        original = db.request

        def corrupt(method, url, **kwargs):
            result = original(method, url, **kwargs)
            if url.endswith("/children") and result.data["results"]:
                result.data["results"][0]["code"]["rich_text"][0]["text"]["content"] += "!"
            return result

        with patch.object(db, "request", side_effect=corrupt), self.assertRaisesRegex(ValueError, "checksum"):
            db.sync()
        self.assertEqual(db.writes, [("POST", "log"), ("PATCH", "log")])
        self.assertEqual(db.tables["log"]["log-2"]["ErrorNum"]["number"], 1)
        self.assertEqual(db.tables["log"]["log-2"]["Status"]["select"]["name"], "Running")
        db.sync()
        self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])

    def test_failed_query_and_invalid_log(self):
        db = Database()
        db.fail_query = "log"
        with self.assertRaises(RuntimeError):
            db.sync()
        db.fail_query = None
        db.tables["log"]["log-1"]["DateTime"] = {"date": None}
        with self.assertRaises(ValueError):
            db.sync()
        self.assertFalse(db.writes)
        for bad in ({}, {"results": []}, {"results": [], "has_more": True},
                    {"results": [], "has_more": False, "request_status": {"type": "incomplete"}}):
            with patch.object(m, "notion_request", return_value=m.RequestResult(True, bad, 200, "")):
                with self.assertRaises(ValueError):
                    m.load_sync_log_state(db.cfg)

    def test_conflict_keeps_plan(self):
        db = Database()
        db.stop = ("after", 4)
        with self.assertRaises(PowerLoss):
            db.sync()
        db.tables["daily"]["daily-1"]["DeltaMinutes"]["number"] = 45
        with self.assertRaises(ValueError):
            db.sync()
        self.assertEqual(db.daily(), [(1, "2026-12-31", 45)])
        self.assertEqual(db.tables["log"]["log-2"]["Status"]["select"]["name"], "Running")

    def test_summary_source_failure_never_zeros_counts(self):
        db = Database()
        db.sync()
        db.fail_query = "period"
        db.sync()
        self.assertGreater(db.tables["log"]["log-3"]["ErrorNum"]["number"], 0)
        self.assertEqual(db.tables["summary"]["summary-1"]["TotalPlayTimeMinutes"]["number"], 90)

    def test_second_interruption_during_recovery(self):
        ref = Database()
        ref.sync()
        for first in range(1, len(ref.writes)):
            db = Database()
            db.stop = ("after", first)
            with self.assertRaises(PowerLoss):
                db.sync()
            db.resolve_interrupted_create()
            trial = deepcopy(db)
            trial.stop = None
            trial.sync()
            for second in range(first + 1, len(trial.writes) + 1):
                with self.subTest(first=first, second=second):
                    resumed = deepcopy(db)
                    resumed.stop = ("after", second)
                    with self.assertRaises(PowerLoss):
                        resumed.sync()
                    resumed.resolve_interrupted_create()
                    resumed.stop = None
                    resumed.sync()
                    self.assertEqual(resumed.result(), ref.result())

    def test_existing_month_and_year_with_manual_history(self):
        db = Database()
        db.sync()
        db.sync("2027-01-02T05:20", (180, 30, 620))
        db.add("daily", m.build_playtime_properties(game(1, 181), 1, "2027-01-01", "games-1"))
        db.writes.clear()
        ref = deepcopy(db)
        ref.sync("2027-01-03T05:20", (190, 30, 620))
        self.assertEqual(ref.tables["period"]["period-5"]["PlayTimeMinutes"]["number"], 31)
        self.assertEqual(ref.tables["period"]["period-6"]["PlayTimeMinutes"]["number"], 31)
        self.assertEqual(ref.tables["summary"]["summary-3"]["TotalPlayTimeMinutes"]["number"], 31)
        for pos in range(1, len(ref.writes) + 1):
            with self.subTest(pos=pos):
                interrupted = deepcopy(db)
                interrupted.stop = ("after", pos)
                with self.assertRaises(PowerLoss):
                    interrupted.sync("2027-01-03T05:20", (190, 30, 620))
                interrupted.resolve_interrupted_create()
                interrupted.stop = None
                interrupted.sync("2027-01-03T06:20", (190, 30, 620))
                self.assertEqual(interrupted.result(), ref.result())

    def test_missing_steam_game_during_recovery(self):
        db = Database()
        db.stop = ("after", 1)
        with self.assertRaises(PowerLoss):
            db.sync()
        db.stop = None
        db.sync(totals=(190,))
        self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])
        self.assertEqual(db.tables["games"]["games-3"]["UnrecordPlaytimeMinutes"]["number"], 620)

    def test_duplicate_conflicting_and_misrouted(self):
        for kind in ("duplicate", "scope", "manual", "malformed"):
            with self.subTest(kind=kind):
                db = Database()
                db.stop = ("after", 4)
                with self.assertRaises(PowerLoss):
                    db.sync()
                if kind == "duplicate":
                    db.add("daily", db.tables["daily"]["daily-1"])
                elif kind == "scope":
                    db.cfg.steam_id64 = "999"
                elif kind == "manual":
                    db.tables["games"]["games-1"]["TotalPlaytimeMinutes"]["number"] = 175
                else:
                    db.tables["log"]["log-2"]["Index"] = {"title": []}
                with self.assertRaises(ValueError):
                    db.sync()
                self.assertTrue(all(table == "log" for _, table in db.writes[4:]))

    def test_expected_date_and_legacy_log(self):
        db = Database()
        with patch.dict(os.environ, {"SYNC_EXPECTED_DATE": "2026-12-31"}):
            with self.assertRaises(RuntimeError):
                db.sync()
        self.assertFalse(db.writes)
        db.tables["log"]["log-1"]["Status"]["select"]["name"] = "CompletedWithErrors"
        db.sync()
        self.assertEqual(len(db.daily()), 2)

    def test_importance_of_480_minute_boundary_on_replay(self):
        db = Database()
        db.stop = ("after", 2)
        with self.assertRaises(PowerLoss):
            db.sync(totals=(100, 480, 481))
        db.stop = None
        db.resolve_interrupted_create()
        db.sync(totals=(100, 580, 581))
        self.assertEqual(db.daily(), [(2, "2026-12-31", 480)])
        self.assertEqual(db.tables["games"]["games-3"]["UnrecordPlaytimeMinutes"]["number"], 481)
        db.sync("2027-01-02T05:20", (100, 580, 581))
        self.assertEqual(db.daily(), [(2, "2026-12-31", 480), (2, "2027-01-01", 100), (3, "2027-01-01", 100)])

    def test_truncated_query_after_writes(self):
        db = Database()
        original = db.request

        def stale(method, url, **kwargs):
            result = original(method, url, **kwargs)
            if "/period/query" in url and not kwargs["json_body"].get("filter"):
                result.data["results"].pop()
            return result

        with patch.object(db, "request", side_effect=stale):
            db.sync()
        self.assertEqual(db.tables["log"]["log-2"]["Status"]["select"]["name"], "Success")
        self.assertGreater(db.tables["log"]["log-2"]["ErrorNum"]["number"], 0)
        db.sync()
        self.assertEqual(len(db.daily()), 2)

    def test_missing_period_link_warns_and_is_repaired(self):
        db = Database()
        original = db.request

        def drop_link(method, url, **kwargs):
            result = original(method, url, **kwargs)
            if method == "POST" and url.endswith("/pages") and result.data["id"].startswith("period-"):
                del db.tables["period"][result.data["id"]]["SummaryRelation"]
            return result

        with patch.object(db, "request", side_effect=drop_link):
            db.sync()
        self.assertEqual(db.tables["log"]["log-2"]["Status"]["select"]["name"], "Success")
        self.assertGreater(db.tables["log"]["log-2"]["ErrorNum"]["number"], 0)
        db.sync()
        self.assertEqual(len(db.tables["period"]), 4)
        self.assertEqual(db.daily(), [(1, "2026-12-31", 60), (2, "2026-12-31", 30)])
        for props in db.tables["period"].values():
            self.assertEqual(len(props["SummaryRelation"]["relation"]), 1)

    def test_pending_plan_on_later_log_page(self):
        db = Database()
        db.stop = ("after", 1)
        with self.assertRaises(PowerLoss):
            db.sync()
        db.stop = None
        first = m.RequestResult(True, {"results": [], "has_more": True, "next_cursor": "next"}, 200, "")
        last = db.request("POST", "https://api.notion.com/v1/data_sources/log/query", json_body={})
        with patch.object(m, "notion_request", side_effect=[first, last]) as query:
            self.assertEqual(m.load_sync_log_state(db.cfg).pending_page_id, "log-2")
            self.assertEqual(query.call_args.kwargs["json_body"]["start_cursor"], "next")
        with patch.object(m, "notion_request", side_effect=[first, m.RequestResult(False, {}, 503, "")]):
            with self.assertRaises(RuntimeError):
                m.load_sync_log_state(db.cfg)
        self.assertEqual(len(db.writes), 1)

    def test_limit_refusal_precedes_business_writes(self):
        db = Database()
        with patch.object(sync_plan, "MAX_BYTES", 300):
            with self.assertRaisesRegex(ValueError, "exceeds"):
                db.sync()
        self.assertFalse(db.writes)

    def test_lost_create_response_is_not_reposted(self):
        with patch.object(m.requests, "request", side_effect=m.requests.ReadTimeout()) as post:
            result = m.send_http_request("POST", "https://api.notion.com/v1/pages", json_body={})
            self.assertFalse(result.ok)
            self.assertEqual(post.call_count, 1)

    def test_committed_503_response_reads_saved_page(self):
        from unittest.mock import Mock
        failed = Mock(status_code=503)
        failed.json.return_value = {"additional_data": {"committed_resource_id": "saved"}}
        saved = Mock(status_code=200)
        saved.json.return_value = {"id": "saved"}
        with patch.object(m.requests, "request", side_effect=[failed, saved]) as requests:
            result = m.send_http_request("POST", "https://api.notion.com/v1/pages", json_body={})
            self.assertEqual(result.data["id"], "saved")
            self.assertEqual([c.kwargs["method"] for c in requests.call_args_list], ["POST", "GET"])


class CompressedRecoveryTest(RecoveryTest):
    encoding = "zlib+base64"

    def setUp(self):
        super().setUp()
        # Force the small fixture to take the real compression path, including progress.
        original = sync_plan.request_size
        def size(body):
            if "children" in body and sync_plan.block_text(body["children"][0]).startswith(sync_plan.HEADER + "plain"):
                return max(original(body), sync_plan.MAX_BYTES + 1)
            return original(body)
        self.enterContext(patch.object(sync_plan, "request_size", size))


if __name__ == "__main__":
    unittest.main()
