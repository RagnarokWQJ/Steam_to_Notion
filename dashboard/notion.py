"""HTTP calls for the standalone installer. No Steam or synchronization credentials."""

import time
from copy import deepcopy
from pathlib import Path

import requests


def next_cursor(batch, seen):
    status = batch.get("request_status", {"type": "complete"})
    if (not isinstance(batch.get("results"), list) or not isinstance(batch.get("has_more"), bool)
            or not isinstance(status, dict) or status.get("type") != "complete"):
        raise ValueError("Notion 查询不完整，请核对权限后重试。")
    cursor = batch.get("next_cursor")
    if batch["has_more"]:
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ValueError("Notion 分页游标缺失或重复。")
        seen.add(cursor)
    elif cursor is not None:
        raise ValueError("Notion 最后一页仍有游标。")
    return cursor


def query_rows(notion, source, fields, filters=None):
    body = {"page_size": 100}
    if filters:
        body["filter"] = filters
    seen = set()
    while True:
        batch = notion.request("POST", f"data_sources/{source}/query", body,
                               params={"filter_properties": fields})
        cursor = next_cursor(batch, seen)
        yield from batch["results"]
        if cursor is None:
            return
        body = {**body, "start_cursor": cursor}


class Rejected(RuntimeError):
    """A definite refusal can be corrected without replaying an unknown create."""

    def __init__(self, message="", status=None, *, chart_quota=False):
        super().__init__(message)
        self.status = status
        self.chart_quota = chart_quota


class Notion:
    def __init__(self, token):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2026-12-01",
        })

    def request(self, method, path, body=None, **kwargs):
        for attempt in range(4):
            r = self.session.request(method, "https://api.notion.com/v1/" + path,
                                     json=body, timeout=60, allow_redirects=False, **kwargs)
            if r.status_code == 429 and attempt < 3:
                time.sleep(int(r.headers.get("Retry-After", "2")))
                continue
            if r.status_code not in (200, 201):
                message = f"{method} {path.split('/')[0]} HTTP {r.status_code}，请核对权限、字段和安装进度。"
                if path == "views" and (body or {}).get("type") == "chart" and r.status_code in (400, 402, 403):
                    detail = r.text.lower()
                    quota = r.status_code == 402 or any(keyword in detail for keyword in (
                        "limit", "quota", "free plan", "upgrade", "paid plan", "额度", "上限"))
                    raise Rejected(message, r.status_code, chart_quota=quota)
                if r.status_code in (400, 401, 403, 404, 429):
                    raise Rejected(message, r.status_code)
                raise RuntimeError(message)
            return r.json()

    def get(self, path):
        return self.request("GET", path)

    def all(self, path, **params):
        seen = set()
        while True:
            result = self.request("GET", path, params=params)
            cursor = next_cursor(result, seen)
            yield from result["results"]
            if cursor is None:
                return
            params["start_cursor"] = cursor

    def children(self, page):
        return list(self.all(f"blocks/{page}/children"))

    def create_page(self, parent, title, emoji):
        page = self.request("POST", "pages", {
            "parent": page_parent(parent),
            "icon": {"type": "emoji", "emoji": emoji},
            "properties": {"title": [text(title)]},
        })
        if (not page.get("id") or page["id"] == parent or page.get("parent", {}).get("page_id") != parent
                or page.get("in_trash") or page.get("archived")):
            raise RuntimeError("无法核实新页面的归属，停止安装。")
        print("已创建子页面。", flush=True)
        return page["id"]

    def upload_cover(self, path):
        path = Path(path)
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        upload = self.request("POST", "file_uploads", {
            "mode": "single_part", "filename": path.name, "content_type": mime,
        })
        with path.open("rb") as fp:
            self.request("POST", f"file_uploads/{upload['id']}/send",
                         files={"file": (path.name, fp, mime)})
        return upload["id"]

    def cover(self, page, upload_id):
        self.request("PATCH", "pages/" + page, {
            "cover": {"type": "file_upload", "file_upload": {"id": upload_id}},
        })

    def append(self, page, blocks, first=False, after=None):
        payload = {"children": blocks}
        if first:
            payload["position"] = {"type": "start"}
        elif after:
            payload["position"] = {"type": "after_block", "after_block": {"id": after}}
        return self.request("PATCH", f"blocks/{page}/children", payload)["results"]

    def linked_group(self, page, anchor, source, tabs):
        # Only add tabs to the linked container returned for this page, never the source.
        container = None
        for tab in tabs:
            body = {"data_source_id": source, **tab}
            if container is None:
                body["create_database"] = {
                    "parent": page_parent(page), "show_data_source_title": False,
                    "position": {"type": "after_block", "block_id": anchor},
                }
            else:
                body["database_id"] = container
            v = self.request("POST", "views", body)
            returned = v.get("parent", {}).get("database_id")
            if not returned or v.get("data_source_id") != source or (container and returned != container):
                raise RuntimeError("新视图没有指向预期的数据源或展板容器。")
            if container is None:
                container = returned
                # Linked databases cannot reliably be retrieved as standalone databases.
                # Verify the new child on this page before adding more tabs.
                for delay in (0, 1, 2):
                    if delay:
                        time.sleep(delay)
                    try:
                        children = self.children(page)
                    except Rejected as error:
                        # The create already succeeded. A failed read must never trigger another chart.
                        raise RuntimeError("新视图已创建，位置回读失败，请核对页面。") from error
                    if any(left["id"] == anchor and right["id"] == container
                           for left, right in zip(children, children[1:])):
                        break
                else:
                    raise RuntimeError("无法确认新增关联视图的位置，保留页面并停止安装。")
            print("  +", tab["name"], flush=True)
        return container


def page_parent(page):
    return {"type": "page_id", "page_id": page}


def text(value, color="default", bold=False, link=None):
    span = {"type": "text", "text": {"content": value},
            "annotations": {"color": color, "bold": bold}}
    if link:
        span["text"]["link"] = {"url": link}
    return span


def layout_blocks(items):
    # A single append accepts only two nested levels. Add deeper toggle contents separately.
    initial = [deepcopy(item) for item in items if isinstance(item, dict)]
    deferred = []
    for i, b in enumerate(initial):
        if b["type"] == "heading_2" and any(
                child["type"] == "column_list" for child in b["heading_2"].get("children", [])):
            deferred.append((i, None, None, b["heading_2"].pop("children")))
        if b["type"] == "column_list":
            for j, col in enumerate(b["column_list"]["children"]):
                for k, part in enumerate(col["column"]["children"]):
                    content = part[part["type"]].pop("children", None)
                    if content:
                        deferred.append((i, j, k, content))

    return initial, deferred


def fill_toggles(notion, actual, initial, deferred):
    for i, j, k, content in deferred:
        heading = actual[i]
        if j is not None:
            col = notion.children(heading["id"])[j]
            heading = notion.children(col["id"])[k]
            expected = initial[i]["column_list"]["children"][j]["column"]["children"][k]
            if (col["type"] != "column" or heading["type"] != expected["type"]
                    or "".join(t["plain_text"] for t in heading[heading["type"]]["rich_text"]) !=
                    "".join(t["text"]["content"] for t in expected[expected["type"]]["rich_text"])):
                raise RuntimeError("分栏标题与预期不符，停止安装。")
        if not heading[heading["type"]].get("is_toggleable") or heading.get("has_children"):
            raise RuntimeError("预期的空折叠标题发生变化，停止安装。")
        notion.append(heading["id"], content, first=True)


def install_content(notion, page, refs, items):
    if any(x["type"] != "child_page" for x in notion.children(page)):
        raise RuntimeError("目标展板内已有内容，保留原页并停止。")
    initial, deferred = layout_blocks(items)
    added = notion.append(page, initial, first=True)
    # Notion may include existing child pages in the receipt. Compare only the inserted block IDs.
    for delay in (0, 1, 2):
        if delay:
            time.sleep(delay)
        actual = notion.children(page)[:len(initial)]
        direct = {b["id"] for b in actual}
        if (len(actual) == len(initial) and [v["type"] for v in actual] == [b["type"] for b in initial]
                and [r["id"] for r in added if r["id"] in direct] == [b["id"] for b in actual]):
            break
    else:
        raise RuntimeError("区块身份或顺序与预期不符，停止安装。")
    fill_toggles(notion, actual, initial, deferred)
    install_groups(notion, page, refs, items, actual)


def install_groups(notion, page, refs, items, actual):
    # Link groups can be adjacent, so keep the most recent block as the anchor.
    i = 0
    anchor = None
    for item in items:
        if isinstance(item, dict):
            anchor = actual[i]["id"]
            i += 1
            continue
        if len(item) == 3:
            key, tabs, fallback = item
            anchor = install_chart(notion, page, anchor, refs[key], tabs[0], fallback)
        else:
            key, tabs = item
            anchor = notion.linked_group(page, anchor, refs[key], tabs)


def install_chart(notion, page, anchor, source, primary, fallback):
    # A chart occupies its own group. Do not replay a write with an unknown outcome.
    before = [b["id"] for b in notion.children(page)]
    for tab in (primary, fallback):
        if tab is None:
            break
        try:
            return notion.linked_group(page, anchor, source, [tab])
        except Rejected as error:
            if error.status not in (400, 402, 403):
                raise
            if [b["id"] for b in notion.children(page)] != before:
                raise RuntimeError("图表请求后页面结构有变化，停止重试，请核对新增区块。") from error
            if error.chart_quota or error.status in (402, 403):
                print("图表受额度或权限限制，保留占位。")
                break
            print(f"图表 {tab['name']} 未被接受，HTTP {error.status}。")
    placeholder = {"object": "block", "type": "paragraph",
                   "paragraph": {"rich_text": [text("每日游戏时长 · 待配置", "gray")]}}
    added = notion.append(page, [placeholder], after=anchor)
    fresh = [b for b in added if b["type"] == "paragraph" and b["id"] not in before]
    if len(fresh) != 1:
        raise RuntimeError("无法确认图表占位的位置，保留现场并停止安装。")
    return fresh[0]["id"]
