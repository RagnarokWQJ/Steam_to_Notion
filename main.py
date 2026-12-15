"""Synchronize Steam owned game playtime data to Notion data sources."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
from dataclasses import asdict, dataclass
from datetime import date
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Any
from typing import Optional

import requests

import sync_plan
import notion_tools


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
    total_playtime_minutes: int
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


def send_http_request(
    method: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    json_body: Optional[dict[str, Any]] = None,
    query_param: Optional[dict[str, Any]] = None,
) -> RequestResult:
    """Send an HTTP request with small retry handling and no uncaught exception."""

    # A page creation may already be committed even if its response times out.
    creating = method == "POST" and url == "https://api.notion.com/v1/pages"
    for attempt_index in range(1, MAX_RETRY_COUNT + 1):
        try:
            response = requests.request(
                method=method,
                url=url,
                headers=headers,
                json=json_body,
                params=query_param,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        except requests.RequestException as error:
            if not creating and attempt_index < MAX_RETRY_COUNT:
                time.sleep(attempt_index)
                continue
            return RequestResult(False, {}, None, type(error).__name__)

        if creating and response.status_code == 503:
            try:
                saved_id = response.json().get("additional_data", {}).get("committed_resource_id")
            except (ValueError, AttributeError):
                saved_id = None
            if saved_id:
                return send_http_request("GET", f"{url}/{saved_id}", headers=headers)
        if (response.status_code in RETRY_STATUS_CODE_SET and attempt_index < MAX_RETRY_COUNT
                and (not creating or response.status_code == 429)):
            retry_after_text = response.headers.get("Retry-After")
            retry_after_seconds = parse_retry_after(retry_after_text, attempt_index)
            time.sleep(retry_after_seconds)
            continue

        if response.status_code < 200 or response.status_code >= 300:
            return RequestResult(False, {}, response.status_code, response.text)

        try:
            return RequestResult(True, response.json(), response.status_code, "")
        except ValueError as error:
            return RequestResult(False, {}, response.status_code, f"Invalid JSON response: {error}")

    return RequestResult(False, {}, None, "Request retry loop ended unexpectedly.")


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
            f"Invalid {ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME}={interval_text}. "
            f"Using default {DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS} seconds."
        )
        return DEFAULT_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS

    if interval_seconds < 0:
        log_warning(
            f"Invalid {ACHIEVEMENT_REQUEST_INTERVAL_ENV_NAME}={interval_text}. "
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
            f"Invalid {ACHIEVEMENT_MAX_WORKER_ENV_NAME}={worker_text}. "
            f"Using default {DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT}."
        )
        return DEFAULT_ACHIEVEMENT_MAX_WORKER_COUNT

    if worker_count <= 0:
        log_warning(
            f"Invalid {ACHIEVEMENT_MAX_WORKER_ENV_NAME}={worker_text}. "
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

    steam_game.header_image_url = fetch_header_image_url_from_steam_store(steam_game)


def fetch_header_image_url_from_steam_store(steam_game: SteamGame) -> Optional[str]:
    """Fetch the Steam store header image URL for one game."""

    url = "https://store.steampowered.com/api/appdetails"
    result = send_http_request("GET", url, query_param={"appids": steam_game.app_id, "cc": "us"})

    if not result.ok:
        log_warning(
            "Failed to fetch Steam store header image. "
            f"{build_game_context(steam_game)}, status={result.status_code}, reason={result.error_message}"
        )
        return fetch_fallback_header_image_url(steam_game)

    app_data = result.data.get(str(steam_game.app_id))
    if not isinstance(app_data, dict):
        log_warning(f"Steam store response has no app data. {build_game_context(steam_game)}")
        return fetch_fallback_header_image_url(steam_game)

    data = app_data.get("data")
    if not isinstance(data, dict):
        log_warning(f"Steam store response has no data object. {build_game_context(steam_game)}")
        return fetch_fallback_header_image_url(steam_game)

    header_image_url = data.get("header_image")
    if not header_image_url:
        log_warning(f"Steam store response has no header_image field. {build_game_context(steam_game)}")
        return fetch_fallback_header_image_url(steam_game)

    return str(header_image_url)


def fetch_fallback_header_image_url(steam_game: SteamGame) -> Optional[str]:
    """Return fallback header image URL only when it responds as an image."""

    fallback_url = build_fallback_header_image_url(steam_game.app_id)
    if is_image_url_available(fallback_url):
        return fallback_url

    log_warning(f"Fallback Steam header image URL is not available. {build_game_context(steam_game)}")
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


def fetch_steam_game_list(config: Config) -> Optional[list[SteamGame]]:
    """Fetch and merge owned games and recently played games."""

    owned_game_list = fetch_owned_steam_game_list(config)
    recent_game_list = fetch_recent_steam_game_list(config)

    if owned_game_list is None and recent_game_list is None:
        log_error(
            "Failed to fetch Steam games from both GetOwnedGames and GetRecentlyPlayedGames. "
            "Check STEAM_API_KEY, STEAM_ID64, network access, and Steam profile privacy."
        )
        return None

    if owned_game_list is None:
        log_warning("GetOwnedGames failed. Continuing with GetRecentlyPlayedGames result only.")
        owned_game_list = []

    if recent_game_list is None:
        log_warning("GetRecentlyPlayedGames failed. Continuing with GetOwnedGames result only.")
        recent_game_list = []

    merged_game_list, recent_added_count = merge_steam_game_list(owned_game_list, recent_game_list)
    log_info(
        "Fetched Steam games. "
        f"owned_count={len(owned_game_list)}, "
        f"recent_count={len(recent_game_list)}, "
        f"recent_added_count={recent_added_count}, "
        f"merged_count={len(merged_game_list)}"
    )
    return merged_game_list


def fetch_owned_steam_game_list(config: Config) -> Optional[list[SteamGame]]:
    """Fetch owned games for the configured Steam user."""

    url = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
    query_param = {
        "key": config.steam_api_key,
        "steamid": config.steam_id64,
        "include_appinfo": "true",
        "include_played_free_games": "true",
        "format": "json",
    }
    result = send_http_request("GET", url, query_param=query_param)

    if not result.ok:
        log_error(
            "Failed to fetch Steam owned games. "
            f"status={result.status_code}, reason={result.error_message}. "
            "Check STEAM_API_KEY, STEAM_ID64, network access, and Steam profile privacy."
        )
        return None

    raw_game_list = result.data.get("response", {}).get("games", [])
    return parse_steam_game_list(raw_game_list, "GetOwnedGames", 0)


def fetch_recent_steam_game_list(config: Config) -> Optional[list[SteamGame]]:
    """Fetch recently played games for the configured Steam user."""

    url = "https://api.steampowered.com/IPlayerService/GetRecentlyPlayedGames/v1/"
    query_param = {
        "key": config.steam_api_key,
        "steamid": config.steam_id64,
        "format": "json",
    }
    result = send_http_request("GET", url, query_param=query_param)

    if not result.ok:
        log_error(
            "Failed to fetch Steam recently played games. "
            f"status={result.status_code}, reason={result.error_message}. "
            "Check STEAM_API_KEY, STEAM_ID64, network access, and Steam profile privacy."
        )
        return None

    raw_game_list = result.data.get("response", {}).get("games", [])
    return parse_steam_game_list(raw_game_list, "GetRecentlyPlayedGames", 1)


def parse_steam_game_list(raw_game_list: Any, source_name: str, recent_played: int) -> list[SteamGame]:
    """Parse raw Steam game objects from one Steam API response."""

    steam_game_list: list[SteamGame] = []
    if not isinstance(raw_game_list, list):
        log_warning(f"{source_name} returned invalid games field. Treating it as empty.")
        return steam_game_list

    for raw_game in raw_game_list:
        if not isinstance(raw_game, dict):
            log_warning(f"Skipped malformed Steam game entry from {source_name}: {raw_game}")
            continue

        steam_game = parse_steam_game(raw_game, recent_played)
        if steam_game is None:
            log_warning(f"Skipped malformed Steam game entry from {source_name}: {raw_game}")
            continue
        steam_game_list.append(steam_game)

    return steam_game_list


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

    app_id = safe_int(raw_game.get("appid"))
    if app_id is None:
        return None

    total_playtime_minutes = safe_int(raw_game.get("playtime_forever")) or 0
    recent_played_time_minutes = safe_int(raw_game.get("playtime_2weeks")) if recent_played else None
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
            except Exception as error:
                log_warning(f"Unexpected achievement worker error. {build_game_context(steam_game)}, reason={error}")
                continue

            steam_game.achievement_info = achievement_info
            if steam_game.achievement_info is not None:
                log_info(
                    "Fetched achievement info. "
                    f"{build_game_context(steam_game)}, "
                    f"achieved={steam_game.achievement_info.achieved_achievement}, "
                    f"total={steam_game.achievement_info.total_achievement}, "
                    f"progress={completed_count}/{total_game_count}"
                )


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
            f"{build_game_context(steam_game)}, status={result.status_code}, reason={result.error_message}"
        )
        return None

    player_stats = result.data.get("playerstats")
    if not isinstance(player_stats, dict):
        log_warning(f"Steam achievement response has no playerstats object. {build_game_context(steam_game)}")
        return None

    if player_stats.get("success") is False:
        log_warning(
            "Steam achievement response reported success=false. "
            f"{build_game_context(steam_game)}, reason={player_stats.get('error')}"
        )
        return None

    achievement_list = player_stats.get("achievements")
    if achievement_list is None:
        return AchievementInfo(total_achievement=0, achieved_achievement=0)

    if not isinstance(achievement_list, list):
        log_warning(f"Steam achievement response has invalid achievements field. {build_game_context(steam_game)}")
        return None

    achieved_achievement = 0
    for achievement in achievement_list:
        if not isinstance(achievement, dict):
            continue
        achieved_value = achievement.get("achieved")
        if achieved_value is True or achieved_value == 1:
            achieved_achievement += 1

    return AchievementInfo(
        total_achievement=len(achievement_list),
        achieved_achievement=achieved_achievement,
    )


def safe_int(value: Any) -> Optional[int]:
    """Convert a value to int when possible."""

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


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
            raise RuntimeError(f"Notion query failed (HTTP {result.status_code}).")
        data = result.data
        rows = data.get("results")
        if (not isinstance(rows, list) or not isinstance(data.get("has_more"), bool)
                or (data.get("request_status") or {}).get("type") == "incomplete"):
            raise ValueError("Incomplete Notion query. No empty-table fallback.")
        pages.extend(rows)
        cursor = data.get("next_cursor")
        if not data["has_more"]:
            if cursor is not None:
                raise ValueError("Unexpected cursor on final Notion page.")
            return pages
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ValueError("Invalid Notion pagination cursor.")
        seen.add(cursor)


def query_all_notion_pages(config, data_source_id, filters=None):
    url = f"https://api.notion.com/v1/data_sources/{data_source_id}/query"
    return read_pages(config, url, {"filter": filters} if filters else {})


def query_summary_page_list(config, period_text, period_type):
    return query_all_notion_pages(config, config.notion_summary_data_source_id, {"and": [
        {"property": "Period", "title": {"equals": period_text}},
        {"property": "Type", "select": {"equals": period_type}},
    ]})


def load_sync_log_state(config):
    pages = query_all_notion_pages(config, config.notion_sync_log_data_source_id)
    state = SyncLogState()
    indexes = set()
    pending = []
    for page in pages:
        props = page["properties"]
        index = int(get_notion_title(props, SYNC_LOG_INDEX_PROPERTY_NAME) or "0")
        if index <= 0 or index in indexes:
            raise ValueError("Invalid or duplicate Index in the sync log. Check the table before retrying.")
        indexes.add(index)
        status = get_notion_select_name(props, SYNC_LOG_STATUS_PROPERTY_NAME)
        if status not in (SYNC_STATUS_RUNNING, SYNC_STATUS_SUCCESS, "CompletedWithErrors"):
            raise ValueError(f"Unknown sync status for Index {index}.")
        if status == SYNC_STATUS_RUNNING:
            pending.append(index)
        if index > state.latest_index:
            state = SyncLogState(
                index,
                get_notion_datetime(props, SYNC_LOG_DATETIME_PROPERTY_NAME),
                page["id"] if status == SYNC_STATUS_RUNNING else None,
                get_notion_select_name(props, SYNC_LOG_MODE_PROPERTY_NAME),
            )
    if pages and state.last_update_datetime is None:
        raise ValueError("Latest sync log has no valid DateTime.")
    if pending and pending != [state.latest_index]:
        raise ValueError("Multiple or out-of-order pending plans. Reconcile the log before continuing.")
    return state


def load_games(config):
    rows = query_all_notion_pages(config, config.notion_game_data_source_id)
    stats = SyncStats()
    games = build_notion_game_page_index(rows, stats)
    if stats.error_count or len(games) != len(rows):
        raise ValueError("Invalid or duplicate game page. Aborting before writing.")
    # Notion truncates inline relation lists. Never replace a long relation with its first page.
    for row in rows:
        props = row["properties"]
        for key, attr in ((MONTH_SUMMARY_RELATION_PROPERTY_NAME, "month_summary_page_id_list"),
                          (YEAR_SUMMARY_RELATION_PROPERTY_NAME, "year_summary_page_id_list")):
            prop = props.get(key, {})
            if prop.get("has_more"):
                url = f"https://api.notion.com/v1/pages/{row['id']}/properties/{prop['id']}"
                ids = [item["relation"]["id"] for item in read_pages(config, url)]
                setattr(games[int(get_notion_number(props, "AppID"))], attr, ids)
    return games


def build_notion_game_page_index(page_list: list[dict[str, Any]], stats: SyncStats) -> dict[int, NotionGamePage]:
    """Build an AppID keyed index from Notion game pages."""

    page_index: dict[int, NotionGamePage] = {}

    for page in page_list:
        notion_game_page = parse_notion_game_page(page)
        if notion_game_page is None:
            page_id = str(page.get("id", "unknown"))
            log_warning(f"Skipped Notion game page without valid AppID. page_id={page_id}")
            continue

        if notion_game_page.app_id in page_index:
            stats.error_count += 1
            log_error(
                "Duplicate AppID found in Notion game table. "
                f"app_id={notion_game_page.app_id}, "
                f"kept_page_id={page_index[notion_game_page.app_id].page_id}, "
                f"ignored_page_id={notion_game_page.page_id}. "
                "Please merge duplicate rows manually."
            )
            continue

        page_index[notion_game_page.app_id] = notion_game_page

    return page_index


def parse_notion_game_page(page: dict[str, Any]) -> Optional[NotionGamePage]:
    """Parse one Notion game page."""

    property_map = page.get("properties", {})
    app_id = get_notion_number(property_map, "AppID")
    if app_id is None:
        return None

    return NotionGamePage(
        page_id=str(page.get("id", "")),
        app_id=int(app_id),
        name=get_notion_title(property_map, "Name") or f"Unknown Game {int(app_id)}",
        total_playtime_minutes=int(get_notion_number(property_map, "TotalPlaytimeMinutes") or 0),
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
        month_summary_page_id_list=get_notion_relation_id_list(property_map, MONTH_SUMMARY_RELATION_PROPERTY_NAME),
        year_summary_page_id_list=get_notion_relation_id_list(property_map, YEAR_SUMMARY_RELATION_PROPERTY_NAME),
        played_year_name_list=get_notion_multi_select_name_list(property_map, PLAYED_YEAR_PROPERTY_NAME),
        played_month_name_list=get_notion_multi_select_name_list(property_map, PLAYED_MONTH_PROPERTY_NAME),
        buy_year=get_notion_formula_year_text(property_map, BUY_YEAR_PROPERTY_NAME),
        buy_month=get_notion_formula_month_text(property_map, BUY_MONTH_PROPERTY_NAME),
        complete_year=get_notion_formula_year_text(property_map, COMPLETE_YEAR_PROPERTY_NAME),
        complete_month=get_notion_formula_month_text(property_map, COMPLETE_MONTH_PROPERTY_NAME),
        full_achievement_year=get_notion_formula_year_text(property_map, FULL_ACHIEVEMENT_YEAR_PROPERTY_NAME),
        full_achievement_month=get_notion_formula_month_text(property_map, FULL_ACHIEVEMENT_MONTH_PROPERTY_NAME),
    )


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

    formula_value = property_map.get(property_name, {}).get("formula")
    if not isinstance(formula_value, dict):
        return None

    formula_type = formula_value.get("type")
    if formula_type == "number":
        number_value = formula_value.get("number")
        if isinstance(number_value, (int, float)):
            if float(number_value).is_integer():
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
        f"property_name={property_name}, formula_type={formula_type}"
    )
    return None


def normalize_formula_year_text(value_text: str, property_name: str) -> Optional[str]:
    """Normalize formula year value to YYYY."""

    value_text = value_text.strip()
    if is_valid_year_text(value_text):
        return value_text

    log_warning(
        "Skipped invalid formula year value. "
        f"property_name={property_name}, value={value_text}. Expected YYYY."
    )
    return None


def normalize_formula_month_text(value_text: str, property_name: str) -> Optional[str]:
    """Normalize formula month value to YYYY-MM."""

    value_text = value_text.strip()
    if is_valid_month_text(value_text):
        return value_text

    if len(value_text) == 6 and value_text.isdigit():
        normalized_text = f"{value_text[:4]}-{value_text[4:]}"
        if is_valid_month_text(normalized_text):
            return normalized_text

    log_warning(
        "Skipped invalid formula month value. "
        f"property_name={property_name}, value={value_text}. Expected YYYY-MM or YYYYMM."
    )
    return None


def get_notion_number(property_map: dict[str, Any], property_name: str) -> Optional[float]:
    """Read a Notion number property."""

    number_value = property_map.get(property_name, {}).get("number")
    if isinstance(number_value, (int, float)):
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


def get_notion_relation_id_list(property_map: dict[str, Any], property_name: str) -> list[str]:
    """Read Notion relation page ids."""

    relation_list = property_map.get(property_name, {}).get("relation", [])
    if not isinstance(relation_list, list):
        return []

    page_id_list: list[str] = []
    for relation_item in relation_list:
        if not isinstance(relation_item, dict):
            continue
        page_id = relation_item.get("id")
        if isinstance(page_id, str) and page_id:
            page_id_list.append(page_id)

    return page_id_list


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
        log_warning(f"Skipped period statistic page without valid properties. page_id={page_id}")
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
                f"status={last_result.status_code}, reason={last_result.error_message}"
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
        f"status={last_result.status_code}, reason={last_result.error_message}"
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

    if result.ok:
        return True

    log_error(
        f"Failed to update Notion page. context={context}, page_id={page_id}, "
        f"status={result.status_code}, reason={result.error_message}"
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


def get_new_game_unrecord_playtime_minutes(
    steam_game: SteamGame,
    include_playtime: bool,
    create_playtime_records: bool,
    is_initial_sync: bool,
) -> Optional[int]:
    """Return UnrecordPlaytimeMinutes for a newly created game row."""

    if is_initial_sync:
        return steam_game.total_playtime_minutes

    if not include_playtime:
        return None

    if not create_playtime_records:
        return steam_game.total_playtime_minutes

    if steam_game.total_playtime_minutes > NEW_GAME_UNRECORDED_PLAYTIME_THRESHOLD_MINUTES:
        return steam_game.total_playtime_minutes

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


def ensure_summary_page(config: Config, period_payload: PeriodPayload) -> Optional[str]:
    """Find or create a summary page for one period."""

    if not config.notion_summary_data_source_id:
        log_error(
            "Missing NOTION_SUMMARY_DATA_SOURCE_ID. "
            f"Summary sync is skipped for period={period_payload.period_text}, type={period_payload.period_type}."
        )
        return None

    page_list = query_summary_page_list(config, period_payload.period_text, period_payload.period_type)
    if page_list is None:
        return None

    if len(page_list) > 1:
        log_error(
            "Duplicate summary period found in summary data source. "
            f"period={period_payload.period_text}, type={period_payload.period_type}. "
            "Please merge duplicate rows manually."
        )
        return None

    if len(page_list) == 1:
        page_id = page_list[0].get("id")
        if isinstance(page_id, str) and page_id:
            return page_id
        log_warning(
            "Skipped summary page without page id. "
            f"period={period_payload.period_text}, type={period_payload.period_type}"
        )
        return None

    return create_summary_page(config, period_payload)


def create_summary_page(config: Config, period_payload: PeriodPayload) -> Optional[str]:
    """Create one monthly or yearly summary page."""

    context = f"summary_period={period_payload.period_text}, type={period_payload.period_type}"
    return create_notion_page(
        config,
        config.notion_summary_data_source_id,
        build_summary_properties(period_payload),
        context,
    )


def build_summary_properties(period_payload: PeriodPayload) -> dict[str, Any]:
    """Build Notion properties for one summary row."""

    return {
        "Period": build_title_property(period_payload.period_text),
        "Type": build_select_property(period_payload.period_type),
    }


def sync_summary_count_fields(config, games, expected_periods):
    """Only overwrite summary counts after reading all configured sources."""
    if not config.notion_summary_data_source_id and not expected_periods:
        return
    period_page_list = []
    if config.notion_period_data_source_id:
        period_page_list = query_all_notion_pages(config, config.notion_period_data_source_id)
    periods = {}
    for row in period_page_list:
        props = row["properties"]
        key = get_notion_rich_text(props, "PeriodID")
        period = parse_period_stat_page(row)
        if (not key or key in periods or not period or not period.period_type or not period.period_text
                or get_notion_number(props, "PlayTimeMinutes") is None
                or not normalize_summary_key(period.period_type, period.period_text, period.page_id)):
            raise ValueError("Invalid or duplicate period. Summary counts not changed.")
        if key in expected_periods:
            page_id, minutes, game_id, summary_id, payload = expected_periods[key]
            if (period.page_id != page_id or period.playtime_minutes != minutes
                    or period.period_text != payload.period_text or period.period_type != payload.period_type
                    or get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME) != [game_id]
                    or (summary_id and get_notion_relation_id_list(props, SUMMARY_RELATION_PROPERTY_NAME) != [summary_id])):
                raise RuntimeError(f"Period or links not confirmed for {key}.")
        periods[key] = period
    if expected_periods.keys() - periods.keys():
        raise RuntimeError("Missing period after write.")
    if not config.notion_summary_data_source_id:
        return
    summary_page_list = query_all_notion_pages(config, config.notion_summary_data_source_id)
    summary_page_info_index, duplicates = build_summary_page_info_index(summary_page_list)
    if duplicates or len(summary_page_info_index) != len(summary_page_list):
        raise ValueError("Invalid or duplicate summary page.")
    counts = build_summary_count_map(list(games.values()), list(periods.values()))
    changed = {}
    for key in sorted(set(counts) | set(summary_page_info_index), key=sort_summary_key):
        info = summary_page_info_index.get(key)
        target = counts.get(key, SummaryCount())
        if info and not config.notion_period_data_source_id:
            target.played_game_count = info.summary_count.played_game_count
            target.total_playtime_minutes = info.summary_count.total_playtime_minutes
        if info and target == info.summary_count:
            continue
        page_id = info.page_id if info else ensure_summary_page(config, build_summary_period_payload(*key))
        if not page_id or not update_summary_count_page(config, page_id, key[1], key[0], target):
            raise RuntimeError(f"Failed to update summary {key}.")
        changed[key] = target
    if changed:
        rows = query_all_notion_pages(config, config.notion_summary_data_source_id)
        actual, duplicates = build_summary_page_info_index(rows)
        if duplicates or any(k not in actual or actual[k].summary_count != v for k, v in changed.items()):
            raise RuntimeError("Summary write not confirmed.")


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

    page_id = str(page.get("id", "unknown"))
    property_map = page.get("properties", {})
    if not isinstance(property_map, dict):
        log_warning(f"Skipped summary page without valid properties. page_id={page_id}")
        return None

    period_text = get_notion_title(property_map, "Period")
    period_type = get_notion_select_name(property_map, "Type")
    if not period_text or not period_type:
        log_warning(f"Skipped summary page without Period or Type. page_id={page_id}")
        return None

    return normalize_summary_key(period_type, period_text, f"summary_page_id={page_id}")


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
                "Skipped PlayedGameNum count for period statistic without Period or Type. "
                f"page_id={period_stat.page_id}"
            )
            continue

        summary_key = normalize_summary_key(
            period_stat.period_type,
            period_stat.period_text,
            f"period_stat_page_id={period_stat.page_id}",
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
            f"app_id={notion_game_page.app_id}, field={field_group_name}_year",
        )
        if summary_key is not None:
            increment_summary_count(summary_count_map, summary_key, count_property_name)

    if month_text:
        summary_key = normalize_summary_key(
            PERIOD_TYPE_MONTH,
            month_text,
            f"app_id={notion_game_page.app_id}, field={field_group_name}_month",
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
            f"app_id={notion_game_page.app_id}, name={notion_game_page.name}, "
            f"field_group={field_group_name}, year={year_text}, month={month_text}. "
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


def normalize_summary_key(period_type: str, period_text: str, context: str) -> Optional[tuple[str, str]]:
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
        log_warning(f"Skipped summary period with unsupported Type. context={context}, type={period_type}")
        return None

    log_warning(
        "Skipped summary period with invalid Period format. "
        f"context={context}, period={period_text}, type={period_type}."
    )
    return None


def is_valid_year_text(text: str) -> bool:
    """Return true when text is a YYYY year value."""

    return len(text) == 4 and text.isdigit()


def is_valid_month_text(text: str) -> bool:
    """Return true when text is a YYYY-MM month value."""

    if len(text) != 7 or text[4] != "-":
        return False

    year_text = text[:4]
    month_text = text[5:]
    if not year_text.isdigit() or not month_text.isdigit():
        return False

    month = int(month_text)
    return 1 <= month <= 12


def build_summary_period_payload(period_type: str, period_text: str) -> Optional[PeriodPayload]:
    """Build a PeriodPayload used to create a missing summary row."""

    summary_key = normalize_summary_key(period_type, period_text, "build_summary_period_payload")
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


def update_summary_count_page(
    config: Config,
    page_id: str,
    period_text: str,
    period_type: str,
    summary_count: SummaryCount,
) -> bool:
    """Overwrite the four numeric count fields on one summary page."""

    return update_notion_page(
        config,
        page_id,
        build_summary_count_properties(summary_count),
        f"summary_count, period={period_text}, type={period_type}",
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


def build_game_context(steam_game: SteamGame) -> str:
    """Build a stable short context string for logs."""

    return f"app_id={steam_game.app_id}, name={steam_game.name}"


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


def make_plan(config, state, now, games, steam_games):
    initial = state.latest_index == 0
    repeat = state.last_update_datetime is not None and state.last_update_datetime.date() == now.date()
    mode = build_sync_mode(initial, repeat)
    changes = []
    stats = SyncStats()
    for game in steam_games:
        old = games.get(game.app_id)
        before = old.total_playtime_minutes if old else 0
        if not repeat and game.total_playtime_minutes < before:
            raise ValueError(f"Steam total decreased for AppID {game.app_id}. Check before retrying.")
        unrecord = game.total_playtime_minutes if initial else None
        if not old:
            unrecord = get_new_game_unrecord_playtime_minutes(game, not repeat, mode == SYNC_MODE_DAILY, initial)
        ensure_header_image_url(game, old.header_image_url if old else None)
        if old and not game_page_needs_update(game, old, not repeat, unrecord):
            stats.unchanged_game_count += 1
            continue
        if old:
            stats.updated_game_count += 1
        else:
            stats.created_game_count += 1
        delta = 0
        if mode == SYNC_MODE_DAILY and (old is not None or unrecord == 0):
            delta = game.total_playtime_minutes - before
        if delta:
            stats.created_playtime_record_count += 1
        changes.append({
            "game": asdict(game), "id": old.page_id if old else None, "before": before,
            "unrecord_before": old.unrecord_playtime_minutes if old else None,
            "unrecord": unrecord, "delta": delta,
        })

    extra = sorted(set(games) - {game.app_id for game in steam_games})
    stats.skipped_extra_notion_game_count = len(extra)
    clear_recent = [app_id for app_id in extra
                    if games[app_id].recent_played or games[app_id].recent_played_time_minutes is not None]
    return {
        "version": sync_plan.VERSION, "scope": plan_scope(config),
        "index": state.latest_index + 1, "mode": mode, "created": format_beijing_datetime_for_notion(now),
        "sync_date": get_beijing_date_text(now), "record_date": get_beijing_record_date_text(now),
        "changes": changes, "clear_recent": clear_recent,
        "stats": asdict(stats), "steam_count": len(steam_games), "notion_count": len(games),
    }


def log_properties(plan, status):
    return build_sync_log_properties(
        str(plan["index"]), datetime.fromisoformat(plan["created"]), plan["mode"], status,
        SyncStats(**plan["stats"]), plan["steam_count"], plan["notion_count"],
    )


def read_pending_plan(config, state):
    url = f"https://api.notion.com/v1/blocks/{state.pending_page_id}/children"
    plan = sync_plan.decode_plan(read_pages(config, url))
    if (plan["scope"] != plan_scope(config) or plan["index"] != state.latest_index
            or plan["mode"] != state.mode or plan["mode"] not in (SYNC_MODE_INITIAL, SYNC_MODE_DAILY)
            or plan["sync_date"] != get_beijing_date_text(state.last_update_datetime)
            or plan["record_date"] != get_beijing_record_date_text(state.last_update_datetime)):
        raise ValueError("Pending plan does not match the account, data sources or sync log.")
    return plan


def save_plan(config, plan):
    body, info = sync_plan.prepare_request(
        plan, config.notion_sync_log_data_source_id, log_properties(plan, SYNC_STATUS_RUNNING)
    )
    log_info(f"Sync plan {info}")
    result = notion_request(config, "POST", "https://api.notion.com/v1/pages", json_body=body)
    if not result.ok:
        raise RuntimeError(f"Plan creation not confirmed (HTTP {result.status_code}). Check log before retrying.")
    saved = load_sync_log_state(config)
    if (not saved.pending_page_id or saved.pending_page_id != result.data.get("id")
            or read_pending_plan(config, saved) != plan):
        raise RuntimeError("Plan read-back failed. No business data written.")
    return saved.pending_page_id


def day_records(config, record_date):
    rows = query_all_notion_pages(config, config.notion_playtime_data_source_id,
                                  {"property": "Date", "date": {"equals": record_date}})
    records = {}
    for row in rows:
        app_id = int(row["properties"]["AppID"]["number"])
        records.setdefault(app_id, []).append(row)
    return records


def validate_daily(rows, change, record_date, game_id):
    if not rows:
        return
    props = rows[0]["properties"]
    game = change["game"]
    if (len(rows) != 1 or not game_id
            or props["Date"]["date"]["start"] != record_date
            or get_notion_number(props, "TotalPlaytimeMinutes") != game["total_playtime_minutes"]
            or get_notion_number(props, "DeltaMinutes") != change["delta"]
            or get_notion_relation_id_list(props, GAME_LOG_RELATION_PROPERTY_NAME) != [game_id]):
        raise ValueError(f"Conflicting or duplicate daily record for {record_date}, AppID={game['app_id']}.")


def restore_game(config, game, old, change, repeat):
    if change["id"] and (not old or old.page_id != change["id"]):
        raise ValueError(f"Original game page missing or replaced for AppID={game.app_id}.")
    if old and not repeat:
        baseline = (change["before"], change["unrecord_before"])
        target = (game.total_playtime_minutes, change["unrecord"] if change["unrecord"] is not None
                  else change["unrecord_before"])
        if (old.total_playtime_minutes, old.unrecord_playtime_minutes) not in (baseline, target):
            raise ValueError(f"Playtime changed outside pending plan for AppID={game.app_id}.")
    if old and not game_page_needs_update(game, old, not repeat, change["unrecord"]):
        return old.page_id
    props = build_game_properties(game, not repeat, change["unrecord"])
    context = build_game_context(game)
    if old:
        if update_notion_page(config, old.page_id, props, context, game.header_image_url, game.icon_image_url):
            return old.page_id
    else:
        page_id = create_notion_page(config, config.notion_game_data_source_id, props, context,
                                     game.header_image_url, game.icon_image_url)
        if page_id:
            return page_id
    raise RuntimeError(f"Failed to save game. {context}")


def planned_game(change):
    data = dict(change["game"])
    if data["achievement_info"] is not None:
        data["achievement_info"] = AchievementInfo(**data["achievement_info"])
    return SteamGame(**data)


def rebuild_game_periods(config, game, game_id, old, day, daily_id, expected_periods):
    """Recompute only this AppID's affected month and year, including manual history."""
    if not config.notion_period_data_source_id:
        return
    rows = query_all_notion_pages(config, config.notion_playtime_data_source_id, {"and": [
        {"property": "AppID", "number": {"equals": game.app_id}},
        {"property": "Date", "date": {"on_or_after": f"{day.year}-01-01"}},
        {"property": "Date", "date": {"before": f"{day.year + 1}-01-01"}},
    ]})
    if [row["id"] for row in rows if row["properties"]["Date"]["date"]["start"] == day.isoformat()] != [daily_id]:
        raise RuntimeError("Today's daily record is not uniquely visible yet.")
    game_page = notion_tools.RebuildGamePage(game_id, game.app_id, game.name, None, None, None, None, None, None)
    game_index = notion_tools.RebuildGameIndex({game.app_id: game_page}, set())
    parsed = notion_tools.parse_playtime_record_list(rows, game_index)
    if len(parsed) != len(rows) or any(r.delta_minutes is None or not r.record_date for r in parsed):
        raise ValueError(f"Invalid playtime history for AppID={game.app_id}.")
    aggregates = notion_tools.build_period_aggregate_map(parsed)
    payloads = build_period_payload_list(game, day)
    period_ids = []
    summary_ids = []
    for payload in payloads:
        key = payload.period_id
        matches = query_all_notion_pages(config, config.notion_period_data_source_id,
                                         {"property": "PeriodID", "rich_text": {"equals": key}})
        if len(matches) > 1 or key not in aggregates:
            raise ValueError(f"Duplicate period or missing daily records for {key}.")
        summary_id = None
        if config.notion_summary_data_source_id:
            summary_id = ensure_summary_page(config, payload)
            if not summary_id:
                raise RuntimeError(f"Failed to ensure summary for {key}.")
        summary_ids.append(summary_id)
        minutes = aggregates[key].playtime_minutes
        props = build_period_stat_properties(game, payload, game_id, summary_id, minutes)
        if matches:
            page_id = matches[0]["id"]
            if get_notion_number(matches[0]["properties"], "AppID") != game.app_id:
                raise ValueError(f"Period {key} has a conflicting AppID.")
            if not update_notion_page(config, page_id, props, key):
                raise RuntimeError(f"Failed to update period {key}.")
        else:
            page_id = create_notion_page(config, config.notion_period_data_source_id, props, key)
            if not page_id:
                raise RuntimeError(f"Failed to create period {key}.")
        period_ids.append(page_id)
        expected_periods[key] = (page_id, minutes, game_id, summary_id, payload)

    relations = {PERIOD_RELATION_PROPERTY_NAME: build_relation_list_property(period_ids)}
    if not update_notion_page(config, daily_id, relations, "daily period links"):
        raise RuntimeError("Failed to link daily record to periods.")
    result = PeriodSyncResult(period_ids, *summary_ids, payloads[0].period_text, payloads[1].period_text)
    props = build_game_summary_properties(old, result)
    if props and not update_notion_page(config, game_id, props, "game summary links"):
        raise RuntimeError("Failed to update game summary links.")
    return result


def apply_plan(config, plan, games):
    repeat = plan["mode"] == SYNC_MODE_SAME_DAY_REPEAT
    day = plan["record_date"]
    has_records = any(c["delta"] for c in plan["changes"])
    records = day_records(config, day) if has_records else {}
    expected_periods = {}
    expected_links = {}
    for change in plan["changes"]:
        game = planned_game(change)
        old = games.get(game.app_id)
        rows = records.get(game.app_id, [])
        if change["delta"]:
            validate_daily(rows, change, day, old.page_id if old else None)
        game_id = restore_game(config, game, old, change, repeat)
        if not change["delta"]:
            continue
        if rows:
            daily_id = rows[0]["id"]
        else:
            props = build_playtime_properties(game, change["delta"], day, game_id)
            daily_id = create_notion_page(config, config.notion_playtime_data_source_id, props, build_game_context(game))
            if not daily_id:
                raise RuntimeError(f"Failed to create playtime record for AppID={game.app_id}.")
        expected_links[game.app_id] = rebuild_game_periods(
            config, game, game_id, old, date.fromisoformat(day), daily_id, expected_periods
        )

    for app_id in plan["clear_recent"]:
        old = games[app_id]
        props = {RECENT_PLAYED_PROPERTY_NAME: {"number": 0}, RECENT_PLAYED_TIME_MINUTES_PROPERTY_NAME: {"number": None}}
        if not update_notion_page(config, old.page_id, props, f"clear recent AppID={app_id}"):
            raise RuntimeError("Failed to clear recent game fields.")

    saved_games = load_games(config)
    if not repeat:
        saved_records = day_records(config, day) if has_records else {}
        for change in plan["changes"]:
            game = planned_game(change)
            saved = saved_games[game.app_id]
            if (saved.total_playtime_minutes != game.total_playtime_minutes
                    or (change["unrecord"] is not None and saved.unrecord_playtime_minutes != change["unrecord"])):
                raise RuntimeError(f"Game totals not confirmed for AppID={game.app_id}.")
            if change["delta"]:
                rows = saved_records.get(game.app_id)
                if not rows:
                    raise RuntimeError(f"Missing daily record for AppID={game.app_id}.")
                validate_daily(rows, change, day, saved.page_id)
                links = expected_links[game.app_id]
                if links:
                    ids = get_notion_relation_id_list(rows[0]["properties"], PERIOD_RELATION_PROPERTY_NAME)
                    if set(ids) != set(links.period_page_id_list):
                        raise RuntimeError(f"Daily period links not confirmed for AppID={game.app_id}.")
                    if links.year_summary_page_id and (
                        links.year_summary_page_id not in saved.year_summary_page_id_list
                        or links.month_summary_page_id not in saved.month_summary_page_id_list
                        or links.year_text not in saved.played_year_name_list
                        or links.month_text not in saved.played_month_name_list
                    ):
                        raise RuntimeError(f"Summary links not confirmed for AppID={game.app_id}.")
    sync_summary_count_fields(config, saved_games, expected_periods)


def finish_plan(config, plan, page_id, games):
    apply_plan(config, plan, games)
    props = log_properties(plan, SYNC_STATUS_SUCCESS)
    if page_id:
        if not update_notion_page(config, page_id, props, "complete sync plan"):
            raise RuntimeError("Could not confirm completion of the sync plan.")
    elif not create_notion_page(config, config.notion_sync_log_data_source_id, props, "same day repeat"):
        raise RuntimeError("Could not create same-day sync log.")
    print_summary(SyncStats(**plan["stats"]))


def run_sync():
    config = load_config()
    if not config:
        raise RuntimeError("Missing synchronization configuration.")
    state = load_sync_log_state(config)
    if state.pending_page_id:
        plan = read_pending_plan(config, state)
        log_info(f"Resuming {plan['mode']} plan {plan['index']} for {plan['sync_date']}.")
        finish_plan(config, plan, state.pending_page_id, load_games(config))
        state = load_sync_log_state(config)
        if state.pending_page_id or state.latest_index != plan["index"]:
            raise RuntimeError("Recovered log not yet confirmed. Stopping before the next snapshot.")

    now = get_beijing_now()
    expected_date = os.environ.get("SYNC_EXPECTED_DATE", "")
    if expected_date and expected_date != get_beijing_date_text(now):
        raise RuntimeError("Dispatch date differs from Beijing today. Skipping the new snapshot.")
    if state.last_update_datetime and state.last_update_datetime.date() > now.date():
        raise ValueError("The sync log contains a future date.")
    games = load_games(config)
    steam_games = fetch_steam_game_list(config)
    if steam_games is None:
        raise RuntimeError("Steam game list unavailable.")
    if get_beijing_now().date() != now.date():
        raise RuntimeError("Steam snapshot crossed midnight. Retry for the current day.")
    if not state.last_update_datetime or state.last_update_datetime.date() != now.date():
        update_game_achievement_info_list(config, steam_games)
    plan = make_plan(config, state, now, games, steam_games)
    log_info(f"Mode={plan['mode']}, sync_date={plan['sync_date']}, record_date={plan['record_date']}")
    page_id = None
    if plan["mode"] != SYNC_MODE_SAME_DAY_REPEAT:
        page_id = save_plan(config, plan)
    finish_plan(config, plan, page_id, games)


if __name__ == "__main__":
    run_sync()
