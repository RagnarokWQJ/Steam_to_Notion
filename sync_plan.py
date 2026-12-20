"""Store a frozen Steam sync plan in the code blocks of a single Notion log page."""

import base64
import csv
import hashlib
import io
import json
import re
import zlib

import requests


VERSION = 2
MAX_BYTES = 500_000
TEXT_UNITS = 1900
PARTS_PER_BLOCK = 80
MAX_BLOCKS = 100

HEADER = f"STEAM SYNC PLAN {VERSION} "
TIMES = "AppID,游戏名称,原累计,新增,目标累计,原未记录,写入未记录,已达成,总成就"
DETAILS = "AppID,原页面ID,近期游玩,近期分钟,商店,封面,图标"
STORE = "https://store.steampowered.com/app/{}/"
COVER = "https://cdn.cloudflare.steamstatic.com/steam/apps/{}/header.jpg"
ICON = "http://media.steampowered.com/steamcommunity/public/images/apps/{}/{}.jpg"


def _text(value):
    # Blank means None. Quote rare ambiguous strings and keep each CSV record on one line.
    if value is None:
        return ""
    if not value or value.startswith(('"', '@')) or "\n" in value or "\r" in value:
        return json.dumps(value, ensure_ascii=False)
    return value


def _read_text(cell):
    if not cell:
        return None
    return json.loads(cell) if cell.startswith('"') else cell


def _number(cell):
    return int(cell) if cell else None


def _icon_cell(app_id, url):
    if url:
        digest = url.rsplit("/", 1)[-1].removesuffix(".jpg")
        if re.fullmatch("[0-9a-fA-F]{40}", digest) and url == ICON.format(app_id, digest):
            return "@" + digest
    return _text(url)


def serialize(plan):
    """Write one game per row in both tables, keeping supporting data below the playtime."""
    if plan["version"] != VERSION:
        raise ValueError("Unsupported sync plan version.")
    times = io.StringIO()
    details = io.StringIO()
    time_rows = csv.writer(times, lineterminator="\n")
    detail_rows = csv.writer(details, lineterminator="\n")
    for change in plan["changes"]:
        game = change["game"]
        app_id = game["app_id"]
        achievements = game["achievement_info"] or {}
        time_rows.writerow([
            app_id, _text(game["name"]), change["before"], change["delta"], game["total_playtime_minutes"],
            change["unrecord_before"], change["unrecord"], achievements.get("achieved_achievement"),
            achievements.get("total_achievement"),
        ])
        detail_rows.writerow([
            app_id, _text(change["id"]), game["recent_played"], game["recent_played_time_minutes"],
            "@" if game["store_url"] == STORE.format(app_id) else _text(game["store_url"]),
            "@" if game["header_image_url"] == COVER.format(app_id) else _text(game["header_image_url"]),
            _icon_cell(app_id, game["icon_image_url"]),
        ])

    meta = {key: plan[key] for key in ("created", "scope", "steam_count", "notion_count", "stats", "clear_recent")}
    for key in ("progress", "recent_unavailable"):
        if key in plan:
            meta[key] = plan[key]
    return (
        f"同步日期  {plan['sync_date']}\n归属日期  {plan['record_date']}\n"
        f"同步模式  {plan['mode']}\n计划编号  {plan['index']}\n时间单位  分钟\n\n"
        f"[游戏时长与成就]\n{TIMES}\n{times.getvalue()}\n"
        f"[恢复数据]\n{DETAILS}\n{details.getvalue()}\n"
        "[计划参数]\n" + json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
    )


def _deserialize(text):
    header, times, details, metadata = text.split("\n\n")
    fields = dict(line.split("  ", 1) for line in header.split("\n"))
    if fields.get("时间单位") != "分钟" or not metadata.startswith("[计划参数]\n"):
        raise ValueError("Invalid sync plan header.")

    def rows(section, title, fields):
        label, columns, *lines = section.split("\n")
        if label != title or columns != fields:
            raise ValueError("Invalid sync plan table.")
        return csv.reader(lines, strict=True)

    changes = []
    for time_row, detail_row in zip(rows(times, "[游戏时长与成就]", TIMES),
                                    rows(details, "[恢复数据]", DETAILS), strict=True):
        app_id, name, before, delta, total, previous, unrecord, achieved, count = time_row
        other_id, page_id, recent, minutes, store, cover, icon = detail_row
        if other_id != app_id:
            raise ValueError("Mismatched AppID in sync plan.")
        achievements = None
        if count or achieved:
            achievements = {"total_achievement": int(count), "achieved_achievement": int(achieved)}
        game = {
            "app_id": int(app_id), "name": _read_text(name), "total_playtime_minutes": int(total),
            "recent_played": int(recent), "recent_played_time_minutes": _number(minutes),
            "store_url": STORE.format(app_id) if store == "@" else _read_text(store),
            "header_image_url": COVER.format(app_id) if cover == "@" else _read_text(cover),
            "icon_image_url": ICON.format(app_id, icon[1:]) if icon.startswith("@") else _read_text(icon),
            "achievement_info": achievements,
        }
        changes.append({
            "game": game, "id": _read_text(page_id), "before": _number(before), "delta": int(delta),
            "unrecord_before": _number(previous), "unrecord": _number(unrecord),
        })
    return {
        **json.loads(metadata.split("\n", 1)[1]), "version": VERSION, "changes": changes,
        "sync_date": fields["同步日期"], "record_date": fields["归属日期"],
        "mode": fields["同步模式"], "index": int(fields["计划编号"]),
    }


def _blocks(text):
    parts = []
    start = 0
    while start < len(text):
        part = text[start:start + TEXT_UNITS]
        # Emoji may occupy two UTF-16 units. Move a split pair to the next slice.
        if not part.isascii():
            units = part.encode("utf-16-le")[:2 * TEXT_UNITS]
            if 0xD8 <= units[-1] <= 0xDB:
                units = units[:-2]
            part = units.decode("utf-16-le")
        if start + len(part) < len(text):
            end = part.rfind("\n") + 1
            if end > len(part) // 2:
                part = part[:end]
        parts.append({"type": "text", "text": {"content": part}})
        start += len(part)
    return [
        {"object": "block", "type": "code",
         "code": {"language": "plain text", "rich_text": parts[i:i + PARTS_PER_BLOCK]}}
        for i in range(0, len(parts), PARTS_PER_BLOCK)
    ]


def encode_plan(text, encoding):
    raw = text.encode("utf-8")
    if encoding == "zlib+base64":
        text = base64.b64encode(zlib.compress(raw)).decode("ascii")
    elif encoding != "plain":
        raise ValueError("Unsupported sync plan encoding.")
    return _blocks(f"{HEADER}{encoding}\n{text}\n[SHA256]\n{hashlib.sha256(raw).hexdigest()}")


def request_size(body):
    # Prepare locally using the same json= path as the actual Notion POST.
    return len(requests.Request("POST", "https://api.notion.com/v1/pages", json=body).prepare().body)


PROGRESS_HEADER = "STEAM SYNC PROGRESS 1\n"


def create_count(plan):
    return sum(int(c["id"] is None) + int(c["delta"] > 0) for c in plan["changes"])


def progress_block(digest, started, repairs):
    # Only this block changes. Its checksum binds the cursor to the exact frozen bytes.
    data = json.dumps({"started": started, "repairs": repairs}, separators=(",", ":"))
    check = hashlib.sha256(f"{digest}\n{data}".encode()).hexdigest()
    blocks = _blocks(f"{PROGRESS_HEADER}{data}\n{check}")
    if len(blocks) != 1 or request_size({"code": {"rich_text": blocks[0]["code"]["rich_text"]}}) > MAX_BYTES:
        raise ValueError("Progress exceeds the single block limit.")
    return blocks[0]


def block_text(block):
    if block.get("type") != "code":
        raise ValueError("Unexpected content in the pending sync plan.")
    return "".join(item["text"]["content"] for item in block["code"]["rich_text"])


def plan_blocks(plan, text, encoding):
    blocks = encode_plan(text, encoding)
    if "progress" in plan:
        blocks.append(progress_block(hashlib.sha256(text.encode()).hexdigest(), 0, []))
    return blocks


class PlanCapacityError(ValueError):
    """Contains only non-sensitive request sizes and counts."""


def prepare_request(plan, data_source_id, properties):
    text = serialize(plan)
    body = {
        "parent": {"type": "data_source_id", "data_source_id": data_source_id},
        "properties": properties,
    }
    for encoding in ("plain", "zlib+base64"):
        body["children"] = plan_blocks(plan, text, encoding)
        size = request_size(body)
        if encoding == "plain":
            plain_size = size
        if size <= MAX_BYTES and len(body["children"]) <= MAX_BLOCKS:
            break
    info = (f"index={plan['index']} mode={plan['mode']} steam_games={plan['steam_count']} "
            f"changed_games={len(plan['changes'])} encoding={encoding} plain_request_bytes={plain_size} "
            f"final_request_bytes={size} max_request_bytes={MAX_BYTES}")
    if size > MAX_BYTES or len(body["children"]) > MAX_BLOCKS:
        raise PlanCapacityError(f"Sync plan exceeds Notion limits after compression. {info} "
                         f"blocks={len(body['children'])} max_blocks={MAX_BLOCKS}. No business data written.")
    return body, info


def decode_record(blocks):
    try:
        return _decode_record(blocks)
    except (KeyError, IndexError, AttributeError, TypeError, csv.Error) as exc:
        raise ValueError("Malformed sync plan or progress.") from exc


def _decode_record(blocks):
    chunks = [block_text(block) for block in blocks]
    marker = None
    if chunks and chunks[-1].startswith(PROGRESS_HEADER):
        marker = chunks.pop()[len(PROGRESS_HEADER):]
    header, _, content = "".join(chunks).partition("\n")
    payload, _, digest = content.rpartition("\n[SHA256]\n")
    if not payload or not digest:
        raise ValueError("Missing or truncated sync plan.")
    if header == HEADER + "plain":
        text = payload
    elif header == HEADER + "zlib+base64":
        try:
            packed = base64.b64decode(payload, validate=True)
            decoder = zlib.decompressobj()
            text = decoder.decompress(packed).decode("utf-8")
            if not decoder.eof or decoder.unused_data or base64.b64encode(packed).decode("ascii") != payload:
                raise ValueError("Invalid compressed sync plan.")
        except (ValueError, zlib.error) as error:
            raise ValueError("Invalid compressed sync plan.") from error
    else:
        raise ValueError("Unsupported sync plan format or encoding.")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != digest:
        raise ValueError("Sync plan checksum mismatch.")
    plan = _deserialize(text)
    if "progress" not in plan:
        if marker is not None:
            raise ValueError("Unexpected sync progress.")
        return plan, None
    if type(plan["progress"]) is not int or plan["progress"] != 1 or not marker:
        raise ValueError("Missing or unsupported creation progress.")
    data, check = marker.split("\n")
    if hashlib.sha256(f"{digest}\n{data}".encode()).hexdigest() != check:
        raise ValueError("Creation progress checksum mismatch.")
    progress = json.loads(data)
    started = progress["started"]
    if type(started) is not int or not 0 <= started <= create_count(plan):
        raise ValueError("Invalid creation progress.")
    if not isinstance(progress["repairs"], list) or set(progress) != {"started", "repairs"}:
        raise ValueError("Invalid repair list.")
    for task in progress["repairs"]:
        if isinstance(task, str) and re.fullmatch(r"(?:summary:\d{4}(?:-\d{2})?|\d{4}(?:-\d{2})?_\d+)", task):
            continue
        if (not isinstance(task, list) or len(task) != 5 or not isinstance(task[0], str)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", task[0])
                or not isinstance(task[2], str) or not task[2]
                or any(type(task[i]) is not int or task[i] <= 0 for i in (1, 3, 4))):
            raise ValueError("Invalid period repair task.")
    progress.update(block_id=blocks[-1].get("id"), digest=digest)
    return plan, progress


def decode_plan(blocks):
    return decode_record(blocks)[0]
