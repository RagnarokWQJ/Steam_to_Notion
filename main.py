"""Synchronize Steam owned game playtime data to Notion data sources."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
from dataclasses import asdict, dataclass, field
from datetime import date
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Any
from typing import Optional

import requests

import notion_tools
import sync_plan
from notion_tools import get_notion_relation_id_list


NOTION_VERSION_DEFAULT = "2025-09-03"
REQUEST_TIMEOUT_SECONDS = 30
MAX_RETRY_COUNT = 3
RETRY_STATUS_CODE_SET = {429, 500, 502, 503, 504}
BEIJING_TIMEZONE = timezone(timedelta(hours=8))
ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME = "STEAM_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS"
ACHIEVEMENT_MAX_WORKER_ENV_NAME = "STEAM_ACHIEVEMENT_MAX_WORKERS"
DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS = 0.2
DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT = 5
NEW_GAME_UNRECORDED_PLAYTIME_THRESHOLD_MINUTES = 8 * 60
GAME_LOG_RELATION_PROPERTY_NAME = "GameLogRelation"
PERIOD_RELATION_PROPERTY_NAME = "PeriodRelation"
SUMMARY_RELATION_PROPERTY_NAME = "SummaryRelation"
MONTH_SUMMARY_RELATION_PROPERTY_NAME = "MonthSummaryRelation"
YEAR_SUMMARY_RELATION_PROPERTY_NAME = "YearSummaryRelation"
PLAYED_YEAR_PROPERTY_NAME = "PlayedYear"
PLAYED_MONTH_PROPERTY_NAME = "PlayedMonth"
RECENT_PLAYED_PROPERTY_NAME = "RecentPlayed"
RECENT_PLAYED_TIME_MINUTES_PROPERTY_NAME = "RecentPlayedTimeMinutes"
BUY_YEAR_PROPERTY_NAME = "BuyYear"
BUY_MONTH_PROPERTY_NAME = "BuyMonth"
COMPLETE_YEAR_PROPERTY_NAME = "CompleteYear"
COMPLETE_MONTH_PROPERTY_NAME = "CompleteMonth"
FULL_ACHIEVEMENT_YEAR_PROPERTY_NAME = "FullAchievementYear"
FULL_ACHIEVEMENT_MONTH_PROPERTY_NAME = "FullAchievementMonth"
NEW_GAME_NUM_PROPERTY_NAME = "NewGameNum"
COMPLETE_GAME_NUM_PROPERTY_NAME = "CompleteGameNum"
FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME = "FullAchievementGameNum"
PLAYED_GAME_NUM_PROPERTY_NAME = "PlayedGameNum"
TOTAL_PLAYTIME_MINUTES_PROPERTY_NAME = "TotalPlayTimeMinutes"
SYNC_LOG_INDEX_PROPERTY_NAME = "Index"
SYNC_LOG_DATETIME_PROPERTY_NAME = "DateTime"
SYNC_LOG_MODE_PROPERTY_NAME = "Mode"
SYNC_LOG_STATUS_PROPERTY_NAME = "Status"
SYNC_LOG_STEAM_GAME_NUM_PROPERTY_NAME = "SteamGameNum"
SYNC_LOG_NOTION_GAME_NUM_PROPERTY_NAME = "NotionGameNum"
SYNC_LOG_CREATED_GAME_NUM_PROPERTY_NAME = "CreatedGameNum"
SYNC_LOG_UPDATED_GAME_NUM_PROPERTY_NAME = "UpdatedGameNum"
SYNC_LOG_UNCHANGED_GAME_NUM_PROPERTY_NAME = "UnchangedGameNum"
SYNC_LOG_CREATED_PLAYTIME_RECORD_NUM_PROPERTY_NAME = "CreatedPlaytimeRecordNum"
SYNC_LOG_SKIPPED_EXTRA_NOTION_GAME_NUM_PROPERTY_NAME = "SkippedExtraNotionGameNum"
SYNC_LOG_ERROR_NUM_PROPERTY_NAME = "ErrorNum"
PERIOD_TYPE_YEAR = "Year"
PERIOD_TYPE_MONTH = "Month"
SYNC_MODE_INITIAL = "Initial"
SYNC_MODE_DAILY = "Daily"
SYNC_MODE_SAME_DAY_REPEAT = "SameDayRepeat"
SYNC_STATUS_SUCCESS = "Success"
SYNC_STATUS_RUNNING = "Running"


@dataclass
class Config:
    """Runtime configuration loaded from environment variables."""

    steam_api_key: str
    steam_id64: str
    notion_api_key: str
    notion_game_data_source_id: str
    notion_playtime_data_source_id: str
    notion_period_data_source_id: str
    notion_summary_data_source_id: str
    notion_sync_log_data_source_id: str
    notion_version: str


@dataclass
class RequestResult:
    """HTTP request result used to avoid raising exceptions across sync steps."""

    ok: bool
    data: dict[str, Any]
    status_code: Optional[int]
    error_message: str


@dataclass
class AchievementInfo:
    """Steam achievement summary for one game."""

    total_achievement: int
    achieved_achievement: int
    full_date: Optional[str] = None


@dataclass
class SteamGame:
    """Steam game snapshot returned by the Steam Web API."""

    app_id: int
    name: str
    total_playtime_minutes: int
    recent_played: int
    recent_played_time_minutes: Optional[int]
    store_url: str
    header_image_url: Optional[str]
    icon_image_url: Optional[str]
    achievement_info: Optional[AchievementInfo]


@dataclass
class PeriodStat:
    """Notion period statistic row data."""

    page_id: str
    playtime_minutes: int
    period_text: Optional[str]
    period_type: Optional[str]


@dataclass
class PeriodPayload:
    """Period statistic payload context."""

    period_id: str
    period_text: str
    period_type: str
    year: int
    month: Optional[int]
    name: str


@dataclass
class PeriodSyncResult:
    """Period statistic and summary sync result."""

    period_page_id_list: list[str]
    year_summary_page_id: Optional[str]
    month_summary_page_id: Optional[str]
    year_text: str
    month_text: str


@dataclass
class NotionGamePage:
    """Notion page snapshot for one game row."""

    page_id: str
    app_id: int
    name: str
    total_playtime_minutes: Optional[int]
    store_url: Optional[str]
    total_achievement: Optional[int]
    achieved_achievement: Optional[int]
    header_image_url: Optional[str]
    icon_image_url: Optional[str]
    unrecord_playtime_minutes: Optional[int]
    recent_played: int
    recent_played_time_minutes: Optional[int]
    month_summary_page_id_list: list[str]
    year_summary_page_id_list: list[str]
    played_year_name_list: list[str]
    played_month_name_list: list[str]
    buy_year: Optional[str]
    buy_month: Optional[str]
    complete_year: Optional[str]
    complete_month: Optional[str]
    full_achievement_year: Optional[str]
    full_achievement_month: Optional[str]
    invalid_formulas: set = field(default_factory=set)
    pending_links: dict = field(default_factory=dict)
    empty_full_date_id: Optional[str] = None
    stale_formulas: set = field(default_factory=set)


@dataclass
class SummaryCount:
    """Full recomputed summary count values for one period."""

    new_game_count: int = 0
    complete_game_count: int = 0
    full_achievement_game_count: int = 0
    played_game_count: int = 0
    total_playtime_minutes: int = 0


@dataclass
class SummaryPageInfo:
    """Notion summary page id and current numeric count values."""

    page_id: str
    summary_count: SummaryCount


@dataclass
class SyncStats:
    """Counters printed at the end of the sync run."""

    created_game_count: int = 0
    updated_game_count: int = 0
    unchanged_game_count: int = 0
    created_playtime_record_count: int = 0
    skipped_extra_notion_game_count: int = 0
    error_count: int = 0


@dataclass
class SyncLogState:
    latest_index: int = 0
    last_update_datetime: Optional[datetime] = None
    pending_page_id: Optional[str] = None
    mode: Optional[str] = None
    completed: list = field(default_factory=list)
    steam_count: int = 0
    game_count: int = 0
    error_count: int = 0
    latest_page_id: Optional[str] = None
    status: Optional[str] = None


class RequestRateLimiter:
    """Thread-safe limiter that spaces out request start times."""

    def __init__(self, interval_seconds: float) -> None:
        """Initialize the limiter with a minimum interval between request starts."""

        self.interval_seconds = max(0.0, interval_seconds)
        self.next_request_time = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        """Wait until the next request start slot is available."""

        if self.interval_seconds <= 0:
            return

        with self.lock:
            current_time = time.monotonic()
            scheduled_time = max(current_time, self.next_request_time)
            self.next_request_time = scheduled_time + self.interval_seconds

        wait_seconds = scheduled_time - current_time
        if wait_seconds > 0:
            time.sleep(wait_seconds)


def log_info(message: str) -> None:
    """Print an informational log line."""

    print(f"[INFO] {message}")


def log_warning(message: str) -> None:
    """Print a warning log line."""

    print(f"[WARN] {message}")


def log_error(message: str) -> None:
    """Print an error log line without raising."""

    print(f"[ERROR] {message}")


def load_config() -> Optional[Config]:
    """Load required configuration from environment variables."""

    required_name_list = [
        "STEAM_API_KEY",
        "STEAM_ID64",
        "NOTION_API_KEY",
        "NOTION_GAME_DATA_SOURCE_ID",
        "NOTION_PLAYTIME_DATA_SOURCE_ID",
        "NOTION_SYNC_LOG_DATA_SOURCE_ID",
    ]
    missing_name_list = [name for name in required_name_list if not os.environ.get(name)]

    if missing_name_list:
        log_error(
            "Missing required environment variable(s): "
            + ", ".join(missing_name_list)
            + ". Add them as GitHub Actions Secrets and pass them through workflow env."
        )
        return None

    return Config(
        steam_api_key=os.environ["STEAM_API_KEY"],
        steam_id64=os.environ["STEAM_ID64"],
        notion_api_key=os.environ["NOTION_API_KEY"],
        notion_game_data_source_id=os.environ["NOTION_GAME_DATA_SOURCE_ID"],
        notion_playtime_data_source_id=os.environ["NOTION_PLAYTIME_DATA_SOURCE_ID"],
        notion_period_data_source_id=os.environ.get("NOTION_PERIOD_DATA_SOURCE_ID", ""),
        notion_summary_data_source_id=os.environ.get("NOTION_SUMMARY_DATA_SOURCE_ID", ""),
        notion_sync_log_data_source_id=os.environ["NOTION_SYNC_LOG_DATA_SOURCE_ID"],
        notion_version=os.environ.get("NOTION_VERSION", NOTION_VERSION_DEFAULT),
    )


def get_beijing_now() -> datetime:
    """Return the current UTC+8 Beijing datetime."""

    return datetime.now(BEIJING_TIMEZONE)


def get_beijing_date_text(current_datetime: datetime) -> str:
    """Return the UTC+8 Beijing date text for a datetime."""

    return current_datetime.astimezone(BEIJING_TIMEZONE).date().isoformat()


def get_beijing_record_date_text(current_datetime: datetime) -> str:
    """Return the playtime record date text for a Beijing datetime."""

    record_date = current_datetime.astimezone(BEIJING_TIMEZONE).date() - timedelta(days=1)
    return record_date.isoformat()


def format_beijing_datetime_for_notion(current_datetime: datetime) -> str:
    """Format a datetime for a Notion date property with explicit UTC+8 offset."""

    return current_datetime.astimezone(BEIJING_TIMEZONE).replace(microsecond=0).isoformat()


class RetryBudget:
    """One allowance for extra waits and retry calls across a whole sync, including worker threads."""

    def __init__(self):
        self.seconds = 60.0
        self.blocked_hosts = set()
        self.local = threading.local()
        self.lock = threading.Lock()

    def reserve(self, seconds):
        with self.lock:
            if seconds > self.seconds:
                return False
            self.seconds -= seconds
            return True

    def wait(self, seconds):
        if not self.reserve(seconds):
            return False
        time.sleep(seconds)
        return True


retry_budget = RetryBudget()


class Unconfirmed(RuntimeError):
    """A read, or the result of a write, could not yet be confirmed."""


class RateLimited(RuntimeError):
    """The server requires a pause longer than the remaining retry budget."""


class Conflict(ValueError):
    """Do not issue another create request automatically."""


class DailyConflict(Conflict):
    """An already verified daily row changed while checking derived data."""


class ScopeConflict(Conflict):
    """Do not write even an error flag to a different installation."""


def reread(label, check):
    """Only re-run read-only checks. A conflict or malformed input is never retried as a write."""
    for attempt, delay in enumerate((0, 2, 5, 10), 1):
        if delay and not retry_budget.wait(delay):
            break
        outer = getattr(retry_budget.local, "retrying", False)
        retry_budget.local.retrying = outer or attempt > 1
        try:
            result = check()
        except Unconfirmed:
            result = None
        finally:
            retry_budget.local.retrying = outer
        if result is not None:
            if attempt > 1:
                log_info(f"{label} recovered attempt={attempt}/4")
            return result
        log_warning(f"{label} not visible attempt={attempt}/4")
    raise Unconfirmed(f"{label} not confirmed within retry budget.")


def send_http_request(
    method: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    json_body: Optional[dict[str, Any]] = None,
    query_param: Optional[dict[str, Any]] = None,
    single_attempt: bool = False,
) -> RequestResult:
    read = method == "GET" or url.endswith("/query")
    host = url.split("/", 3)[2]
    attempts = 1 if single_attempt else MAX_RETRY_COUNT
    for attempt in range(1, attempts + 1):
        if host in retry_budget.blocked_hosts:
            raise RateLimited("Service already throttled in this run.")
        timeout = REQUEST_TIMEOUT_SECONDS
        charge = attempt > 1 or getattr(retry_budget.local, "retrying", False)
        if charge:
            timeout = min(timeout, retry_budget.seconds)
            if timeout < 1 or not retry_budget.reserve(timeout):
                return RequestResult(False, {}, None, "Retry budget exhausted")
        started = time.monotonic()
        try:
            response = requests.request(
                method=method, url=url, headers=headers, json=json_body, params=query_param,
                timeout=timeout, allow_redirects=False,
            )
        except requests.RequestException as error:
            if read and attempt < attempts and retry_budget.wait(attempt):
                continue
            return RequestResult(False, {}, None, type(error).__name__)
        finally:
            if charge:
                retry_budget.reserve(-max(0, timeout - (time.monotonic() - started)))

        status = response.status_code
        try:
            data = response.json()
        except ValueError:
            data = None
        if 200 <= status < 300:
            if isinstance(data, dict):
                return RequestResult(True, data, status, "")
            return RequestResult(False, {}, status, "Invalid response")
        details = data.get("additional_data") if isinstance(data, dict) else None
        details = details if isinstance(details, dict) else {}
        saved_id = details.get("committed_resource_id")
        if status == 503 and method == "POST" and url.endswith("/pages") and saved_id:
            # Never lose a returned ID, even when the GET is still stale.
            saved = send_http_request("GET", f"{url}/{saved_id}", headers=headers)
            if saved.ok and saved.data.get("id") == saved_id:
                return saved
            return RequestResult(True, {"id": saved_id}, status, "")
        limited = status == 429 and details.get("rate_limit_reason") != "public_api_request_blocked"
        if attempt < attempts and (limited or (read and status in RETRY_STATUS_CODE_SET - {429})):
            wait = parse_retry_after(response.headers.get("Retry-After"), attempt)
            if retry_budget.wait(wait):
                continue
        if status in (429, 529):
            retry_budget.blocked_hosts.add(host)
            raise RateLimited("Service throttled. No further requests to this endpoint in this run.")
        return RequestResult(False, {}, status, response.text if status == 400 else "HTTP failure")


def parse_retry_after(retry_after_text: Optional[str], fallback_seconds: int) -> int:
    """Parse a Retry-After header value."""

    if retry_after_text is None:
        return fallback_seconds

    try:
        retry_after_seconds = int(retry_after_text)
    except ValueError:
        return fallback_seconds

    return max(1, retry_after_seconds)


def get_achievement_request_interval_seconds() -> float:
    """Read the achievement request interval from environment variables."""

    interval_text = os.environ.get(ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME)
    if not interval_text:
        return DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS

    try:
        interval_seconds = float(interval_text)
    except ValueError:
        log_warning(
            f"Invalid {ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME}. "
            f"Using default {DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS} seconds."
        )
        return DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS

    if interval_seconds < 0:
        log_warning(
            f"Invalid {ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME}. "
            f"Using default {DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS} seconds."
        )
        return DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS

    return interval_seconds


def get_achievement_max_worker_count() -> int:
    """Read the achievement request worker count from environment variables."""

    worker_text = os.environ.get(ACHIEVEMENT_MAX_WORKER_ENV_NAME)
    if not worker_text:
        return DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT

    try:
        worker_count = int(worker_text)
    except ValueError:
        log_warning(
            f"Invalid {ACHIEVEMENT_MAX_WORKER_ENV_NAME}. "
            f"Using default {DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT}."
        )
        return DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT

    if worker_count <= 0:
        log_warning(
            f"Invalid {ACHIEVEMENT_MAX_WORKER_ENV_NAME}. "
            f"Using default {DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT}."
        )
        return DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT

    return worker_count


def notion_headers(config: Config) -> dict[str, str]:
    """Build Notion request headers."""

    return {
        "Authorization": f"Bearer {config.notion_api_key}",
        "Content-Type": "application/json",
        "Notion-Version": config.notion_version,
    }


def notion_request(
    config: Config,
    method: str,
    url: str,
    *,
    json_body: Optional[dict[str, Any]] = None,
) -> RequestResult:
    """Send a Notion API request."""

    return send_http_request(method, url, headers=notion_headers(config), json_body=json_body)


def build_icon_image_url(app_id: int, image_icon_hash: Optional[str]) -> Optional[str]:
    """Build the Steam icon image URL for a game."""

    if not image_icon_hash:
        return None

    return f"http://media.steampowered.com/steamcommunity/public/images/apps/{app_id}/{image_icon_hash}.jpg"


def build_fallback_header_image_url(app_id: int) -> str:
    """Build the fallback Steam CDN header image URL for a game."""

    return f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg"


def ensure_header_image_url(steam_game: SteamGame, current_header_image_url: Optional[str]) -> None:
    """Fetch a Steam header image URL only when Notion does not already have one."""

    if current_header_image_url:
        return

    try:
        steam_game.header_image_url = fetch_header_image_url_from_steam_store(steam_game)
    except RateLimited:
        log_warning("Steam store throttled. Cover unchanged.")


def fetch_header_image_url_from_steam_store(steam_game: SteamGame) -> Optional[str]:
    """Fetch the Steam store header image URL for one game."""

    url = "https://store.steampowered.com/api/appdetails"
    result = send_http_request("GET", url, query_param={"appids": steam_game.app_id, "cc": "us"})

    if not result.ok:
        log_warning(
            "Failed to fetch Steam store header image. "
            f"status={result.status_code}"
        )
        return fetch_fallback_header_image_url(steam_game)

    app_data = result.data.get(str(steam_game.app_id))
    if not isinstance(app_data, dict):
        log_warning("Steam store response has no app data.")
        return fetch_fallback_header_image_url(steam_game)

    data = app_data.get("data")
    if not isinstance(data, dict):
        log_warning("Steam store response has no data object.")
        return fetch_fallback_header_image_url(steam_game)

    header_image_url = data.get("header_image")
    if not header_image_url:
        log_warning("Steam store response has no header_image field.")
        return fetch_fallback_header_image_url(steam_game)

    return str(header_image_url)


def fetch_fallback_header_image_url(steam_game: SteamGame) -> Optional[str]:
    """Return fallback header image URL only when it responds as an image."""

    fallback_url = build_fallback_header_image_url(steam_game.app_id)
    if is_image_url_available(fallback_url):
        return fallback_url

    log_warning("Fallback Steam header image URL is not available.")
    return None


def is_image_url_available(image_url: str) -> bool:
    """Check whether a URL responds successfully with an image content type."""

    result = send_image_probe_request("HEAD", image_url)
    if result is None:
        result = send_image_probe_request("GET", image_url)

    return result is True


def send_image_probe_request(method: str, image_url: str) -> Optional[bool]:
    """Send one image probe request and return None when another method should be tried."""

    try:
        response = requests.request(method=method, url=image_url, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException:
        return False

    if response.status_code == 405 and method == "HEAD":
        return None

    if response.status_code < 200 or response.status_code >= 300:
        return False

    content_type = response.headers.get("Content-Type", "")
    return content_type.lower().startswith("image/")


def fetch_steam_game_list(config: Config, *, initial=False, games=None, previous_count=0):
    owned = reread("Steam owned library", lambda: fetch_owned_steam_game_list(config))
    try:
        recent = reread("Steam recent library", lambda: fetch_recent_steam_game_list(config))
    except (Unconfirmed, RateLimited):
        if initial:
            raise
        recent = None
    if recent is None:
        log_warning("Recent games unavailable. Preserving all recent activity.")
        for game in owned:
            old = (games or {}).get(game.app_id)
            if old:
                game.recent_played = old.recent_played
                game.recent_played_time_minutes = old.recent_played_time_minutes
        merged = owned
    else:
        merged, _ = merge_steam_game_list(owned, recent)
    # A large drop can be genuine (family sharing). Require a second consistent snapshot.
    if previous_count - len(merged) >= max(10, previous_count // 4):
        check = fetch_owned_steam_game_list(config)
        if check is None or {g.app_id for g in check} != {g.app_id for g in owned}:
            raise Unconfirmed("Steam library size changed unexpectedly.")
        log_warning("Steam library size decreased. Confirmed owned list, keeping extra Notion pages.")
    log_info(f"Steam games owned={len(owned)} merged={len(merged)}")
    return merged, recent is not None


def fetch_owned_steam_game_list(config):
    return fetch_steam_games(config, "GetOwnedGames", include_appinfo="true", include_played_free_games="true")


def fetch_recent_steam_game_list(config):
    return fetch_steam_games(config, "GetRecentlyPlayedGames")


def fetch_steam_games(config, endpoint, **options):
    recent = endpoint == "GetRecentlyPlayedGames"
    result = send_http_request(
        "GET", f"https://api.steampowered.com/IPlayerService/{endpoint}/v1/",
        query_param={"key": config.steam_api_key, "steamid": config.steam_id64, "format": "json", **options},
    )
    data = result.data.get("response") if result.ok else None
    if not isinstance(data, dict):
        return None
    count = data.get("total_count" if recent else "game_count")
    rows = data.get("games", [] if recent and count == 0 else None)
    if (type(count) is not int or not isinstance(rows, list) or count != len(rows)
            or (not recent and not rows)):
        return None
    games = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            return None
        app_id = row.get("appid")
        minutes = row.get("playtime_forever")
        if (type(app_id) is not int or app_id <= 0 or app_id in seen
                or type(minutes) is not int or minutes < 0):
            return None
        if recent and (type(row.get("playtime_2weeks")) is not int or row["playtime_2weeks"] < 0):
            return None
        seen.add(app_id)
        games.append(parse_steam_game(row, int(recent)))
    return games


def merge_steam_game_list(
    owned_game_list: list[SteamGame],
    recent_game_list: list[SteamGame],
) -> tuple[list[SteamGame], int]:
    """Merge owned and recent Steam games by AppID, preserving owned data first."""

    merged_game_list: list[SteamGame] = []
    app_id_to_steam_game: dict[int, SteamGame] = {}

    for steam_game in owned_game_list:
        if steam_game.app_id in app_id_to_steam_game:
            continue
        merged_game_list.append(steam_game)
        app_id_to_steam_game[steam_game.app_id] = steam_game

    recent_added_count = 0
    for steam_game in recent_game_list:
        existing_steam_game = app_id_to_steam_game.get(steam_game.app_id)
        if existing_steam_game is not None:
            existing_steam_game.recent_played = 1
            existing_steam_game.recent_played_time_minutes = steam_game.recent_played_time_minutes
            continue
        merged_game_list.append(steam_game)
        app_id_to_steam_game[steam_game.app_id] = steam_game
        recent_added_count += 1

    return merged_game_list, recent_added_count


def parse_steam_game(raw_game: dict[str, Any], recent_played: int) -> Optional[SteamGame]:
    """Convert one Steam API game object to a SteamGame."""

    app_id = raw_game["appid"]
    total_playtime_minutes = raw_game["playtime_forever"]
    recent_played_time_minutes = raw_game.get("playtime_2weeks") if recent_played else None
    raw_name = raw_game.get("name")
    name = str(raw_name).strip() if raw_name else f"Unknown Game {app_id}"
    raw_icon_hash = raw_game.get("img_icon_url")
    image_icon_hash = str(raw_icon_hash).strip() if raw_icon_hash else None

    return SteamGame(
        app_id=app_id,
        name=name,
        total_playtime_minutes=total_playtime_minutes,
        recent_played=1 if recent_played else 0,
        recent_played_time_minutes=recent_played_time_minutes,
        store_url=f"https://store.steampowered.com/app/{app_id}/",
        header_image_url=None,
        icon_image_url=build_icon_image_url(app_id, image_icon_hash),
        achievement_info=None,
    )


def update_game_achievement_info_list(config: Config, steam_game_list: list[SteamGame]) -> None:
    """Fetch and attach achievement info for every Steam game."""

    interval_seconds = get_achievement_request_interval_seconds()
    max_worker_count = get_achievement_max_worker_count()
    total_game_count = len(steam_game_list)
    if total_game_count == 0:
        log_info("No Steam games found. Achievement sync is skipped.")
        return

    worker_count = min(max_worker_count, total_game_count)
    log_info(
        "Fetching Steam achievements. "
        f"game_count={total_game_count}, "
        f"worker_count={worker_count}, "
        f"interval_seconds={interval_seconds}"
    )

    rate_limiter = RequestRateLimiter(interval_seconds)
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_to_steam_game = {
            executor.submit(
                fetch_game_achievement_info_with_rate_limit,
                config,
                steam_game,
                rate_limiter,
            ): steam_game
            for steam_game in steam_game_list
        }

        completed_count = 0
        for future in as_completed(future_to_steam_game):
            completed_count += 1
            steam_game = future_to_steam_game[future]

            try:
                achievement_info = future.result()
            except Exception:
                log_warning("Achievement request failed. Existing values retained.")
                continue

            steam_game.achievement_info = achievement_info
            if completed_count % 100 == 0 or completed_count == total_game_count:
                log_info(f"Achievement progress={completed_count}/{total_game_count}")


def fetch_game_achievement_info_with_rate_limit(
    config: Config,
    steam_game: SteamGame,
    rate_limiter: RequestRateLimiter,
) -> Optional[AchievementInfo]:
    """Fetch achievement info after waiting for the shared request rate limiter."""

    rate_limiter.wait()
    return fetch_game_achievement_info(config, steam_game)


def fetch_game_achievement_info(config: Config, steam_game: SteamGame) -> Optional[AchievementInfo]:
    """Fetch achievement summary for one Steam game."""

    url = "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/"
    query_param = {
        "key": config.steam_api_key,
        "steamid": config.steam_id64,
        "appid": steam_game.app_id,
        "format": "json",
    }
    result = send_http_request("GET", url, query_param=query_param)

    if not result.ok:
        log_warning(
            "Failed to fetch Steam achievements. "
            f"status={result.status_code}"
        )
        return None

    player_stats = result.data.get("playerstats")
    if not isinstance(player_stats, dict) or player_stats.get("success") is not True:
        log_warning("No confirmed achievement data. Existing values retained.")
        return None
    achievements = player_stats.get("achievements")
    if not isinstance(achievements, list) or any(
        not isinstance(item, dict) or type(item.get("achieved")) is not int or item["achieved"] not in (0, 1) for item in achievements
    ):
        log_warning("Malformed achievement list. Existing values retained.")
        return None
    info = AchievementInfo(len(achievements), sum(item["achieved"] for item in achievements))
    if info.total_achievement and info.achieved_achievement == info.total_achievement:
        info.full_date = latest_unlock_date(config, steam_game.app_id, player_stats)
    return info


def latest_unlock_date(config, app_id, stats):
    """An incomplete list or uncertain timestamp must not invalidate the achievement counts."""
    items = stats["achievements"]
    returned_app = stats.get("appid", app_id)
    total = stats.get("total_count", len(items))
    if (type(app_id) is not int or app_id <= 0 or not items or stats.get("error")
            or str(stats.get("steamID", config.steam_id64)) != config.steam_id64
            or type(returned_app) is not int or returned_app != app_id
            or stats.get("has_more") or type(total) is not int or total != len(items)):
        return None
    names = set()
    latest = 0
    now = int(get_beijing_now().timestamp())
    for item in items:
        key = item.get("apiname")
        stamp = item.get("unlocktime")
        # Unix seconds only. Reject placeholders, pre-achievement dates and future unlocks.
        if (not isinstance(key, str) or not key.strip() or key.strip() in names
                or type(stamp) is not int or not 1167609600 <= stamp <= now):
            return None
        names.add(key.strip())
        latest = max(latest, stamp)
    return datetime.fromtimestamp(latest, BEIJING_TIMEZONE).date().isoformat()


def read_pages(config, url, body=None):
    """Never confuse a failed or truncated query with an empty database."""
    pages = []
    seen = set()
    cursor = None
    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        if body is None:
            result = send_http_request("GET", url, headers=notion_headers(config), query_param=params)
        else:
            result = notion_request(config, "POST", url, json_body={**body, **params})
        if not result.ok:
            raise Unconfirmed(f"Notion query failed (HTTP {result.status_code}).")
        rows, cursor = notion_tools.validate_query_page(result.data, seen)
        pages.extend(rows)
        if not cursor:
            return pages


def query_all_notion_pages(config, data_source_id, filters=None):
    url = f"https://api.notion.com/v1/data_sources/{data_source_id}/query"
    return read_pages(config, url, {"filter": filters} if filters else {})


def load_sync_log_state(config):
    pages = query_all_notion_pages(config, config.notion_sync_log_data_source_id)
    state = SyncLogState()
    indexes = set()
    pending = []
    for page in pages:
        props = page["properties"]
        title = get_notion_title(props, SYNC_LOG_INDEX_PROPERTY_NAME) or ""
        index = int(title) if title.isdecimal() else 0
        if index <= 0 or index in indexes or not page.get("id"):
            raise Conflict("Invalid or duplicate Index in the sync log. Check the table before retrying.")
        indexes.add(index)
        status = get_notion_select_name(props, SYNC_LOG_STATUS_PROPERTY_NAME)
        if status not in (SYNC_STATUS_RUNNING, SYNC_STATUS_SUCCESS, "CompletedWithErrors"):
            raise Conflict(f"Unknown sync status for Index {index}.")
        mode = get_notion_select_name(props, SYNC_LOG_MODE_PROPERTY_NAME)
        errors = get_optional_notion_int(props, SYNC_LOG_ERROR_NUM_PROPERTY_NAME) or 0
        if status == SYNC_STATUS_RUNNING:
            pending.append(index)
        elif status == SYNC_STATUS_SUCCESS:
            # Old logs and ordinary same-day refreshes can legitimately have no body.
            has_body = page.get("has_children")
            if has_body is not False or errors:
                state.completed.append((index, page["id"], mode, errors, has_body))
        if index > state.latest_index:
            state.latest_index = index
            state.last_update_datetime = get_notion_datetime(props, SYNC_LOG_DATETIME_PROPERTY_NAME)
            state.latest_page_id = page["id"]
            state.status, state.mode, state.error_count = status, mode, errors
            state.steam_count = get_optional_notion_int(props, SYNC_LOG_STEAM_GAME_NUM_PROPERTY_NAME) or 0
            before = get_optional_notion_int(props, SYNC_LOG_NOTION_GAME_NUM_PROPERTY_NAME) or 0
            created = get_optional_notion_int(props, SYNC_LOG_CREATED_GAME_NUM_PROPERTY_NAME) or 0
            state.game_count = before + created
    if pages and state.last_update_datetime is None:
        raise Conflict("Latest sync log has no valid DateTime.")
    if pending:
        if pending != [state.latest_index]:
            raise Conflict("Multiple or out-of-order pending plans. Reconcile the log before continuing.")
        state.pending_page_id = state.latest_page_id
    return state


def load_games(config, expected_by_page=None):
    rows = query_all_notion_pages(config, config.notion_game_data_source_id)
    return parse_game_rows(config, rows, expected_by_page)


def parse_game_rows(config, rows, expected_by_page=None):
    try:
        rows = notion_tools.steam_game_rows(rows, expected_by_page)
    except ValueError as error:
        raise Conflict(str(error)) from error
    stats = SyncStats()
    games = build_notion_game_page_index(rows, stats)
    if stats.error_count or len(games) != len(rows):
        raise Conflict("Invalid or duplicate game page. Aborting before writing.")
    return games


def complete_game_links(config, game):
    # Long relations may be truncated in the page response. Only affected games need extra reads.
    for attr, prop_id in game.pending_links.items():
        if not prop_id:
            raise ValueError("Game summary links cannot be verified.")
        url = f"https://api.notion.com/v1/pages/{game.page_id}/properties/{prop_id}"
        items = read_pages(config, url)
        links = {"all": {"relation": [item["relation"] for item in items]}}
        ids = get_notion_relation_id_list(links, "all")
        if not ids or not set(getattr(game, attr)).issubset(ids):
            raise ValueError("Incomplete game summary links.")
        setattr(game, attr, ids)
    game.pending_links.clear()


def build_notion_game_page_index(page_list: list[dict[str, Any]], stats: SyncStats) -> dict[int, NotionGamePage]:
    """Build an AppID keyed index from Notion game pages."""

    page_index: dict[int, NotionGamePage] = {}

    for page in page_list:
        notion_game_page = parse_notion_game_page(page)
        if notion_game_page is None:
            log_warning("Invalid game row.")
            continue

        if notion_game_page.app_id in page_index:
            stats.error_count += 1
            log_error("Duplicate game AppID. Check the game table.")
            continue

        page_index[notion_game_page.app_id] = notion_game_page

    return page_index


def empty_full_date_id(props):
    cell = props.get(notion_tools.FULL_ACHIEVEMENT_DATE)
    if (isinstance(cell, dict) and cell.get("type") == "date" and "date" in cell
            and cell["date"] is None and isinstance(cell.get("id"), str) and cell["id"].strip()):
        return cell["id"]
    return None


def parse_notion_game_page(page: dict[str, Any]) -> Optional[NotionGamePage]:
    """Parse one Notion game page."""

    property_map = page.get("properties", {})
    app_id = get_notion_number(property_map, "AppID")
    if app_id is None or not app_id.is_integer() or app_id <= 0 or not page.get("id"):
        return None
    minutes = get_notion_number(property_map, "TotalPlaytimeMinutes")
    if minutes is not None and (minutes < 0 or not minutes.is_integer()):
        raise Conflict("Invalid game baseline.")
    game = NotionGamePage(
        page_id=str(page.get("id", "")),
        app_id=int(app_id),
        name=get_notion_title(property_map, "Name") or f"Unknown Game {int(app_id)}",
        total_playtime_minutes=int(minutes) if minutes is not None else None,
        store_url=get_notion_url(property_map, "StoreUrl"),
        total_achievement=get_optional_notion_int(property_map, "TotalAchievement"),
        achieved_achievement=get_optional_notion_int(property_map, "AchievedAchievement"),
        header_image_url=get_notion_url(property_map, "HeaderImageUrl"),
        icon_image_url=get_notion_url(property_map, "IconImageUrl"),
        unrecord_playtime_minutes=get_optional_notion_int(property_map, "UnrecordPlaytimeMinutes"),
        recent_played=int(get_notion_number(property_map, RECENT_PLAYED_PROPERTY_NAME) or 0),
        recent_played_time_minutes=get_optional_notion_int(
            property_map,
            RECENT_PLAYED_TIME_MINUTES_PROPERTY_NAME,
        ),
        month_summary_page_id_list=[],
        year_summary_page_id_list=[],
        played_year_name_list=get_notion_multi_select_name_list(property_map, PLAYED_YEAR_PROPERTY_NAME),
        played_month_name_list=get_notion_multi_select_name_list(property_map, PLAYED_MONTH_PROPERTY_NAME),
        buy_year=get_notion_formula_year_text(property_map, BUY_YEAR_PROPERTY_NAME),
        buy_month=get_notion_formula_month_text(property_map, BUY_MONTH_PROPERTY_NAME),
        complete_year=get_notion_formula_year_text(property_map, COMPLETE_YEAR_PROPERTY_NAME),
        complete_month=get_notion_formula_month_text(property_map, COMPLETE_MONTH_PROPERTY_NAME),
        full_achievement_year=get_notion_formula_year_text(property_map, FULL_ACHIEVEMENT_YEAR_PROPERTY_NAME),
        full_achievement_month=get_notion_formula_month_text(property_map, FULL_ACHIEVEMENT_MONTH_PROPERTY_NAME),
    )
    game.empty_full_date_id = empty_full_date_id(property_map)
    for key, attr in ((MONTH_SUMMARY_RELATION_PROPERTY_NAME, "month_summary_page_id_list"),
                      (YEAR_SUMMARY_RELATION_PROPERTY_NAME, "year_summary_page_id_list")):
        prop = property_map.get(key, {})
        try:
            if prop.get("has_more"):
                game.pending_links[attr] = prop.get("id")
                prop = {**prop, "has_more": False}
            setattr(game, attr, get_notion_relation_id_list({key: prop}, key))
        except (AttributeError, ValueError):
            game.pending_links[attr] = None
    for prop, value in (
        (BUY_YEAR_PROPERTY_NAME, game.buy_year), (BUY_MONTH_PROPERTY_NAME, game.buy_month),
        (COMPLETE_YEAR_PROPERTY_NAME, game.complete_year), (COMPLETE_MONTH_PROPERTY_NAME, game.complete_month),
        (FULL_ACHIEVEMENT_YEAR_PROPERTY_NAME, game.full_achievement_year),
        (FULL_ACHIEVEMENT_MONTH_PROPERTY_NAME, game.full_achievement_month),
    ):
        cell = property_map.get(prop)
        formula = cell.get("formula") if isinstance(cell, dict) else None
        kind = formula.get("type") if isinstance(formula, dict) else None
        if (kind not in ("number", "string") or kind not in formula
                or (formula[kind] not in ("", None) and not value)):
            game.invalid_formulas.add(prop)
        elif not notion_tools.date_formula_ready(property_map, prop, value):
            game.stale_formulas.add(prop)
    return game


def get_notion_title(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion title property as plain text."""

    title_item_list = property_map.get(property_name, {}).get("title", [])
    text_part_list: list[str] = []

    for title_item in title_item_list:
        plain_text = title_item.get("plain_text")
        if plain_text:
            text_part_list.append(str(plain_text))

    title_text = "".join(text_part_list).strip()
    return title_text if title_text else None


def get_notion_rich_text(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion rich text property as plain text."""

    rich_text_item_list = property_map.get(property_name, {}).get("rich_text", [])
    if not isinstance(rich_text_item_list, list):
        return None

    text_part_list: list[str] = []
    for rich_text_item in rich_text_item_list:
        if not isinstance(rich_text_item, dict):
            continue
        plain_text = rich_text_item.get("plain_text")
        if plain_text:
            text_part_list.append(str(plain_text))
            continue

        text_object = rich_text_item.get("text")
        if isinstance(text_object, dict):
            content = text_object.get("content")
            if content:
                text_part_list.append(str(content))

    rich_text = "".join(text_part_list).strip()
    return rich_text if rich_text else None


def get_notion_datetime(property_map: dict[str, Any], property_name: str) -> Optional[datetime]:
    """Read a Notion date property and normalize it to UTC+8 Beijing time."""

    date_value = property_map.get(property_name, {}).get("date")
    if not isinstance(date_value, dict):
        return None

    start_text = date_value.get("start")
    if not isinstance(start_text, str) or not start_text.strip():
        return None

    return parse_notion_datetime_text(start_text.strip())


def parse_notion_datetime_text(datetime_text: str) -> Optional[datetime]:
    """Parse a Notion date or datetime string into UTC+8 Beijing time."""

    normalized_text = datetime_text.replace("Z", "+00:00")
    try:
        parsed_datetime = datetime.fromisoformat(normalized_text)
    except ValueError:
        try:
            parsed_date = date.fromisoformat(datetime_text)
        except ValueError:
            return None
        parsed_datetime = datetime(
            parsed_date.year,
            parsed_date.month,
            parsed_date.day,
            tzinfo=BEIJING_TIMEZONE,
        )

    if parsed_datetime.tzinfo is None:
        parsed_datetime = parsed_datetime.replace(tzinfo=BEIJING_TIMEZONE)

    return parsed_datetime.astimezone(BEIJING_TIMEZONE)


def get_notion_formula_year_text(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion formula property and normalize it as YYYY."""

    formula_text = get_notion_formula_value_text(property_map, property_name)
    if formula_text is None:
        return None

    return normalize_formula_year_text(formula_text, property_name)


def get_notion_formula_month_text(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion formula property and normalize it as YYYY-MM."""

    formula_text = get_notion_formula_value_text(property_map, property_name)
    if formula_text is None:
        return None

    return normalize_formula_month_text(formula_text, property_name)


def get_notion_formula_value_text(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion formula result as text."""

    cell = property_map.get(property_name)
    formula_value = cell.get("formula") if isinstance(cell, dict) else None
    if not isinstance(formula_value, dict):
        return None

    formula_type = formula_value.get("type")
    if formula_type == "number":
        number_value = formula_value.get("number")
        if type(number_value) in (int, float):
            if type(number_value) is int or number_value.is_integer():
                return str(int(number_value))
            return str(number_value).strip()
        return None

    if formula_type == "string":
        string_value = formula_value.get("string")
        if isinstance(string_value, str):
            string_value = string_value.strip()
            return string_value if string_value else None
        return None

    log_warning(
        "Unsupported Notion formula result type for summary field. "
        f"property_name={property_name}"
    )
    return None


def normalize_formula_year_text(value_text: str, property_name: str) -> Optional[str]:
    """Normalize formula year value to YYYY."""

    value_text = value_text.strip()
    if is_valid_year_text(value_text):
        return value_text

    log_warning(
        "Skipped invalid formula year value. "
        f"property_name={property_name}. Expected YYYY."
    )
    return None


def normalize_formula_month_text(value_text: str, property_name: str) -> Optional[str]:
    """Normalize formula month value to YYYY-MM."""

    value_text = value_text.strip()
    if is_valid_month_text(value_text):
        return value_text

    if len(value_text) == 6 and value_text.isascii() and value_text.isdigit():
        normalized_text = f"{value_text[:4]}-{value_text[4:]}"
        if is_valid_month_text(normalized_text):
            return normalized_text

    log_warning(
        "Skipped invalid formula month value. "
        f"property_name={property_name}. Expected YYYY-MM or YYYYMM."
    )
    return None


def get_notion_number(property_map: dict[str, Any], property_name: str) -> Optional[float]:
    """Read a Notion number property."""

    number_value = property_map.get(property_name, {}).get("number")
    if type(number_value) in (int, float):
        return float(number_value)
    return None


def get_optional_notion_int(property_map: dict[str, Any], property_name: str) -> Optional[int]:
    """Read a Notion number property as an optional integer."""

    number_value = get_notion_number(property_map, property_name)
    if number_value is None:
        return None
    return int(number_value)


def get_notion_url(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion URL property."""

    url_value = property_map.get(property_name, {}).get("url")
    return str(url_value) if url_value else None


def get_notion_select_name(property_map: dict[str, Any], property_name: str) -> Optional[str]:
    """Read a Notion select property option name."""

    select_value = property_map.get(property_name, {}).get("select")
    if not isinstance(select_value, dict):
        return None

    select_name = select_value.get("name")
    if not isinstance(select_name, str):
        return None

    select_name = select_name.strip()
    return select_name if select_name else None


def get_notion_multi_select_name_list(property_map: dict[str, Any], property_name: str) -> list[str]:
    """Read Notion multi-select option names."""

    multi_select_list = property_map.get(property_name, {}).get("multi_select", [])
    if not isinstance(multi_select_list, list):
        return []

    name_list: list[str] = []
    for multi_select_item in multi_select_list:
        if not isinstance(multi_select_item, dict):
            continue
        name = multi_select_item.get("name")
        if isinstance(name, str) and name:
            name_list.append(name)

    return name_list


def parse_period_stat_page(page: dict[str, Any]) -> Optional[PeriodStat]:
    """Parse one Notion period statistic page."""

    page_id = page.get("id")
    if not isinstance(page_id, str) or not page_id:
        log_warning("Skipped period statistic page without page id.")
        return None

    property_map = page.get("properties", {})
    if not isinstance(property_map, dict):
        log_warning("Skipped period statistic page without valid properties.")
        return None

    return PeriodStat(
        page_id=page_id,
        playtime_minutes=int(get_notion_number(property_map, "PlayTimeMinutes") or 0),
        period_text=get_notion_select_name(property_map, "Period"),
        period_type=get_notion_select_name(property_map, "Type"),
    )


def build_game_properties(
    steam_game: SteamGame,
    include_playtime: bool,
    unrecord_playtime_minutes: Optional[int] = None,
) -> dict[str, Any]:
    """Build Notion properties for a game total table row."""

    property_map = {
        "Name": build_title_property(steam_game.name),
        "AppID": {"number": steam_game.app_id},
        RECENT_PLAYED_PROPERTY_NAME: {"number": steam_game.recent_played},
        RECENT_PLAYED_TIME_MINUTES_PROPERTY_NAME: {"number": steam_game.recent_played_time_minutes},
        "StoreUrl": {"url": steam_game.store_url},
    }

    if steam_game.header_image_url:
        property_map["HeaderImageUrl"] = {"url": steam_game.header_image_url}

    if steam_game.icon_image_url:
        property_map["IconImageUrl"] = {"url": steam_game.icon_image_url}

    if include_playtime:
        property_map["TotalPlaytimeMinutes"] = {"number": steam_game.total_playtime_minutes}
        if steam_game.achievement_info is not None:
            property_map["TotalAchievement"] = {"number": steam_game.achievement_info.total_achievement}
            property_map["AchievedAchievement"] = {"number": steam_game.achievement_info.achieved_achievement}

    if unrecord_playtime_minutes is not None:
        property_map["UnrecordPlaytimeMinutes"] = {"number": unrecord_playtime_minutes}

    return property_map


def build_playtime_properties(
    steam_game: SteamGame,
    delta_minutes: int,
    record_date: str,
    game_page_id: Optional[str] = None,
    period_page_id_list: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Build Notion properties for one playtime history row."""

    property_map = {
        "Name": build_title_property(steam_game.name),
        "AppID": {"number": steam_game.app_id},
        "Date": build_date_property(record_date),
        "TotalPlaytimeMinutes": {"number": steam_game.total_playtime_minutes},
        "DeltaMinutes": {"number": delta_minutes},
    }

    if game_page_id:
        property_map[GAME_LOG_RELATION_PROPERTY_NAME] = build_relation_property(game_page_id)

    if period_page_id_list:
        property_map[PERIOD_RELATION_PROPERTY_NAME] = build_relation_list_property(period_page_id_list)

    return property_map


def build_relation_property(game_page_id: str) -> dict[str, Any]:
    """Build a Notion relation property payload for one related game page."""

    return build_relation_list_property([game_page_id])


def build_relation_list_property(page_id_list: list[str]) -> dict[str, Any]:
    """Build a Notion relation property payload for related pages."""

    return {
        "relation": [
            {"id": page_id}
            for page_id in page_id_list
        ]
    }


def merge_unique_text_list(existing_text_list: list[str], new_text_list: list[str]) -> list[str]:
    """Merge text lists while preserving first-seen order."""

    merged_text_list: list[str] = []
    seen_text_set: set[str] = set()

    for text in existing_text_list + new_text_list:
        if not text or text in seen_text_set:
            continue
        merged_text_list.append(text)
        seen_text_set.add(text)

    return merged_text_list


def build_multi_select_property(name_list: list[str]) -> dict[str, Any]:
    """Build a Notion multi-select property payload."""

    return {
        "multi_select": [
            {"name": name}
            for name in name_list
        ]
    }


def build_title_property(text: str) -> dict[str, Any]:
    """Build a Notion title property payload."""

    return {
        "title": [
            {
                "type": "text",
                "text": {"content": text[:2000]},
            }
        ]
    }


def build_rich_text_property(text: str) -> dict[str, Any]:
    """Build a Notion rich text property payload."""

    return {
        "rich_text": [
            {
                "type": "text",
                "text": {"content": text[:2000]},
            }
        ]
    }


def build_select_property(name: str) -> dict[str, Any]:
    """Build a Notion select property payload."""

    return {
        "select": {
            "name": name,
        }
    }


def build_optional_select_property(name: Optional[str]) -> dict[str, Any]:
    """Build a Notion select property payload that can be empty."""

    if not name:
        return {"select": None}

    return build_select_property(name)


def build_date_property(date_text: Optional[str]) -> dict[str, Any]:
    """Build a Notion date property payload."""

    if not date_text:
        return {"date": None}
    return {"date": {"start": date_text}}


def build_datetime_property(current_datetime: datetime) -> dict[str, Any]:
    """Build a Notion date property payload for a full Beijing datetime."""

    return {"date": {"start": format_beijing_datetime_for_notion(current_datetime)}}


def build_sync_log_properties(
    index_text: str,
    current_datetime: datetime,
    mode: str,
    status: str,
    stats: SyncStats,
    steam_game_count: int,
    notion_game_count: int,
) -> dict[str, Any]:
    """Build Notion properties for one sync log row."""

    return {
        SYNC_LOG_INDEX_PROPERTY_NAME: build_title_property(index_text),
        SYNC_LOG_DATETIME_PROPERTY_NAME: build_datetime_property(current_datetime),
        SYNC_LOG_MODE_PROPERTY_NAME: build_select_property(mode),
        SYNC_LOG_STATUS_PROPERTY_NAME: build_select_property(status),
        SYNC_LOG_STEAM_GAME_NUM_PROPERTY_NAME: {"number": steam_game_count},
        SYNC_LOG_NOTION_GAME_NUM_PROPERTY_NAME: {"number": notion_game_count},
        SYNC_LOG_CREATED_GAME_NUM_PROPERTY_NAME: {"number": stats.created_game_count},
        SYNC_LOG_UPDATED_GAME_NUM_PROPERTY_NAME: {"number": stats.updated_game_count},
        SYNC_LOG_UNCHANGED_GAME_NUM_PROPERTY_NAME: {"number": stats.unchanged_game_count},
        SYNC_LOG_CREATED_PLAYTIME_RECORD_NUM_PROPERTY_NAME: {"number": stats.created_playtime_record_count},
        SYNC_LOG_SKIPPED_EXTRA_NOTION_GAME_NUM_PROPERTY_NAME: {
            "number": stats.skipped_extra_notion_game_count
        },
        SYNC_LOG_ERROR_NUM_PROPERTY_NAME: {"number": stats.error_count},
    }


def create_notion_page(
    config: Config,
    data_source_id: str,
    property_map: dict[str, Any],
    context: str,
    cover_url: Optional[str] = None,
    icon_url: Optional[str] = None,
) -> Optional[str]:
    """Create a Notion page, trying data source parent first and legacy database parent second."""

    parent_candidate_list = [
        {"type": "data_source_id", "data_source_id": data_source_id},
        {"data_source_id": data_source_id},
        {"database_id": data_source_id},
    ]
    last_result = RequestResult(False, {}, None, "No create attempt was made.")

    for parent in parent_candidate_list:
        body = build_create_page_body(parent, property_map, cover_url, icon_url, use_default_template=True)
        last_result = notion_request(config, "POST", "https://api.notion.com/v1/pages", json_body=body)

        if not last_result.ok and should_retry_create_without_default_template(last_result):
            log_warning(
                "Failed to create Notion page with default template. "
                f"Retrying without template. context={context}, "
                f"status={last_result.status_code}"
            )
            fallback_body = build_create_page_body(parent, property_map, cover_url, icon_url, use_default_template=False)
            last_result = notion_request(
                config,
                "POST",
                "https://api.notion.com/v1/pages",
                json_body=fallback_body,
            )

        if last_result.ok:
            page_id = last_result.data.get("id")
            if isinstance(page_id, str) and page_id:
                return page_id

            log_error(f"Created Notion page response did not include an id. context={context}")
            return None

        if last_result.status_code != 400 or "parent" not in last_result.error_message.lower():
            break

    log_error(
        f"Failed to create Notion page. context={context}, "
        f"status={last_result.status_code}"
    )
    return None


def build_create_page_body(
    parent: dict[str, Any],
    property_map: dict[str, Any],
    cover_url: Optional[str],
    icon_url: Optional[str],
    use_default_template: bool,
) -> dict[str, Any]:
    """Build a Notion create page request body."""

    body: dict[str, Any] = {
        "parent": parent,
        "properties": property_map,
    }
    if use_default_template:
        body["template"] = {"type": "default"}
    if cover_url:
        body["cover"] = build_external_cover(cover_url)
    if icon_url:
        body["icon"] = build_external_file_payload(icon_url)

    return body


def should_retry_create_without_default_template(result: RequestResult) -> bool:
    """Return true when a create-page failure is likely caused by default template handling."""

    if result.status_code != 400:
        return False

    error_message = result.error_message.lower()
    return "template" in error_message


def update_notion_page(
    config: Config,
    page_id: str,
    property_map: dict[str, Any],
    context: str,
    cover_url: Optional[str] = None,
    icon_url: Optional[str] = None,
) -> bool:
    """Update an existing Notion page."""

    url = f"https://api.notion.com/v1/pages/{page_id}"
    body = {"properties": property_map}
    if cover_url:
        body["cover"] = build_external_cover(cover_url)
    if icon_url:
        body["icon"] = build_external_file_payload(icon_url)

    result = notion_request(config, "PATCH", url, json_body=body)

    if result.ok and result.data.get("id") == page_id:
        return True

    log_error(
        f"Failed to update Notion page. context={context}, "
        f"status={result.status_code}"
    )
    return False


def build_external_cover(cover_url: str) -> dict[str, Any]:
    """Build a Notion external cover payload."""

    return build_external_file_payload(cover_url)


def build_external_file_payload(file_url: str) -> dict[str, Any]:
    """Build a Notion external file payload."""

    return {
        "type": "external",
        "external": {
            "url": file_url,
        },
    }


def game_page_needs_update(
    steam_game: SteamGame,
    notion_game_page: NotionGamePage,
    include_playtime: bool,
    unrecord_playtime_minutes: Optional[int] = None,
) -> bool:
    """Return true when the Notion game row differs from the Steam snapshot."""

    metadata_changed = (
        steam_game.name != notion_game_page.name
        or steam_game.recent_played != notion_game_page.recent_played
        or steam_game.recent_played_time_minutes != notion_game_page.recent_played_time_minutes
        or steam_game.store_url != notion_game_page.store_url
        or (
            steam_game.header_image_url is not None
            and steam_game.header_image_url != notion_game_page.header_image_url
        )
        or (
            steam_game.icon_image_url is not None
            and steam_game.icon_image_url != notion_game_page.icon_image_url
        )
    )
    if metadata_changed:
        return True

    if (
        unrecord_playtime_minutes is not None
        and unrecord_playtime_minutes != notion_game_page.unrecord_playtime_minutes
    ):
        return True

    if not include_playtime:
        return False

    achievement_changed = False
    if steam_game.achievement_info is not None:
        achievement_changed = (
            steam_game.achievement_info.total_achievement != notion_game_page.total_achievement
            or steam_game.achievement_info.achieved_achievement != notion_game_page.achieved_achievement
        )

    return (
        steam_game.total_playtime_minutes != notion_game_page.total_playtime_minutes
        or achievement_changed
    )


def get_new_game_unrecord_playtime_minutes(game: SteamGame, initial: bool) -> int:
    if initial or game.total_playtime_minutes > NEW_GAME_UNRECORDED_PLAYTIME_THRESHOLD_MINUTES:
        return game.total_playtime_minutes
    return 0


def build_period_payload_list(steam_game: SteamGame, record_date_value: date) -> list[PeriodPayload]:
    """Build yearly and monthly period payloads for one game."""

    year = record_date_value.year
    month = record_date_value.month
    year_text = f"{year:04d}"
    month_text = f"{year:04d}-{month:02d}"

    return [
        PeriodPayload(
            period_id=f"{year_text}_{steam_game.app_id}",
            period_text=year_text,
            period_type=PERIOD_TYPE_YEAR,
            year=year,
            month=None,
            name=f"{year_text}_{steam_game.name}",
        ),
        PeriodPayload(
            period_id=f"{month_text}_{steam_game.app_id}",
            period_text=month_text,
            period_type=PERIOD_TYPE_MONTH,
            year=year,
            month=month,
            name=f"{month_text}_{steam_game.name}",
        ),
    ]


def ensure_summary_page(config, payload, uncertain, linked=()):
    # Check ALL pages for this Period before considering Type. A mislabeled original
    # may still own all its backlinks and notes.
    text = payload.period_text
    def lookup():
        row = query_one(config, config.notion_summary_data_source_id,
                        {"property": "Period", "title": {"equals": text}})
        if row and parse_summary_page_key(row) != (payload.period_type, text):
            raise ValueError("Invalid summary Type.")
        return row

    key = "summary:" + text
    row = lookup()
    if row:
        uncertain.discard(key)
        return row["id"]
    # Confirm a miss independently before POST. A linked summary is never recreated.
    index, blocked = summary_index(config)
    if text in blocked:
        raise ValueError("Summary identity conflict.")
    existing = index.get((payload.period_type, text))
    if existing:
        uncertain.discard(key)
        return existing.page_id
    if key not in uncertain and not linked:
        uncertain.add(key)
        created = create_notion_page(config, config.notion_summary_data_source_id,
                                     build_summary_properties(payload), "summary")
    else:
        created = None
    row = reread("SUMMARY_CREATE", lookup)
    if created and created != row["id"]:
        raise ValueError("Conflicting summary page.")
    uncertain.discard(key)
    return row["id"]


def build_summary_properties(period_payload: PeriodPayload) -> dict[str, Any]:
    return {
        "Period": build_title_property(period_payload.period_text),
        "Type": build_select_property(period_payload.period_type),
    }


def summary_sources(config, expected):
    periods = {}
    blocked = set()
    if config.notion_period_data_source_id:
        for row in query_all_notion_pages(config, config.notion_period_data_source_id):
            props = row["properties"]
            key = get_notion_rich_text(props, "PeriodID")
            period = parse_period_stat_page(row)
            text = period.period_text if period else None
            app = get_notion_number(props, "AppID")
            minutes = get_notion_number(props, "PlayTimeMinutes")
            if not text or not (is_valid_month_text(text) or is_valid_year_text(text)):
                raise ValueError("Unidentifiable historical period.")
            if (not period.period_type or not normalize_summary_key(period.period_type, text)
                    or not app or not app.is_integer() or key != f"{text}_{int(app)}"
                    or not minutes or minutes < 0 or not minutes.is_integer() or key in periods):
                blocked.add(text)
                original = (key or "").partition("_")[0]
                if is_valid_year_text(original) or is_valid_month_text(original):
                    blocked.add(original)
                continue
            if key in expected:
                page_id, total, game_id, summary_id = expected[key]
                if (row["id"] != page_id or minutes != total
                        or get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME) != [game_id]
                        or (summary_id and get_notion_relation_id_list(props, SUMMARY_RELATION_PROPERTY_NAME) != [summary_id])):
                    return None
            periods[key] = period
    if expected.keys() - periods.keys():
        return None
    return list(periods.values()), blocked


def summary_index(config):
    rows = query_all_notion_pages(config, config.notion_summary_data_source_id)
    blocked = set()
    for row in rows:
        if not parse_summary_page_key(row):
            text = get_notion_title(row["properties"], "Period")
            if not text or not (is_valid_month_text(text) or is_valid_year_text(text)):
                raise ValueError("Unidentifiable summary period.")
            blocked.add(text)
    index, duplicates = build_summary_page_info_index(rows)
    blocked.update(key[1] for key in duplicates)
    return index, blocked


def sync_summary_count_fields(config, games, periods, blocked, uncertain):
    if not config.notion_summary_data_source_id:
        return len(blocked)
    index, invalid = summary_index(config)
    blocked.update(invalid)
    for _, text in index:
        uncertain.discard("summary:" + text)
    counts = build_summary_count_map(list(games.values()), periods)
    invalid_formulas = set().union(*(g.invalid_formulas for g in games.values()))
    stale_formulas = set().union(*(g.stale_formulas for g in games.values()))
    formula_fields = {NEW_GAME_NUM_PROPERTY_NAME: "Buy", COMPLETE_GAME_NUM_PROPERTY_NAME: "Complete",
                      FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME: "FullAchievement"}
    changes = {}
    issues = set(blocked)
    for key in sorted(counts.keys() | index.keys(), key=sort_summary_key):
        kind, text = key
        if text in blocked:
            continue
        info = index.get(key)
        target = counts.get(key, SummaryCount())
        previous = info.summary_count if info else SummaryCount()
        # An absent period, hidden formula or stale result must not zero a good count.
        fields = build_summary_count_properties(target)
        old = build_summary_count_properties(previous)
        for name, prefix in formula_fields.items():
            if prefix + kind in invalid_formulas:
                fields.pop(name)
                if old[name]["number"] and name != FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME:
                    issues.add(text)
            elif prefix + kind in stale_formulas:
                fields.pop(name)
        if (not config.notion_period_data_source_id or target.played_game_count < previous.played_game_count
                or target.total_playtime_minutes < previous.total_playtime_minutes):
            if config.notion_period_data_source_id:
                issues.add(text)
            fields.pop(PLAYED_GAME_NUM_PROPERTY_NAME)
            fields.pop(TOTAL_PLAYTIME_MINUTES_PROPERTY_NAME)
        if not any(value != old[name] for name, value in fields.items()):
            continue
        try:
            page_id = info.page_id if info else ensure_summary_page(config, build_summary_period_payload(*key), uncertain)
            if not update_notion_page(config, page_id, fields, "summary counts"):
                raise Unconfirmed("Summary update failed.")
            changes[key] = page_id, fields
        except (ValueError, RuntimeError):
            issues.add(text)
    if changes:
        def confirmed():
            actual, invalid = summary_index(config)
            for key, (page_id, fields) in changes.items():
                if key not in actual or key[1] in invalid or actual[key].page_id != page_id:
                    return None
                values = build_summary_count_properties(actual[key].summary_count)
                if any(values[name] != value for name, value in fields.items()):
                    return None
            return True
        reread("SUMMARY_READBACK", confirmed)
    if issues:
        log_warning(f"SUMMARY_CHECK affected_periods={len(issues)} periods={','.join(sorted(issues)[:10])}")
    return len(issues)


def build_summary_page_info_index(
    page_list: list[dict[str, Any]],
) -> tuple[dict[tuple[str, str], SummaryPageInfo], set[tuple[str, str]]]:
    """Build a Period and Type keyed index from summary pages."""

    summary_page_info_index: dict[tuple[str, str], SummaryPageInfo] = {}
    duplicate_key_set: set[tuple[str, str]] = set()

    for page in page_list:
        summary_key = parse_summary_page_key(page)
        if summary_key is None:
            continue

        if summary_key in summary_page_info_index:
            duplicate_key_set.add(summary_key)
            log_error(
                "Duplicate summary row found while building summary count index. "
                f"period={summary_key[1]}, type={summary_key[0]}."
            )
            continue

        page_id = page.get("id")
        if isinstance(page_id, str) and page_id:
            summary_page_info_index[summary_key] = SummaryPageInfo(
                page_id=page_id,
                summary_count=parse_summary_count_from_page(page),
            )

    for duplicate_key in duplicate_key_set:
        summary_page_info_index.pop(duplicate_key, None)

    return summary_page_info_index, duplicate_key_set


def parse_summary_count_from_page(page: dict[str, Any]) -> SummaryCount:
    """Parse current numeric summary count fields from one summary page."""

    property_map = page.get("properties", {})
    if not isinstance(property_map, dict):
        return SummaryCount()

    return SummaryCount(
        new_game_count=int(get_notion_number(property_map, NEW_GAME_NUM_PROPERTY_NAME) or 0),
        complete_game_count=int(get_notion_number(property_map, COMPLETE_GAME_NUM_PROPERTY_NAME) or 0),
        full_achievement_game_count=int(get_notion_number(property_map, FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME) or 0),
        played_game_count=int(get_notion_number(property_map, PLAYED_GAME_NUM_PROPERTY_NAME) or 0),
        total_playtime_minutes=int(get_notion_number(property_map, TOTAL_PLAYTIME_MINUTES_PROPERTY_NAME) or 0),
    )


def parse_summary_page_key(page: dict[str, Any]) -> Optional[tuple[str, str]]:
    """Parse one summary page key as a Period and Type pair."""

    property_map = page.get("properties", {})
    if not isinstance(property_map, dict):
        log_warning("Skipped summary page without valid properties.")
        return None

    period_text = get_notion_title(property_map, "Period")
    period_type = get_notion_select_name(property_map, "Type")
    if not period_text or not period_type:
        log_warning("Skipped summary page without Period or Type.")
        return None

    return normalize_summary_key(period_type, period_text)


def build_summary_count_map(
    notion_game_page_list: list[NotionGamePage],
    period_stat_list: list[PeriodStat],
) -> dict[tuple[str, str], SummaryCount]:
    """Build full summary count values from game rows and period statistic rows."""

    summary_count_map: dict[tuple[str, str], SummaryCount] = {}

    for notion_game_page in notion_game_page_list:
        add_game_field_summary_count(
            summary_count_map,
            notion_game_page,
            notion_game_page.buy_year,
            notion_game_page.buy_month,
            NEW_GAME_NUM_PROPERTY_NAME,
            "buy",
        )
        add_game_field_summary_count(
            summary_count_map,
            notion_game_page,
            notion_game_page.complete_year,
            notion_game_page.complete_month,
            COMPLETE_GAME_NUM_PROPERTY_NAME,
            "complete",
        )
        add_game_field_summary_count(
            summary_count_map,
            notion_game_page,
            notion_game_page.full_achievement_year,
            notion_game_page.full_achievement_month,
            FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME,
            "full_achievement",
        )

    for period_stat in period_stat_list:
        if not period_stat.period_text or not period_stat.period_type:
            log_warning(
                "Skipped PlayedGameNum count for period statistic without Period or Type."
            )
            continue

        summary_key = normalize_summary_key(
            period_stat.period_type,
            period_stat.period_text,
        )
        if summary_key is None:
            continue

        summary_count = get_or_create_summary_count(summary_count_map, summary_key)
        summary_count.played_game_count += 1
        summary_count.total_playtime_minutes += period_stat.playtime_minutes

    return summary_count_map


def add_game_field_summary_count(
    summary_count_map: dict[tuple[str, str], SummaryCount],
    notion_game_page: NotionGamePage,
    year_text: Optional[str],
    month_text: Optional[str],
    count_property_name: str,
    field_group_name: str,
) -> None:
    """Add one game's year and month text fields to summary counts."""

    warn_if_year_month_mismatch(notion_game_page, year_text, month_text, field_group_name)

    if year_text:
        summary_key = normalize_summary_key(
            PERIOD_TYPE_YEAR,
            year_text,
        )
        if summary_key is not None:
            increment_summary_count(summary_count_map, summary_key, count_property_name)

    if month_text:
        summary_key = normalize_summary_key(
            PERIOD_TYPE_MONTH,
            month_text,
        )
        if summary_key is not None:
            increment_summary_count(summary_count_map, summary_key, count_property_name)


def warn_if_year_month_mismatch(
    notion_game_page: NotionGamePage,
    year_text: Optional[str],
    month_text: Optional[str],
    field_group_name: str,
) -> None:
    """Warn when a game's YYYY-MM text field points to a different year than its YYYY field."""

    if not year_text or not month_text:
        return

    year_text = year_text.strip()
    month_text = month_text.strip()
    if not is_valid_year_text(year_text) or not is_valid_month_text(month_text):
        return

    if month_text[:4] != year_text:
        log_warning(
            "Game year and month fields point to different years. "
            f"field_group={field_group_name}. "
            "The values are counted independently and are not corrected automatically."
        )


def increment_summary_count(
    summary_count_map: dict[tuple[str, str], SummaryCount],
    summary_key: tuple[str, str],
    count_property_name: str,
) -> None:
    """Increment one numeric summary count by property name."""

    summary_count = get_or_create_summary_count(summary_count_map, summary_key)
    if count_property_name == NEW_GAME_NUM_PROPERTY_NAME:
        summary_count.new_game_count += 1
    elif count_property_name == COMPLETE_GAME_NUM_PROPERTY_NAME:
        summary_count.complete_game_count += 1
    elif count_property_name == FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME:
        summary_count.full_achievement_game_count += 1
    else:
        log_warning(f"Unknown summary count property name. property_name={count_property_name}")


def get_or_create_summary_count(
    summary_count_map: dict[tuple[str, str], SummaryCount],
    summary_key: tuple[str, str],
) -> SummaryCount:
    """Return an existing SummaryCount or create an empty one."""

    summary_count = summary_count_map.get(summary_key)
    if summary_count is None:
        summary_count = SummaryCount()
        summary_count_map[summary_key] = summary_count

    return summary_count


def normalize_summary_key(period_type: str, period_text: str) -> Optional[tuple[str, str]]:
    """Validate and normalize a Period and Type pair."""

    period_type = period_type.strip()
    period_text = period_text.strip()

    if period_type == PERIOD_TYPE_YEAR:
        if is_valid_year_text(period_text):
            return period_type, period_text
    elif period_type == PERIOD_TYPE_MONTH:
        if is_valid_month_text(period_text):
            return period_type, period_text
    else:
        log_warning("Skipped summary period with unsupported Type.")
        return None

    log_warning(
        "Skipped summary period with invalid Period format. "
        "Check Period and Type."
    )
    return None


def is_valid_year_text(text: str) -> bool:
    """Return true when text is a YYYY year value."""

    return len(text) == 4 and text.isascii() and text.isdigit()


def is_valid_month_text(text: str) -> bool:
    """Return true when text is a YYYY-MM month value."""

    if len(text) != 7 or not text.isascii() or text[4] != "-":
        return False

    year_text = text[:4]
    month_text = text[5:]
    if not year_text.isdigit() or not month_text.isdigit():
        return False

    month = int(month_text)
    return 1 <= month <= 12


def build_summary_period_payload(period_type: str, period_text: str) -> Optional[PeriodPayload]:
    """Build a PeriodPayload used to create a missing summary row."""

    summary_key = normalize_summary_key(period_type, period_text)
    if summary_key is None:
        return None

    if period_type == PERIOD_TYPE_YEAR:
        year = int(period_text)
        month: Optional[int] = None
    else:
        year = int(period_text[:4])
        month = int(period_text[5:])

    return PeriodPayload(
        period_id=period_text,
        period_text=period_text,
        period_type=period_type,
        year=year,
        month=month,
        name=period_text,
    )


def build_summary_count_properties(summary_count: SummaryCount) -> dict[str, Any]:
    """Build Notion properties for full recomputed summary counts."""

    return {
        NEW_GAME_NUM_PROPERTY_NAME: {"number": summary_count.new_game_count},
        COMPLETE_GAME_NUM_PROPERTY_NAME: {"number": summary_count.complete_game_count},
        FULL_ACHIEVEMENT_GAME_NUM_PROPERTY_NAME: {"number": summary_count.full_achievement_game_count},
        PLAYED_GAME_NUM_PROPERTY_NAME: {"number": summary_count.played_game_count},
        TOTAL_PLAYTIME_MINUTES_PROPERTY_NAME: {"number": summary_count.total_playtime_minutes},
    }


def sort_summary_key(summary_key: tuple[str, str]) -> tuple[str, int]:
    """Sort summary keys by Period text and then Year before Month."""

    period_type, period_text = summary_key
    type_order = 0 if period_type == PERIOD_TYPE_YEAR else 1
    return period_text, type_order


def build_period_stat_properties(
    steam_game: SteamGame,
    period_payload: PeriodPayload,
    game_page_id: str,
    summary_page_id: Optional[str],
    playtime_minutes: int,
) -> dict[str, Any]:
    """Build Notion properties for one period statistic row."""

    property_map = {
        "Name": build_title_property(period_payload.name),
        "PeriodID": build_rich_text_property(period_payload.period_id),
        "Period": build_select_property(period_payload.period_text),
        "Type": build_select_property(period_payload.period_type),
        "Year": build_select_property(f"{period_payload.year:04d}"),
        "Month": build_optional_select_property(
            str(period_payload.month) if period_payload.month is not None else None
        ),
        "AppID": {"number": steam_game.app_id},
        "PlayTimeMinutes": {"number": playtime_minutes},
        GAME_LOG_RELATION_PROPERTY_NAME: build_relation_property(game_page_id),
    }

    if summary_page_id:
        property_map[SUMMARY_RELATION_PROPERTY_NAME] = build_relation_property(summary_page_id)

    return property_map


def build_game_summary_properties(
    notion_game_page: Optional[NotionGamePage],
    period_sync_result: PeriodSyncResult,
) -> dict[str, Any]:
    """Build game table properties that append summary relations and grouping tags."""

    property_map: dict[str, Any] = {}

    if period_sync_result.year_summary_page_id and period_sync_result.year_text:
        existing_year_summary_page_id_list = (
            notion_game_page.year_summary_page_id_list if notion_game_page is not None else []
        )
        existing_played_year_name_list = (
            notion_game_page.played_year_name_list if notion_game_page is not None else []
        )
        property_map[YEAR_SUMMARY_RELATION_PROPERTY_NAME] = build_relation_list_property(
            merge_unique_text_list(existing_year_summary_page_id_list, [period_sync_result.year_summary_page_id])
        )
        property_map[PLAYED_YEAR_PROPERTY_NAME] = build_multi_select_property(
            merge_unique_text_list(existing_played_year_name_list, [period_sync_result.year_text])
        )

    if period_sync_result.month_summary_page_id and period_sync_result.month_text:
        existing_month_summary_page_id_list = (
            notion_game_page.month_summary_page_id_list if notion_game_page is not None else []
        )
        existing_played_month_name_list = (
            notion_game_page.played_month_name_list if notion_game_page is not None else []
        )
        property_map[MONTH_SUMMARY_RELATION_PROPERTY_NAME] = build_relation_list_property(
            merge_unique_text_list(existing_month_summary_page_id_list, [period_sync_result.month_summary_page_id])
        )
        property_map[PLAYED_MONTH_PROPERTY_NAME] = build_multi_select_property(
            merge_unique_text_list(existing_played_month_name_list, [period_sync_result.month_text])
        )

    return property_map


def print_summary(stats: SyncStats) -> None:
    """Print sync summary counters."""

    log_info("Sync summary:")
    log_info(f"  created_game_count={stats.created_game_count}")
    log_info(f"  updated_game_count={stats.updated_game_count}")
    log_info(f"  unchanged_game_count={stats.unchanged_game_count}")
    log_info(f"  created_playtime_record_count={stats.created_playtime_record_count}")
    log_info(f"  skipped_extra_notion_game_count={stats.skipped_extra_notion_game_count}")
    log_info(f"  error_count={stats.error_count}")


def build_sync_mode(is_initial_sync: bool, is_same_day_repeat: bool) -> str:
    """Return the sync log Mode value for the current run."""

    if is_initial_sync:
        return SYNC_MODE_INITIAL

    if is_same_day_repeat:
        return SYNC_MODE_SAME_DAY_REPEAT

    return SYNC_MODE_DAILY


def plan_scope(config):
    # Do not replay a plan against another Steam account or another set of tables.
    sources = [config.steam_id64, config.notion_game_data_source_id, config.notion_playtime_data_source_id,
               config.notion_period_data_source_id, config.notion_summary_data_source_id, config.notion_sync_log_data_source_id]
    return hashlib.sha256("|".join(s.replace("-", "") for s in sources).encode()).hexdigest()


def verify_blank_baseline(config, old):
    # Old SameDayRepeat could create a game page with both fields blank. Never
    # replace a lost cumulative value with zero when there is accounting history.
    if (old.unrecord_playtime_minutes is not None or
            query_all_notion_pages(config, config.notion_playtime_data_source_id, by_app(old.app_id))):
        raise Conflict("Missing cumulative baseline with existing history. Check the game table.")
    log_info("Legacy game with no baseline or history. Applying first-discovery rule.")


def make_plan(config, state, now, games, steam_games):
    initial = state.latest_index == 0
    repeat = state.last_update_datetime is not None and state.last_update_datetime.date() == now.date()
    mode = build_sync_mode(initial, repeat)
    changes = []
    stats = SyncStats()
    needs_progress = mode == SYNC_MODE_DAILY
    for game in steam_games:
        old = games.get(game.app_id)
        before = old.total_playtime_minutes if old else 0
        if old and before is None:
            verify_blank_baseline(config, old)
        first_seen = not old or before is None
        if first_seen and repeat:
            needs_progress = True
        if game.total_playtime_minutes < (before or 0):
            raise Conflict("Steam total decreased. Check before retrying.")
        unrecord = get_new_game_unrecord_playtime_minutes(game, initial) if first_seen else None
        ensure_header_image_url(game, old.header_image_url if old else None)
        if old and not game_page_needs_update(game, old, not repeat, unrecord):
            stats.unchanged_game_count += 1
            continue
        if old:
            stats.updated_game_count += 1
        else:
            stats.created_game_count += 1
        delta = 0
        if mode == SYNC_MODE_DAILY and (not first_seen or unrecord == 0):
            delta = game.total_playtime_minutes - (before or 0)
        if delta:
            stats.created_playtime_record_count += 1
        # Keep optional dates out of the frozen V2 plan, including its read-back comparison.
        snapshot = asdict(game)
        if snapshot["achievement_info"] is not None:
            snapshot["achievement_info"].pop("full_date")
        changes.append({
            "game": snapshot, "id": old.page_id if old else None, "before": before,
            "unrecord_before": old.unrecord_playtime_minutes if old else None,
            "unrecord": unrecord, "delta": delta,
        })

    extra = sorted(set(games) - {game.app_id for game in steam_games})
    stats.skipped_extra_notion_game_count = len(extra)
    clear_recent = [app_id for app_id in extra
                    if games[app_id].recent_played or games[app_id].recent_played_time_minutes is not None]
    return {
        **({"progress": 1} if needs_progress else {}),
        "version": sync_plan.VERSION, "scope": plan_scope(config),
        "index": state.latest_index + 1, "mode": mode, "created": format_beijing_datetime_for_notion(now),
        "sync_date": get_beijing_date_text(now), "record_date": get_beijing_record_date_text(now),
        "changes": changes, "clear_recent": clear_recent,
        "stats": asdict(stats), "steam_count": len(steam_games), "notion_count": len(games),
    }


def log_properties(plan, status, errors=0):
    stats = SyncStats(**plan["stats"])
    stats.error_count = errors
    return build_sync_log_properties(
        str(plan["index"]), datetime.fromisoformat(plan["created"]), plan["mode"], status,
        stats, plan["steam_count"], plan["notion_count"],
    )


def read_record(config, page_id, *, verify_progress=False):
    blocks = read_pages(config, f"https://api.notion.com/v1/blocks/{page_id}/children")
    if not blocks:
        return None
    plan, progress = sync_plan.decode_record(blocks)
    if progress:
        block_id = progress["block_id"]
        if not block_id:
            raise Conflict("Missing progress block ID.")
        if verify_progress:
            # A stale listing could roll back a cursor or hide outstanding repairs.
            result = notion_request(config, "GET", f"https://api.notion.com/v1/blocks/{block_id}")
            if (not result.ok or result.data.get("id") != block_id
                    or sync_plan.block_text(result.data) != sync_plan.block_text(blocks[-1])):
                raise Unconfirmed("Progress listing disagrees with the saved block.")
    return plan, progress


def read_pending_plan(config, state, *, resuming=False):
    record = reread("PLAN_READ", lambda: read_record(config, state.pending_page_id, verify_progress=resuming))
    plan, progress = record
    if plan["scope"] != plan_scope(config):
        raise ScopeConflict("Account or data source mismatch.")
    if (plan["index"] != state.latest_index
            or plan["mode"] != state.mode or plan["mode"] not in ("Initial", "Daily", "SameDayRepeat")
            or (plan["mode"] == "SameDayRepeat" and not progress)
            or plan["sync_date"] != get_beijing_date_text(state.last_update_datetime)
            or plan["record_date"] != get_beijing_record_date_text(state.last_update_datetime)):
        raise Conflict("Pending plan does not match the account, data sources or sync log.")
    return record


def previous_repairs(config, state):
    # Ignore old manual refreshes with no body. A successful log page is never edited.
    for index, page_id, mode, errors, has_body in sorted(state.completed, reverse=True):
        try:
            if has_body or (errors and mode == SYNC_MODE_DAILY):
                record = reread("PREVIOUS_PLAN", lambda: read_record(config, page_id, verify_progress=bool(errors)))
            else:
                record = read_record(config, page_id, verify_progress=bool(errors))
        except ValueError:
            log_error(f"PREVIOUS_PLAN plan={index} action=check_saved_body")
            raise
        if not record:
            continue
        plan, progress = record
        if plan["index"] != index or plan["scope"] != plan_scope(config) or plan["mode"] != mode:
            log_error("SCOPE_MISMATCH. Check Steam ID and data source IDs.")
            raise ScopeConflict("Previous plan belongs to a different account or data source.")
        return progress["repairs"] if progress else []
    return []


def save_plan(config, plan):
    body, info = sync_plan.prepare_request(
        plan, config.notion_sync_log_data_source_id, log_properties(plan, SYNC_STATUS_RUNNING)
    )
    log_info(f"Sync plan {info}")
    result = notion_request(config, "POST", "https://api.notion.com/v1/pages", json_body=body)
    page_id = result.data.get("id") if result.ok else None

    def confirm():
        saved = load_sync_log_state(config)
        if not saved.pending_page_id:
            return None
        if page_id and saved.pending_page_id != page_id:
            raise Conflict("Unexpected plan page.")
        actual, progress = read_pending_plan(config, saved)
        if actual != plan or (progress and (progress["started"] or progress["repairs"])):
            raise Conflict("Plan read-back differs. No business data written.")
        return saved.pending_page_id, progress

    # A lost response can still have committed the plan. Only read after the first POST.
    try:
        return reread("PLAN_SAVE", confirm)
    except ScopeConflict:
        raise
    except ValueError:
        log_error(f"PLAN_VALIDATION plan={plan['index']} action=manual_check")
        if page_id:
            update_notion_page(config, page_id, {SYNC_LOG_ERROR_NUM_PROPERTY_NAME: {"number": 1}}, "plan validation")
        raise


def write_progress(config, progress, started, repairs):
    if started < progress["started"]:
        raise Conflict("Creation progress moved backwards.")
    block = sync_plan.progress_block(progress["digest"], started, repairs)
    block_id = progress["block_id"]
    url = f"https://api.notion.com/v1/blocks/{block_id}"
    result = notion_request(config, "PATCH", url, json_body={"code": {"rich_text": block["code"]["rich_text"]}})

    def confirmed(response):
        return (response.ok and response.data.get("id") == block_id
                and sync_plan.block_text(response.data) == sync_plan.block_text(block))

    if not confirmed(result):
        reread("PROGRESS_WRITE", lambda: True if confirmed(notion_request(config, "GET", url)) else None)
    progress.update(started=started, repairs=repairs)


def query_one(config, source, filters):
    rows = query_all_notion_pages(config, source, filters)
    if len(rows) > 1:
        raise Conflict("Duplicate records for one business key.")
    return rows[0] if rows else None


def by_app(app_id):
    return {"property": "AppID", "number": {"equals": app_id}}


def lookup_daily(config, day, app_id):
    return query_one(config, config.notion_playtime_data_source_id, {"and": [
        by_app(app_id), {"property": "Date", "date": {"equals": day}},
    ]})


def lookup_game(config, app_id):
    row = query_one(config, config.notion_game_data_source_id, by_app(app_id))
    if row is None:
        return None
    game = parse_game_rows(config, [row]).get(app_id)
    if not game or game.app_id != app_id:
        raise Conflict(f"GAME_IDENTITY page_end={row['id'][-8:]} Wrong game on targeted read.")
    return game


def lookup_started(label, lookup):
    try:
        return reread(label, lookup)
    except Unconfirmed as error:
        log_error(f"{label} CREATE_UNCONFIRMED matched=0 action=manual_check")
        raise Conflict("A create may already have committed. Check the indicated operation.") from error


def reconcile_create(config, progress, sequence, label, existing, lookup, uncertain=False):
    # Count every potential create, including those reused on this replay.
    log_info(f"stage={label} operation={sequence} matched={int(existing is not None)}")
    if existing is not None:
        return existing
    if uncertain or (progress and sequence <= progress["started"]):
        return lookup_started(label, lookup)
    found = lookup()
    if not found and progress:
        write_progress(config, progress, sequence, progress["repairs"])
    return found


def day_records(config, record_date):
    rows = query_all_notion_pages(config, config.notion_playtime_data_source_id,
                                  {"property": "Date", "date": {"equals": record_date}})
    records = {}
    for row in rows:
        value = get_notion_number(row["properties"], "AppID")
        if not value or value <= 0 or not value.is_integer():
            raise Conflict("Invalid AppID on daily row.")
        app_id = int(value)
        records.setdefault(app_id, []).append(row)
    return records


def validate_daily(rows, change, record_date, game_id, *, allow_missing_link=False):
    if not rows:
        return
    props = rows[0]["properties"]
    game = change["game"]
    links = get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME)
    if (len(rows) != 1 or not game_id or not rows[0].get("id")
            or props["Date"]["date"]["start"] != record_date
            or get_notion_number(props, "AppID") != game["app_id"]
            or get_notion_number(props, "TotalPlaytimeMinutes") != game["total_playtime_minutes"]
            or get_notion_number(props, "DeltaMinutes") != change["delta"]
            or (links != [game_id] and not (allow_missing_link and not links))):
        log_error(f"DAILY_CONFLICT matched={len(rows)} action=manual_check")
        raise Conflict("Conflicting or duplicate daily record.")


def planned_game(change):
    data = dict(change["game"])
    if data["achievement_info"] is not None:
        data["achievement_info"] = AchievementInfo(**data["achievement_info"])
    return SteamGame(**data)


def save_game(config, game, old, change, repeat):
    if change["id"] and (not old or old.page_id != change["id"]):
        raise Conflict("Original game page missing or replaced.")
    first_seen = not change["id"] or change["before"] is None
    if repeat and first_seen:
        # Leave short first sessions for tomorrow. Freeze only a newly discovered long history.
        game.total_playtime_minutes = change["unrecord"]
        game.achievement_info = None
    include_time = not repeat or first_seen
    if old and include_time:
        baseline = (change["before"], change["unrecord_before"])
        target = (game.total_playtime_minutes, change["unrecord"] if change["unrecord"] is not None
                  else change["unrecord_before"])
        allowed = (baseline, target) if change["id"] else (target,)
        if (old.total_playtime_minutes, old.unrecord_playtime_minutes) not in allowed:
            raise Conflict("Playtime changed outside pending plan.")
    if old and not game_page_needs_update(game, old, include_time, change["unrecord"]):
        return old.page_id
    props = build_game_properties(game, include_time, change["unrecord"])
    if old:
        if not update_notion_page(config, old.page_id, props, "game", game.header_image_url, game.icon_image_url):
            raise Unconfirmed("Game update not confirmed.")
        return old.page_id
    page_id = create_notion_page(config, config.notion_game_data_source_id, props, "game",
                                 game.header_image_url, game.icon_image_url)
    if page_id:
        return page_id
    return lookup_started("GAME_CREATE", lambda: lookup_game(config, game.app_id)).page_id


def ensure_daily(config, change, day, game_id, row):
    game = planned_game(change)
    if row:
        validate_daily([row], change, day, game_id, allow_missing_link=True)
        if not get_notion_relation_id_list(row["properties"], GAME_LOG_RELATION_PROPERTY_NAME):
            links = {GAME_LOG_RELATION_PROPERTY_NAME: build_relation_property(game_id)}
            if not update_notion_page(config, row["id"], links, "daily game link"):
                raise Unconfirmed("Daily relation not confirmed.")
        return row["id"]
    props = build_playtime_properties(game, change["delta"], day, game_id)
    page_id = create_notion_page(config, config.notion_playtime_data_source_id, props, "daily")
    if page_id:
        return page_id
    row = lookup_started("DAILY_CREATE", lambda: lookup_daily(config, day, game.app_id))
    validate_daily([row], change, day, game_id)
    return row["id"]


def apply_core(config, plan, games, progress, resuming):
    repeat = plan["mode"] == SYNC_MODE_SAME_DAY_REPEAT
    initial = plan["mode"] == SYNC_MODE_INITIAL
    day = plan["record_date"]
    records = day_records(config, day) if any(c["delta"] for c in plan["changes"]) else {}
    sequence = 0
    legacy_ambiguous = resuming and not progress and not initial
    expected = {}
    daily = {}
    for item, change in enumerate(plan["changes"], 1):
        game = planned_game(change)
        app_id = game.app_id
        old = games.get(app_id)
        rows = records.get(app_id, [])
        if not initial:
            log_info(f"plan={plan['index']} item={item}/{len(plan['changes'])} stage=core")
        # Old V2 processed rows serially. A verified unchanged baseline shows that
        # subsequent rows were not reached, even when the old plan has no cursor.
        if (legacy_ambiguous and change["id"] and change["delta"] and not rows
                and (old.total_playtime_minutes or 0) == change["before"]):
            verified = reread("LEGACY_BASELINE", lambda: lookup_game(config, app_id))
            if verified.page_id != old.page_id or verified.total_playtime_minutes != old.total_playtime_minutes:
                raise Unconfirmed("Legacy baseline changed. Check the pending plan.")
            legacy_ambiguous = False
        if old and old.total_playtime_minutes is None and resuming:
            verify_blank_baseline(config, old)
            # Pre-progress V2 used 0 in the frozen plan for a blank baseline.
            if not progress and change["before"] == 0:
                old.total_playtime_minutes = 0
        if not change["id"] and not initial:
            sequence += 1
            old = reconcile_create(config, progress, sequence, "GAME_LOOKUP", old,
                                   lambda: lookup_game(config, app_id), legacy_ambiguous)
        if change["delta"]:
            validate_daily(rows, change, day, old.page_id if old else None, allow_missing_link=True)
        # An existing cumulative value equal to the target is ambiguous for a pre-cursor plan.
        legacy_uncertain = legacy_ambiguous and old and old.total_playtime_minutes == game.total_playtime_minutes
        game_id = save_game(config, game, old, change, repeat)
        expected[app_id] = (game_id, game, change)
        if change["delta"]:
            sequence += 1
            row = reconcile_create(config, progress, sequence, "DAILY_LOOKUP", rows[0] if rows else None,
                                   lambda: lookup_daily(config, day, app_id), legacy_uncertain)
            daily[app_id] = ensure_daily(config, change, day, game_id, row)

    for app_id in plan["clear_recent"]:
        old = games.get(app_id) or reread("RECENT_LOOKUP", lambda: lookup_game(config, app_id))
        props = {RECENT_PLAYED_PROPERTY_NAME: {"number": 0}, RECENT_PLAYED_TIME_MINUTES_PROPERTY_NAME: {"number": None}}
        if not update_notion_page(config, old.page_id, props, "clear recent"):
            raise Unconfirmed("Failed to clear recent game fields.")

    identities = {game.page_id: app_id for app_id, game in games.items()}
    identities.update({page_id: app_id for app_id, (page_id, _, _) in expected.items()})
    saved = reread("GAME_READBACK", lambda: load_games(config, identities))

    def verified_game(app_id, current):
        if not current:
            return None
        if app_id in expected:
            page_id, game, change = expected[app_id]
            if current.page_id != page_id:
                raise Conflict("Game page ID changed.")
            if not repeat or not change["id"] or change["before"] is None:
                unrecord = change["unrecord"] if change["unrecord"] is not None else change["unrecord_before"]
                if (current.total_playtime_minutes != game.total_playtime_minutes
                        or current.unrecord_playtime_minutes != unrecord):
                    return None
            elif (current.total_playtime_minutes != change["before"]
                  or current.unrecord_playtime_minutes != change["unrecord_before"]):
                raise Conflict("Baseline changed during same-day refresh.")
        elif current.page_id != games[app_id].page_id:
            raise Conflict("Unexpected game identity.")
        return current

    for app_id in games.keys() | expected.keys():
        if not verified_game(app_id, saved.get(app_id)):
            # Reconcile only the missing row. Do not repeatedly scan a large library.
            saved[app_id] = reread("GAME_READBACK", lambda: verified_game(app_id, lookup_game(config, app_id)))

    if daily:
        stored = day_records(config, day)
        for app_id, page_id in daily.items():
            game_id, game, change = expected[app_id]
            rows = stored.get(app_id)
            if not rows:
                rows = [reread("DAILY_READBACK", lambda: lookup_daily(config, day, app_id))]
            validate_daily(rows, change, day, game_id, allow_missing_link=True)
            if rows[0]["id"] != page_id:
                raise Conflict("Daily page ID changed.")
            if not get_notion_relation_id_list(rows[0]["properties"], GAME_LOG_RELATION_PROPERTY_NAME):
                def check_link():
                    row = lookup_daily(config, day, app_id)
                    if not row or not get_notion_relation_id_list(row["properties"], GAME_LOG_RELATION_PROPERTY_NAME):
                        return None
                    validate_daily([row], change, day, game_id)
                    return row if row["id"] == page_id else None
                reread("DAILY_GAME_LINK", check_link)
    return saved, [[day, app_id, page_id, expected[app_id][2]["delta"], expected[app_id][1].total_playtime_minutes]
                   for app_id, page_id in daily.items()]


def period_lookup(config, payload, game):
    row = query_one(config, config.notion_period_data_source_id,
                    {"property": "PeriodID", "rich_text": {"equals": payload.period_id}})
    if row is None:
        row = query_one(config, config.notion_period_data_source_id, {"and": [
            by_app(game.app_id), {"property": "Period", "select": {"equals": payload.period_text}},
        ]})
    if row:
        props = row["properties"]
        links = get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME)
        if (get_notion_rich_text(props, "PeriodID") != payload.period_id
                or get_notion_number(props, "AppID") != game.app_id
                or get_notion_select_name(props, "Period") != payload.period_text
                or get_notion_select_name(props, "Type") != payload.period_type
                or links not in ([], [game.page_id])):
            raise ValueError("Period identity conflict.")
    return row


def daily_values(row):
    props = row["properties"]
    return (props["Date"]["date"]["start"], get_notion_number(props, "DeltaMinutes"),
            get_notion_number(props, "TotalPlaytimeMinutes"))


def history_totals(config, game, task, payloads, existing, already_applied, current_task):
    day, app_id, daily_id, delta, total = task
    year = int(day[:4])
    rows = query_all_notion_pages(config, config.notion_playtime_data_source_id, {"and": [
        by_app(app_id),
        {"property": "Date", "date": {"on_or_after": f"{year}-01-01"}},
        {"property": "Date", "date": {"before": f"{year + 1}-01-01"}},
    ]})
    totals = {payload.period_text: 0 for payload in payloads}
    current = None
    seen = {}
    for row in rows:
        props = row["properties"]
        fingerprint = daily_values(row)
        stamp, minutes, cumulative = fingerprint
        links = get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME)
        if current_task and (stamp == day or row["id"] == daily_id):
            if (current or stamp != day or row["id"] != daily_id or minutes != delta or cumulative != total
                    or get_notion_number(props, "AppID") != app_id
                    or links != [game.page_id]):
                raise DailyConflict("Verified daily row changed or duplicated.")
        if (get_notion_number(props, "AppID") != app_id or date.fromisoformat(stamp).year != year
                or minutes is None or not minutes.is_integer() or minutes < 0 or fingerprint in seen
                or links not in ([], [game.page_id])):
            raise ValueError("Ambiguous history. Check manual entries.")
        seen[fingerprint] = row["id"]
        if stamp == day:
            if (current or row["id"] != daily_id or minutes != delta or cumulative != total
                    or links != [game.page_id]):
                raise ValueError("Daily history differs from the verified row.")
            current = props
        for text in totals:
            if stamp.startswith(text):
                totals[text] += int(minutes)
    if current is None:
        return None
    verify_history = False
    for payload, row in zip(payloads, existing):
        if not row:
            continue
        old = get_notion_number(row["properties"], "PlayTimeMinutes")
        value = totals[payload.period_text]
        if old is None or value < old:
            return None
        if value < old + delta:
            if payload.period_id not in already_applied:
                return None
            verify_history = True
    if verify_history:
        # A replay may already be counted. Equal totals can also hide a missing
        # day of the same length. Cross-check by AppID without the date filter.
        history = query_all_notion_pages(config, config.notion_playtime_data_source_id, by_app(app_id))
        same_year = [r for r in history if r["properties"]["Date"]["date"]["start"].startswith(f"{year}-")]
        if len(same_year) != len(seen) or {daily_values(r): r["id"] for r in same_year} != seen:
            return None
    return totals, current


def rebuild_game_periods(config, game, task, expected, uncertain, current_task, resuming):
    day, app_id, daily_id, delta, total = task
    payloads = build_period_payload_list(game, date.fromisoformat(day))
    existing = [period_lookup(config, p, game) for p in payloads]
    # A recovery or an earlier repair can already include today's delta.
    already_applied = {p.period_id for p in payloads} if resuming or not current_task else expected.keys()
    totals, daily_props = reread("PERIOD_HISTORY", lambda: history_totals(
        config, game, task, payloads, existing, already_applied, current_task))
    period_ids, summary_ids = [], []
    old_links = get_notion_relation_id_list(daily_props, PERIOD_RELATION_PROPERTY_NAME)
    if set(old_links) - {row["id"] for row in existing if row}:
        raise ValueError("Check existing daily links before creating periods.")
    for payload, row in zip(payloads, existing):
        key = payload.period_id
        summary_id = None
        if config.notion_summary_data_source_id:
            linked = get_notion_relation_id_list(row["properties"], SUMMARY_RELATION_PROPERTY_NAME) if row else []
            summary_id = ensure_summary_page(config, payload, uncertain, linked)
            if linked and linked != [summary_id]:
                raise ValueError("Period points to a different summary.")
        summary_ids.append(summary_id)
        minutes = totals[payload.period_text]
        props = build_period_stat_properties(game, payload, game.page_id, summary_id, minutes)
        if row:
            page_id = row["id"]
            uncertain.discard(key)
            if not update_notion_page(config, page_id, props, "period"):
                raise Unconfirmed("Period update failed.")
        else:
            if key in uncertain:
                raise Unconfirmed("Period create still unconfirmed.")
            uncertain.add(key)
            page_id = create_notion_page(config, config.notion_period_data_source_id, props, "period")
            if not page_id:
                page_id = reread("PERIOD_CREATE", lambda: period_lookup(config, payload, game))["id"]
        period_ids.append(page_id)
        expected[key] = (page_id, minutes, game.page_id, summary_id)

    if set(old_links) != set(period_ids):
        relations = {PERIOD_RELATION_PROPERTY_NAME: build_relation_list_property(period_ids)}
        if not update_notion_page(config, daily_id, relations, "daily period links"):
            raise Unconfirmed("Daily link update failed.")
    result = PeriodSyncResult(period_ids, *summary_ids, payloads[0].period_text, payloads[1].period_text)
    if summary_ids[0]:
        complete_game_links(config, game)
    props = build_game_summary_properties(game, result)
    if props:
        if not update_notion_page(config, game.page_id, props, "game summary links"):
            raise Unconfirmed("Game link update failed.")
        # A second repair for this game must merge with links written in this run.
        for prop, attr in ((MONTH_SUMMARY_RELATION_PROPERTY_NAME, game.month_summary_page_id_list),
                           (YEAR_SUMMARY_RELATION_PROPERTY_NAME, game.year_summary_page_id_list)):
            attr[:] = get_notion_relation_id_list(props, prop)
        game.played_month_name_list = get_notion_multi_select_name_list(props, PLAYED_MONTH_PROPERTY_NAME)
        game.played_year_name_list = get_notion_multi_select_name_list(props, PLAYED_YEAR_PROPERTY_NAME)

    def confirmed():
        # A changed core row is more serious than delayed visibility of its statistics.
        try:
            row = lookup_daily(config, day, app_id)
            if not row:
                return None
            props = row["properties"]
            if (row["id"] != daily_id or daily_values(row) != (day, delta, total)
                    or get_notion_number(props, "AppID") != app_id
                    or get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME) != [game.page_id]):
                raise Conflict("Daily values or game identity changed.")
            saved = lookup_game(config, app_id) if summary_ids[0] else None
            if saved and saved.page_id != game.page_id:
                raise Conflict("Game page replaced.")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            if current_task:
                raise DailyConflict("Core row changed during the final link check.") from error
            raise
        if set(get_notion_relation_id_list(props, PERIOD_RELATION_PROPERTY_NAME)) != set(period_ids):
            return None
        if summary_ids[0]:
            if saved:
                complete_game_links(config, saved)
            if (not saved
                    or summary_ids[0] not in saved.year_summary_page_id_list
                    or summary_ids[1] not in saved.month_summary_page_id_list
                    or day[:4] not in saved.played_year_name_list or day[:7] not in saved.played_month_name_list):
                return None
        return True
    reread("STAT_LINKS", confirmed)


def sync_derived(config, games, tasks, previous, resuming):
    # Only failed per-game work and unconfirmed creates need persistence.
    # Summaries are scanned on every run, including days with no new minutes.
    uncertain = {item for item in previous if isinstance(item, str)}
    work = {tuple(item) for item in previous if isinstance(item, list)}
    current = set(map(tuple, tasks)) if config.notion_period_data_source_id else set()
    work.update(current)
    expected, blocked, failed = {}, set(), []
    for number, task in enumerate(sorted(work), 1):
        day, app_id, *_ = task
        try:
            if app_id not in games:
                raise ValueError("Game for repair missing.")
            rebuild_game_periods(config, games[app_id], task, expected, uncertain, task in current, resuming)
        except DailyConflict:
            raise
        except (ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
            log_warning(f"PERIOD_CHECK item={number} error={type(error).__name__}")
            failed.append(list(task))
            blocked.update((day[:4], day[:7]))
    periods = []
    if expected or config.notion_summary_data_source_id:
        try:
            periods, invalid = reread("PERIOD_READBACK", lambda: summary_sources(config, expected))
            blocked.update(invalid)
            uncertain.difference_update(expected)
        except (ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
            log_warning(f"PERIOD_READBACK error={type(error).__name__}")
            return max(1, len(work)), [list(t) for t in sorted(work)] + sorted(uncertain)
    try:
        issues = sync_summary_count_fields(config, games, periods, blocked, uncertain)
    except (ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
        # The full summary calculation is repeated on every run, even with no changes.
        log_warning(f"SUMMARY_CHECK error={type(error).__name__}")
        issues = 1
    return max(issues, len(failed), len(uncertain)), failed + sorted(uncertain)


def fill_achievement_dates(config, steam_games, before, saved):
    """Best effort after C has been confirmed. Never write based on a stored plan or retry a PATCH."""
    filled = failed = 0
    # Space pairs, keeping the time between the last empty check and its PATCH as short as possible.
    limiter = RequestRateLimiter(0.7)
    for game in steam_games:
        info = game.achievement_info
        if not info or not info.full_date or not 0 < info.total_achievement == info.achieved_achievement:
            continue
        old = before.get(game.app_id)
        current = saved.get(game.app_id)
        if (not current or not current.empty_full_date_id or type(game.app_id) is not int or game.app_id <= 0
                or (old and (old.page_id != current.page_id or old.empty_full_date_id != current.empty_full_date_id
                             or (old.total_achievement or 0) > info.total_achievement))):
            continue
        url = "https://api.notion.com/v1/pages/" + current.page_id
        try:
            limiter.wait()
            # A may have changed since GAME_READBACK. Require the same page, source, game and empty property.
            check = send_http_request("GET", url, headers=notion_headers(config), single_attempt=True)
            if not check.ok:
                failed += 1
                if check.status_code in (None, 401, 429, 529):
                    break
                continue
            page = check.data
            props = page["properties"]
            source = page["parent"]["data_source_id"]
            if (page.get("id") != current.page_id or page.get("archived") or page.get("in_trash")
                    or page["parent"].get("type", "data_source_id") != "data_source_id"
                    or source.replace("-", "").lower() != config.notion_game_data_source_id.replace("-", "").lower()
                    or props["AppID"].get("type", "number") != "number"
                    or get_notion_number(props, "AppID") != game.app_id
                    or get_notion_number(props, "TotalAchievement") != info.total_achievement
                    or get_notion_number(props, "AchievedAchievement") != info.total_achievement
                    or empty_full_date_id(props) != current.empty_full_date_id):
                continue
            body = {"properties": {notion_tools.FULL_ACHIEVEMENT_DATE: build_date_property(info.full_date)}}
            result = send_http_request("PATCH", url, headers=notion_headers(config), json_body=body, single_attempt=True)
            if result.ok and result.data.get("id") == current.page_id:
                filled += 1
            else:
                failed += 1
                if result.status_code in (None, 401, 429, 529):
                    break
        except RateLimited:
            failed += 1
            break
        except Exception as error:
            # Only this post-commit request pair is optional. Never log response text or identifiers.
            log_info(f"Optional date skipped ({type(error).__name__}).")
            failed += 1
    if filled or failed:
        log_info(f"Optional achievement dates: filled={filled} unconfirmed={failed}. No immediate retry.")


def finish_plan(config, plan, page_id, progress, games, previous, *, resuming=False, steam_games=()):
    try:
        if resuming:
            # Check every frozen identity before replaying even the first change.
            originals = {c["id"]: c["game"]["app_id"] for c in plan["changes"] if c["id"]}
            games = load_games(config, originals)
            for original_id, app_id in originals.items():
                if app_id not in games:
                    games[app_id] = reread("GAME_LOOKUP", lambda: lookup_game(config, app_id))
                if games[app_id].page_id != original_id:
                    raise Conflict(f"GAME_IDENTITY page_end={original_id[-8:]} Original game page replaced.")
            new_apps = {c["game"]["app_id"] for c in plan["changes"] if not c["id"]}
            if len(games.keys() - new_apps) < plan["notion_count"]:
                raise Unconfirmed("Pending plan's original library is incomplete.")
        saved_games, tasks = apply_core(config, plan, games, progress, resuming)
        pending = previous + (progress["repairs"] if progress else [])
        errors, repairs = sync_derived(config, saved_games, tasks, pending, resuming)
        if plan.get("recent_unavailable"):
            errors += 1
        if repairs and not progress:
            # Legacy plans cannot safely carry new recovery metadata.
            raise Unconfirmed("Cannot defer incomplete statistics without a progress block.")
        if progress and progress["repairs"] != repairs:
            write_progress(config, progress, progress["started"], repairs)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        if page_id:
            update_notion_page(config, page_id, {SYNC_LOG_ERROR_NUM_PROPERTY_NAME: {"number": 1}}, "manual check")
        log_error(f"MANUAL_CHECK plan={plan['index']} error={type(error).__name__}")
        raise
    props = log_properties(plan, SYNC_STATUS_SUCCESS, errors)
    if page_id:
        # Timeout after commit is possible. Decide from the log, never by replaying a POST.
        update_notion_page(config, page_id, props, "complete sync plan")
    else:
        page_id = create_notion_page(config, config.notion_sync_log_data_source_id, props, "same day repeat")

    def completed():
        state = load_sync_log_state(config)
        if (state.pending_page_id or state.latest_index != plan["index"] or state.mode != plan["mode"]
                or (page_id and state.latest_page_id != page_id)
                or get_beijing_date_text(state.last_update_datetime) != plan["sync_date"]
                or state.status != SYNC_STATUS_SUCCESS or state.error_count != errors):
            return None
        return state
    state = reread("LOG_COMPLETION", completed)
    stats = SyncStats(**plan["stats"])
    stats.error_count = errors
    print_summary(stats)
    if not resuming and plan["mode"] in (SYNC_MODE_INITIAL, SYNC_MODE_DAILY):
        fill_achievement_dates(config, steam_games, games, saved_games)
    return state


def preflight(config, state):
    games = load_games(config)
    if state.latest_index:
        if not games:
            raise Conflict("Update log exists but no Steam game pages were found. Check the data sources.")
        if len(games) < state.game_count:
            def confirm_library():
                saved = load_games(config)
                return saved if len(saved) >= state.game_count else None
            games = reread("GAME_COUNT", confirm_library)
        return games
    # Explicitly check other tables only on a possible first installation.
    if games:
        raise Conflict("Steam games exist with an empty update log. Initialization refused.")
    for source in (config.notion_playtime_data_source_id, config.notion_period_data_source_id,
                   config.notion_summary_data_source_id):
        if source and query_all_notion_pages(config, source):
            raise Conflict("History exists without an update log. Initialization refused.")
    return games


def run_sync():
    global retry_budget
    retry_budget = RetryBudget()
    config = load_config()
    if not config:
        raise RuntimeError("Missing synchronization configuration.")
    sources = [config.notion_game_data_source_id, config.notion_playtime_data_source_id,
               config.notion_period_data_source_id, config.notion_summary_data_source_id,
               config.notion_sync_log_data_source_id]
    ids = [source.replace("-", "").lower() for source in sources if source]
    if len(set(ids)) != len(ids):
        raise Conflict("Each Notion table must use a distinct data source ID.")
    state = load_sync_log_state(config)
    previous = previous_repairs(config, state)
    if state.pending_page_id:
        try:
            plan, progress = read_pending_plan(config, state, resuming=True)
        except ScopeConflict:
            log_error("SCOPE_MISMATCH. Check Steam ID and data source IDs.")
            raise
        except ValueError:
            log_error(f"PLAN_VALIDATION plan={state.latest_index} action=manual_check")
            update_notion_page(config, state.pending_page_id, {SYNC_LOG_ERROR_NUM_PROPERTY_NAME: {"number": 1}},
                               "plan validation")
            raise
        log_info(f"Resuming {plan['mode']} plan {plan['index']}.")
        state = finish_plan(config, plan, state.pending_page_id, progress, None, previous, resuming=True)
        previous = previous_repairs(config, state)

    now = get_beijing_now()
    expected_date = os.environ.get("SYNC_EXPECTED_DATE", "")
    if expected_date and expected_date != get_beijing_date_text(now):
        raise Unconfirmed("Dispatch date differs from Beijing today. Skipping the new snapshot.")
    if state.last_update_datetime and state.last_update_datetime.date() > now.date():
        raise Conflict("The sync log contains a future date.")
    games = preflight(config, state)
    snapshot = fetch_steam_game_list(config, initial=not state.latest_index, games=games, previous_count=state.steam_count)
    if snapshot is None:
        raise Unconfirmed("Steam game list unavailable.")
    steam_games, recent_ok = snapshot
    if not steam_games:
        raise Unconfirmed("Empty Steam library.")
    if get_beijing_now().date() != now.date():
        raise Unconfirmed("Steam snapshot crossed midnight. Retry for the current day.")
    if not state.last_update_datetime or state.last_update_datetime.date() != now.date():
        update_game_achievement_info_list(config, steam_games)
    plan = make_plan(config, state, now, games, steam_games)
    if not recent_ok:
        plan["clear_recent"] = []
        plan["recent_unavailable"] = True
    if previous:
        plan["progress"] = 1
    log_info(f"Mode={plan['mode']} plan={plan['index']}")
    page_id, progress = None, None
    if plan["mode"] != SYNC_MODE_SAME_DAY_REPEAT or "progress" in plan:
        page_id, progress = save_plan(config, plan)
    finish_plan(config, plan, page_id, progress, games, previous, steam_games=steam_games)


if __name__ == "__main__":
    try:
        run_sync()
    except (Conflict, Unconfirmed, RateLimited, sync_plan.PlanCapacityError) as error:
        log_error(f"{type(error).__name__}: {error}")
        raise SystemExit(1) from None
    except Exception as error:
        # API bodies, URLs, and Python tracebacks may include private content.
        log_error(f"Sync stopped ({type(error).__name__}). Check the last stage and private Notion log.")
        raise SystemExit(1) from None
