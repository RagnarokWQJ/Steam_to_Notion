"""Run python dashboard/install.py --help. No sync jobs are involved."""

import argparse
import getpass
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import UUID

from layout import (HOME, HISTORY, LIBRARY, REPORTS, TOPICS, archive, by_year, chart_hours, home,
                    report_index, review_book, time_machine, topic_index, year_book)
from notion import Notion, Rejected, install_content, query_rows
from schema import TABLES, fields, validate
from tables import TableSetup, check_pair, is_selection, read_schema


def notion_id(value):
    # A shared page link may have a view ID or a block ID in its query or fragment.
    path = urlsplit(value.strip()).path.rstrip("/")
    found = re.search(r"([a-f\d]{32}|[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12})$", path, re.I)
    if not found:
        raise ValueError("请检查 Notion 页面链接或数据源 ID。")
    return str(UUID(found.group(1)))


# Only descend into layout blocks. Never search other pages or a linked data source.
LAYOUT_BLOCKS = {"heading_1", "heading_2", "heading_3", "heading_4", "toggle", "column_list", "column"}


def child_pages(notion, parent):
    for b in notion.children(parent):
        if b["type"] == "child_page":
            yield b
        elif b["type"] in LAYOUT_BLOCKS and b.get("has_children", True):
            yield from child_pages(notion, b["id"])


def check_target(notion, parent, mode, year):
    page = notion.get("pages/" + parent)
    if page.get("archived") or page.get("in_trash") or page["parent"]["type"] in ("database_id", "data_source_id"):
        raise ValueError("请选择普通页面，不能选回收站或数据库中的记录。")
    title = f"{year} · 游戏年鉴" if mode == "year" else HOME
    children = child_pages(notion, parent) if mode == "year" else notion.children(parent)
    if any(b.get("child_page", {}).get("title") == title for b in children):
        raise ValueError(f"已存在「{title}」，保留原页，不重复安装。")
    if mode != "year":
        return

    # Moving 年度报告 into the footer can change its parent from a page to a block.
    owner = page["parent"]
    seen = set()
    while owner["type"] == "block_id":
        block_id = owner["block_id"]
        if block_id in seen:
            raise ValueError("年度报告的父级重复，无法确认展板归属。")
        seen.add(block_id)
        block = notion.get("blocks/" + block_id)
        if block["type"] not in LAYOUT_BLOCKS or block.get("in_trash"):
            raise ValueError("请核对年度报告所在的折叠标题或分栏。")
        owner = block["parent"]
    if owner["type"] != "page_id" or "".join(v["plain_text"] for v in page["properties"]["title"]["title"]) != REPORTS:
        raise ValueError("请粘贴展板中「年度报告」页面的链接。")
    root = owner["page_id"]
    pages = {"home": (HOME, root), "reports": (REPORTS, parent)}
    siblings = list(child_pages(notion, root))
    if not any(b["id"] == parent for b in siblings):
        raise ValueError("在展板中找不到这个年度报告页面。")
    for key, label in (("time", HISTORY), ("topics", TOPICS), ("lib", LIBRARY)):
        matches = [b["id"] for b in siblings if b["child_page"]["title"] == label]
        if len(matches) == 1:
            pages[key] = (label, matches[0])
    if "time" not in pages:
        raise ValueError("请核对同一展板下的时光机是否缺失或重名。")
    return pages


def load_sources(notion, ids, *, with_categories=True):
    if len({ids[k] for k in "ABDE"}) != 4:
        raise ValueError("四张表应使用不同的数据源 ID。")
    schemas = {}
    for key in "ABDE":
        cols = read_schema(notion, ids[key])
        validate(key, cols, ids)
        missing = []
        for name, (kind, _, _, _) in fields(key).items():
            if key == "A" and name == "简评" and cols.get("评价", {}).get("type") == "rich_text" and name not in cols:
                continue
            if name == "状态" and cols.get(name, {}).get("type") == "status":
                continue
            if cols.get(name, {}).get("type") != kind:
                missing.append(name)
                cols.pop(name, None)
        if missing:
            impact = {"A": "分类、评价、成就及个人收藏", "B": "时长与回忆录",
                      "D": "分期排行与占比", "E": "周期与年鉴摘要"}
            print(f"{key} 缺少或不兼容的展示列，{impact[key]}可能简化，不改原表：{'、'.join(missing)}")
        schemas[key] = cols
    if not with_categories:
        return schemas
    a = schemas["A"]
    rel = a.get("游戏类别", {}).get("relation", {})
    target = rel.get("data_source_id")
    if not target or rel.get("type") != "dual_property":
        a.pop("游戏类别", None)
        print("未读到 A ↔ F，保留五表展板，跳过类别画廊和专题。")
        return schemas
    if target in [ids[k] for k in "ABDE"] or ids.get("F", target) != target:
        raise ValueError("游戏类别关联目标不符，不能用其他数据源代替 F。")
    ids["F"] = target
    try:
        f = read_schema(notion, target)
    except Rejected:
        a.pop("游戏类别", None)
        print("类别库不可读，跳过类别画廊和专题。请核对 F 的读取权限。")
        return schemas
    if check_pair(a, f, ids)[0] != "关联游戏" or f.get("类别名", {}).get("type") != "title":
        raise ValueError("请核对 F 的类别名、反向属性和双向关联。")
    if "类别精选" in f and not is_selection(f["类别精选"], ids["A"]):
        raise ValueError("F 的类别精选应单向指向 A 且不限页数。")
    for name, (kind, _, _, _) in fields("F").items():
        if f.get(name, {}).get("type") != kind:
            print(f"类别画廊跳过缺少或不兼容的 F.{name}，不修改原表。")
            f.pop(name, None)
    schemas["F"] = f
    return schemas


def preview_layout(schemas):
    print("用 Ctrl+Alt+T（Mac 用 Cmd+Option+T）切换整页折叠。按每条灰字把对应区块拖到该行下方。")
    print("请在客户端将「游玩进度」按状态分组。年鉴请在有记录后单独生成。")
    if "F" in schemas:
        print("类别清单按 A.游戏类别分组，组序可手动调整。类别卡片内的专属画廊请按手册在 F 建立自引用模板。")
        if "类别摘要" not in schemas["F"]:
            print("画廊先显示类别名和介绍。手动补 F.类别摘要后，请在画廊属性中开启该列和换行。")
    b = schemas["B"]
    if "距今天数" in b:
        print("将尝试创建一张近 200 个完整自然日的彩色图表并开启数据标签。请在客户端确认免费额度和实际显示。")
        mode = chart_hours(b)
        if mode == "rounded":
            print("B.新增游戏时间仍逐行舍入。采用小时图时请按手册改为精确小时，未改前合计为近似值。")
        elif mode is None:
            print("未识别 B.新增游戏时间公式，改用 DeltaMinutes 按日求和，上限 1080 分钟。")
    else:
        print("B 缺少距今天数，首页仅放置图表占位。")


def read_days(notion, source, schema, year):
    cols = [unquote(schema[name]["id"]) for name in ("Date", "DeltaMinutes", "AppID")]
    yield from query_rows(notion, source, cols, by_year("Date", year))


def cover_path(cover):
    if cover is None:
        for name in ("cover.png", "cover.jpg", "dusk.png"):
            path = Path(__file__).with_name(name)
            if path.is_file():
                break
        else:
            return None
    else:
        path = Path(cover)
    with path.open("rb") as fp:
        start = fp.read(8)
    if not ((path.suffix.lower() == ".png" and start == b"\x89PNG\r\n\x1a\n")
            or (path.suffix.lower() in (".jpg", ".jpeg") and start.startswith(b"\xff\xd8\xff"))):
        raise ValueError("请选择 PNG 或 JPEG 封面图片。")
    return path


def install(notion, parent, mode, year=None, ids=None, *, tables_only=False, state_dir=None, cover=None,
            preview=False):
    if mode not in ("new", "existing", "year") or (tables_only and mode != "new"):
        raise ValueError("请核对安装方式。")
    if mode == "year" and (type(year) is not int or not 2000 <= year <= 9998):
        raise ValueError("请核对安装方式及四位年份。")
    if not tables_only:
        cover = cover_path(cover)
        print("将为新页面设置封面。" if cover else "未指定封面，稍后可在 Notion 中添加。")
    setup = None
    if mode == "new":
        setup = TableSetup(notion, parent, mode, state_dir=state_dir)
        setup.preview()
        if not tables_only:
            check_target(notion, parent, mode, year)
            if setup.state.get("layout_started"):
                raise ValueError("已有展板安装记录，保留原内容。可用 --tables-only 单独检查表。")
        if preview:
            if not tables_only:
                print("将创建六表和展板，尝试创建一张图表，可能占用免费额度。不会创建年鉴。")
            return
        ids = setup.apply()
        if tables_only:
            return ids
    else:
        pages = check_target(notion, parent, mode, year)
    ids = dict(ids)
    schemas = load_sources(notion, ids, with_categories=mode != "year")
    if mode == "year":
        rows = list(read_days(notion, ids["B"], schemas["B"], year))
        content = year_book(pages, schemas, year, rows)
        if preview:
            print("只会在年度报告下新增一本年鉴。顶部统计取生成时的数据，后续同步不会自动刷新。")
            return
        title = f"{year} · 游戏年鉴"
        pages["year"] = (title, notion.create_page(parent, title, "🏆"))
        if cover:
            notion.cover(pages["year"][1], notion.upload_cover(cover))
        install_content(notion, pages["year"][1], ids, content)
        print("请把新子页拖入「游戏年鉴」，按 PlayedMonth 字母升序分组，并隐藏其他年份。")
        return pages
    preview_layout(schemas)
    if preview:
        return
    if setup:
        setup.state["layout_started"] = True
        setup.save()
    root = notion.create_page(parent, HOME, "🕹️")
    pages = {"home": (HOME, root)}
    for key, label, icon in [("lib", LIBRARY, "🗃️"), ("topics", TOPICS, "🧩"),
                             ("time", HISTORY, "⏳"), ("reports", REPORTS, "📚")]:
        if key == "topics" and "F" not in schemas:
            continue
        pages[key] = (label, notion.create_page(root, label, icon))
    pages["reviews"] = ("长评集", notion.create_page(pages["lib"][1], "长评集", "✍️"))
    if cover:
        image = notion.upload_cover(cover)
        for _, page_id in pages.values():
            notion.cover(page_id, image)
    for key, make in [("home", home), ("lib", archive), ("time", time_machine), ("reports", report_index)]:
        install_content(notion, pages[key][1], ids, make(pages, schemas))
    install_content(notion, pages["reviews"][1], ids, review_book(pages))
    if "topics" in pages:
        install_content(notion, pages["topics"][1], ids, topic_index(pages, schemas))
    return pages


def main():
    parser = argparse.ArgumentParser(description="Steam × Notion 展板安装。默认预览，不写入。")
    parser.add_argument("mode", choices=["new", "upgrade", "existing", "year"],
                        help="new 建六表及新版展板，upgrade 只增补五表和 F，existing 只装展板，year 只加年鉴")
    parser.add_argument("--year", type=int, help="仅用于 year，指定四位年份")
    parser.add_argument("--cover", type=Path, help="为本次新建的展板页面统一设置本地 JPG 或 PNG 封面")
    parser.add_argument("--apply", action="store_true", help="允许执行写入，旧库增补还须在预览后输入确认文字")
    parser.add_argument("--tables-only", action="store_true", help="new 仅建表，保留空白展板位置")
    args = parser.parse_args()
    if args.tables_only and args.mode != "new":
        parser.error("--tables-only 仅用于 new")
    if args.cover and (args.tables_only or args.mode == "upgrade"):
        parser.error("--cover 仅用于安装展板或追加年鉴")
    if args.mode == "year" and (args.year is None or not 2000 <= args.year <= 9998):
        parser.error("year 需要用 --year 指定四位年份")
    if args.mode != "year" and args.year is not None:
        parser.error("--year 仅适用于 year，建库和安装展板均不生成年鉴")
    prompt = {"year": "年度报告页面链接：", "upgrade": "放置 F 的独立普通页面链接："}
    parent = notion_id(input(prompt.get(args.mode, "安装位置的页面链接：")))
    ids = {}
    if args.mode != "new":
        for k in ("ABCDE" if args.mode == "upgrade" else "ABDE"):
            ids[k] = notion_id(input(f"{TABLES[k][0]} 的数据源 ID："))
    token = getpass.getpass("Notion API: ").strip()
    if not token:
        parser.error("连接密钥不能为空")
    notion = Notion(token)
    if args.mode == "upgrade":
        setup = TableSetup(notion, parent, args.mode, ids)
        setup.preview()
        if args.apply:
            answer = input("核对以上清单和原有关联。输入「确认增补」才会写入：").strip()
            if answer != "确认增补":
                print("已取消，未写入。")
                return
            setup.apply(answer)
            print("增补完成。原业务记录和原展板未改动。")
            return
    else:
        install(notion, parent, args.mode, args.year, ids, tables_only=args.tables_only, cover=args.cover,
                preview=not args.apply)
        if args.apply:
            print("六表已核对，未安装展板。" if args.tables_only else "安装完成。请在 Notion 中打开目标页查看。")
            return
    print("检查通过，尚未写入。使用 --apply 才会执行。")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, UnicodeError):
        raise SystemExit("已停止。请检查网络、文件权限、可用字段和目标页现状。") from None
    except (ValueError, RuntimeError) as error:
        raise SystemExit(f"已停止，保留原内容。{error}") from None
