"""Notion dashboard pages. Sort by raw minutes and group daily playtime by the recorded date."""

from collections import Counter
from datetime import date
from urllib.parse import unquote

from notion import text
from schema import FORMULAS, hours
from tables import formula_text

LIBRARY = "游戏档案馆"
TOPICS = "类别专题"
HISTORY = "时光机"
REPORTS = "年度报告"
HOME = "按任意键开始！"


def block(kind, *spans, **props):
    if spans:
        props["rich_text"] = [text(s) if isinstance(s, str) else s for s in spans]
    return {"object": "block", "type": kind, kind: props}


def link(label, page, color="default"):
    return text(label, color, True, "https://www.notion.so/" + page.replace("-", ""))


def nav(pages):
    cards = []
    for key, icon, color in [
        ("lib", "🎮", "blue"), ("topics", "🧩", "green"),
        ("time", "⏳", "purple"), ("reports", "🏆", "orange"),
    ]:
        if key not in pages:
            continue
        card = block("callout", link(pages[key][0], pages[key][1]),
                     icon={"type": "emoji", "emoji": icon}, color=color + "_background")
        cards.append(block("column", children=[card]))
    return block("column_list", children=cards)


def back(pages, *keys):
    icons = {"home": "🏠", "lib": "🎮", "topics": "🧩", "time": "⏳",
             "reports": "📚"}
    spans = []
    for key in keys:
        if key not in pages:
            continue
        if spans:
            spans.append(text("   "))
        label = "回到首页" if key == "home" else pages[key][0]
        spans.append(text(icons[key] + " "))
        spans.append(link(label, pages[key][1], "blue"))
    return block("paragraph", *spans)


def heading(index, label, *children):
    options = {"children": list(children)} if children else {}
    return block("heading_2", text(index + "   ", "orange"), label, is_toggleable=True, **options)


def hint(instruction):
    return block("paragraph", text(f"↳ {instruction}。完成后删除本行。", "gray"))


def drop_hint(name, suffix="整组"):
    return hint(f"将「{name}」{suffix}拖到本行下方")


def section(index, label, *groups):
    # Keep one drop target per view group, even when several share a heading.
    hints = [drop_hint(tabs[0]["name"]) for _, tabs in groups]
    return [heading(index, label, *hints), *groups]


def two_columns(left, right, ratio=0.60):
    return block("column_list", children=[
        block("column", width_ratio=ratio, children=left),
        block("column", width_ratio=round(1 - ratio, 2), children=right),
    ])


def condition(name, kind, op, value):
    return {"property": name, kind: {op: value}}


def num(name, op, value):
    return condition(name, "number", op, value)


def select(name, value):
    return condition(name, "select", "equals", value)


def dates(name, op, value):
    return condition(name, "date", op, value)


def all_of(*filters):
    return {"and": list(filters)}


def by_year(name, year):
    return all_of(dates(name, "on_or_after", f"{year}-01-01"), dates(name, "before", f"{year+1}-01-01"))


def view(schema, label, kind, columns, where=None, sort=(), quick=(), *, narrow=False, wrap_all=False, **options):
    # Include hidden fields explicitly. Notion otherwise adds technical columns.
    visible = [k for k in columns if k in schema]
    props = []
    widths = {
        "Name": 220, "GameLogRelation": 220, "评分": 72, "难度": 72, "状态": 95,
        "平台": 85, "显示平台": 96, "个人标签": 140, "游戏类别": 140, "简评": 280, "评价": 280,
        "价格": 90, "Period": 95, "时长占比": 100, "周期摘要": 560, "总结": 300, "说明": 150,
        "类别名": 166, "类别介绍": 280, "类别精选": 200, "关联游戏": 620, "收藏数": 88,
        "代表游戏": 200, "DeltaMinutes": 145,
        "TotalPlayTimeMinutes": 184, "PlayedGameNum": 160, "PlayTimeMinutes": 150,
        "未记录时长": 120, "总游戏时长": 120, "新增游戏时间": 128, "总游戏时间": 120,
    }
    if narrow:
        widths.update(Period=85, GameLogRelation=182, 周期摘要=480, 时长占比=90, 总游戏时长=105)
    # Some clients always show the B/D title. Keep it narrow and last in those tables.
    compact_title = kind == "table" and "GameLogRelation" in schema and "Name" in schema and "Name" not in visible
    hidden = [k for k in schema if k not in visible and not (compact_title and k == "Name")]
    for key in visible + hidden:
        item = {"property_id": key, "visible": key in visible}
        if key in visible:
            item["wrap"] = wrap_all or key in ("简评", "评价", "总结", "类别介绍", "类别摘要")
            if kind == "table":
                default = {"date": 122, "url": 100, "relation": 140, "multi_select": 140}
                item["width"] = widths.get(key, default.get(schema[key]["type"], 108))
        props.append(item)
    if compact_title:
        props.append({"property_id": "Name", "visible": False, "width": 60, "wrap": False})
    cfg = {"type": kind, "properties": props}
    if kind == "gallery":
        cfg.update(cover={"type": "page_cover"}, cover_size="small",
                   cover_aspect="cover", card_layout="list")
    elif kind == "table":
        cfg.update(wrap_cells=wrap_all, show_vertical_lines=False)
    elif kind == "calendar":
        cfg.update(date_property_id=unquote(schema["Date"]["id"]), show_weekends=True, view_range="month")
    cfg.update(options)
    tab = {"name": label, "type": kind, "configuration": cfg}
    if where:
        tab["filter"] = where
    if sort:
        tab["sorts"] = [{"property": k.lstrip("-"),
                         "direction": "descending" if k.startswith("-") else "ascending"}
                        for k in sort if k.lstrip("-") in schema]
    pinned = {key: {} for key in quick if key in schema}
    if pinned:
        tab["quick_filters"] = pinned
    return tab


def formula(name, kind, op, value):
    return {"property": name, "formula": {kind: {op: value}}}


def checked(name, value=True):
    return formula(name, "checkbox", "equals", value)


def any_of(*conditions):
    items = [c for c in conditions if c]
    if not items:
        return None
    return items[0] if len(items) == 1 else {"or": items}


def tag(a, label):
    return any_of(condition("个人标签", "multi_select", "contains", label) if "个人标签" in a else None,
                  condition(label, "checkbox", "equals", True) if a.get(label, {}).get("type") == "checkbox" else None)


def review_column(a):
    return "评价" if "简评" not in a and a.get("评价", {}).get("type") == "rich_text" else "简评"


def game_card(a, recent_time=False):
    names = (("近期时长标签", "最近游戏时长", "RecentPlayedTimeMinutes") if recent_time
             else ("累计时长标签", "游戏时长", "TotalPlaytimeMinutes"))
    duration = next((n for n in names if n in a), names[-1])
    return ["Name", duration, "成就标签" if "成就标签" in a else "成就数量"]


def review_columns(a):
    return ["Name", "评分", "难度", review_column(a), "长评链接", "显示平台", "游戏类别"]


def score_range():
    return [num("评分", "greater_than_or_equal_to", 9), num("评分", "less_than_or_equal_to", 10)]


def unopened():
    return [num("AppID", "greater_than", 0), num("TotalPlaytimeMinutes", "is_not_empty", True),
            num("TotalPlaytimeMinutes", "equals", 0)]


def completed(a):
    state = a.get("状态", {}).get("type")
    return any_of(condition("状态", state, "equals", "已通关") if state else None,
                  condition("状态", state, "equals", "全成就") if state else None,
                  dates("通关日期", "is_not_empty", True) if "通关日期" in a else None,
                  dates("全成就日期", "is_not_empty", True) if "全成就日期" in a else None)


def almost_done(a, kind):
    where = all_of(num("AppID", "greater_than", 0), num("TotalAchievement", "greater_than", 0),
                   formula("成就完成百分比", "number", "greater_than_or_equal_to", 0.8),
                   formula("成就完成百分比", "number", "less_than", 1))
    cols = ["Name", "成就标签", "成就数量"]
    if kind == "gallery":
        cols.insert(1, game_card(a)[1])
    return view(a, "临门一脚", kind, cols, where, ["-成就完成百分比", "Name"])


def achievements(a):
    tabs = []
    valid = [num("AppID", "greater_than", 0), num("TotalAchievement", "greater_than", 0)]
    card = game_card(a)
    if "成就数量" in a and "成就数量" not in card:
        card.append("成就数量")
    if "全成就" in a:
        tabs.append(view(a, "全成就", "gallery", card + ["全成就日期"],
                         all_of(*valid, checked("全成就")), ["-TotalAchievement", "Name"]))
    if "成就完成百分比" in a:
        tabs.append(almost_done(a, "gallery"))
    tabs.append(view(a, "已解锁", "gallery", ["Name", "成就标签", "成就数量"] if "成就数量" in a else
                     ["Name", "成就标签", "AchievedAchievement", "TotalAchievement"],
                     all_of(*valid, num("AchievedAchievement", "greater_than", 0)),
                     ["-AchievedAchievement", "Name"]))
    return tabs


def recent(a):
    active = num("RecentPlayed", "equals", 1)
    order = ["-RecentPlayedTimeMinutes", "Name"]
    label = "近两周" if "近期时长标签" in a else "近两周 · " + ("小时" if "最近游戏时长" in a else "分钟")
    tabs = [view(a, label, "gallery", game_card(a, True), active, order)]
    if "近半年活跃月数" in a:
        tabs.append(view(a, "常玩老友", "gallery", game_card(a, True) + ["近半年活跃月数"],
                         all_of(active, formula("近半年活跃月数", "number", "greater_than_or_equal_to", 4)), order))
    tabs.append(view(a, "累计最爱", "gallery", game_card(a),
                     num("TotalPlaytimeMinutes", "greater_than", 0), ["-TotalPlaytimeMinutes", "Name"]))
    return tabs


def recommendations(a):
    tabs = []
    if tag(a, "特别喜欢"):
        tabs.append(view(a, "特别喜欢", "gallery", review_columns(a), tag(a, "特别喜欢"), tag_order("特别喜欢")))
    if "评分" in a:
        tabs.append(view(a, "高分推荐", "gallery", review_columns(a), all_of(*score_range()), ["-评分", "Name"]))
    return tabs


def tag_order(label):
    if label == "想联机":
        return ["-RecentPlayedTimeMinutes", "-TotalPlaytimeMinutes", "Name"]
    if label == "近期想玩":
        return ["-入库日期", "Name"]
    if label == "想玩":
        return ["随机数", "Name", "AppID"]
    return ["-评分", "-TotalPlaytimeMinutes", "Name"]


def tonight(a):
    tabs = []
    for label in ("近期想玩", "想联机", "想玩"):
        if tag(a, label):
            tabs.append(view(a, label, "list", ["Name", "状态", "显示平台"], tag(a, label), tag_order(label)))
    if "随机数" in a:
        for title, order in (("今日盲盒", "随机数"), ("换一批", "-随机数")):
            tabs.append(view(a, title, "list", ["Name", "显示平台"], all_of(*unopened()), [order, "Name", "AppID"]))
    else:
        tabs.append(view(a, "待开封", "list", ["Name", "状态"], all_of(*unopened()), ["-入库日期", "Name"]))
    if "成就完成百分比" in a:
        tabs.append(almost_done(a, "list"))
    if tag(a, "值得重玩") and completed(a):
        tabs.append(view(a, "重温经典", "list", ["Name", "评分", "通关日期"],
                         all_of(tag(a, "值得重玩"), completed(a)), ["随机数", "Name"] if "随机数" in a else ["Name"]))
    inactive = num("RecentPlayed", "equals", 0)
    tabs.extend([
        view(a, "好久不见", "list", game_card(a),
             all_of(inactive, num("TotalPlaytimeMinutes", "greater_than", 1200)),
             ["-TotalPlaytimeMinutes", "Name"]),
        view(a, "浅尝辄止", "list", game_card(a),
             all_of(inactive, num("TotalPlaytimeMinutes", "greater_than", 0),
                    num("TotalPlaytimeMinutes", "less_than_or_equal_to", 120)), ["-TotalPlaytimeMinutes", "Name"]),
    ])
    return tabs


def day_group(b):
    return {"type": "date", "property_id": unquote(b["Date"]["id"]), "group_by": "day",
            "sort": {"type": "descending"}, "hide_empty_groups": True}


def last_days(count):
    return all_of(formula("距今天数", "number", "greater_than_or_equal_to", 1),
                  formula("距今天数", "number", "less_than_or_equal_to", count))


def diary(b):
    amount = "新增游戏时间" if "新增游戏时间" in b else "DeltaMinutes"
    columns = ["Date", "GameLogRelation", amount, "说明"]
    order = ["-Date", "-DeltaMinutes", "Name"]
    if "距今天数" in b:
        tabs = [view(b, "昨天", "list", columns, formula("距今天数", "number", "equals", 1), order),
                view(b, "最近七天", "table", columns, last_days(7), order)]
    else:
        tabs = [view(b, "最新记录 · Notion 日期", "list", columns,
                     any_of(dates("Date", "equals", "today"), dates("Date", "equals", "yesterday")), order),
                view(b, "近七天 · 含今天", "table", columns,
                     all_of(dates("Date", "after", "one_week_ago"), dates("Date", "on_or_before", "today")), order)]
    for name, label in (("往年同日", "历史上的今天"), ("往年同期", "那年此时")):
        if name in b:
            tabs.append(view(b, label, "table", columns, checked(name), order))
    tabs.append(view(b, "单日高光", "table", columns, num("DeltaMinutes", "greater_than_or_equal_to", 180), order))
    return tabs


def kind_of_period(kind):
    return select("Type", kind)


def total_column(d):
    return "总游戏时长" if "总游戏时长" in d else "PlayTimeMinutes"


def summary_columns(e):
    return ["Period", "周期摘要", "总结"] if "周期摘要" in e else [
        "Period", "总时间" if "总时间" in e else "TotalPlayTimeMinutes",
        "玩过" if "玩过" in e else "PlayedGameNum", "新增", "通关", "全成就", "总结"]


def current_rankings(d):
    if "距今期数" not in d:
        return []
    cols = ["GameLogRelation", total_column(d), "时长占比"]
    periods = [("本月", "Month", 0), ("上月", "Month", 1), ("今年", "Year", 0), ("去年", "Year", 1)]
    return [view(d, label + "排行", "table", cols,
                 all_of(kind_of_period(kind), formula("距今期数", "number", "equals", offset)),
                 ["-PlayTimeMinutes", "AppID"], narrow=True) for label, kind, offset in periods]


def summaries(e, *, narrow=False):
    cols = summary_columns(e)
    if narrow:
        cols.remove("总结")
    return [view(e, label, "table", cols, kind_of_period(period), ["-Period"], narrow=narrow)
            for label, period in (("历月总结", "Month"), ("历年总结", "Year"))]


def period_section(index, title, d, e, *, custom=False):
    ranks = current_rankings(d)
    if custom:
        cols = ["GameLogRelation", "Period", total_column(d), "时长占比"]
        for label, period in (("自选月榜", "Month"), ("自选年榜", "Year")):
            ranks.append(view(d, label, "table", cols, kind_of_period(period),
                              ["-PlayTimeMinutes", "AppID"], ["Period"], narrow=True))
    if not ranks:
        return section(index, title, ("E", summaries(e)))
    columns = two_columns([drop_hint(ranks[0]["name"])], [drop_hint("历月总结")], 0.45)
    return [heading(index, title, columns), ("D", ranks), ("E", summaries(e, narrow=True))]


def chart_hours(b):
    expr = formula_text(b.get("新增游戏时间", {}).get("formula", {}).get("expression"))
    if expr == formula_text(FORMULAS["B"]["新增游戏时间"][1]):
        return "exact"
    if expr == formula_text(hours("DeltaMinutes")):
        return "rounded"
    return None


def daily_chart(b, use_hours):
    prop = "新增游戏时间" if use_hours else "DeltaMinutes"
    cfg = {
        "type": "chart", "chart_type": "column",
        "x_axis": {"type": "date", "property_id": unquote(b["Date"]["id"]),
                   "group_by": "day", "sort": {"type": "ascending"}},
        "y_axis": {"aggregator": "sum", "property_id": unquote(b[prop]["id"])},
        "sort": "x_ascending", "color_theme": "colorful", "color_by_value": False,
        "height": "medium", "legend_position": "off", "show_data_labels": True,
        "grid_lines": "horizontal", "axis_labels": "both", "hide_empty_groups": False,
        "y_axis_min": 0, "y_axis_max": 18 if use_hours else 1080,
    }
    label = "每日游戏时长" if use_hours else "每日游戏时长 · 分钟"
    return {"name": label, "type": "chart", "configuration": cfg, "filter": last_days(200)}


def home(pages, schemas):
    a, b, d, e = (schemas[k] for k in "ABDE")
    cards = [view(a, label, "list", ["Name", "评分", "显示平台"], tag(a, label), tag_order(label))
             for label in ("个人代表作", "想联机") if tag(a, label)]
    cards.append(view(a, "累计时长", "list", game_card(a),
                      num("TotalPlaytimeMinutes", "greater_than", 0), ["-TotalPlaytimeMinutes", "Name"]))
    profile = block("callout", text("你好，我是［昵称］。来篝火边坐坐吧。", bold=True),
                    "\n\n我喜欢［游戏类型］，玩游戏时最爱［一件小事］。"
                    "\n有些游戏陪了我几百个小时，有些只用了一个晚上，就让我记住了很多年。"
                    "\n\n如果只能推荐一款，我会选《［游戏名］》，因为［一句不剧透的理由］。"
                    "\n\n🎮 常用平台　［平台］　　🔗 Steam 主页"
                    "\n🤝 最近想找人一起玩《［游戏名］》",
                    icon={"type": "emoji", "emoji": "👋"}, color="gray_background")
    choices = tonight(a)
    content = [
        two_columns([profile], [drop_hint(cards[0]["name"])]),
        ("A", cards),
        nav(pages),
        *section("01", "最近在玩", ("A", recent(a))),
        two_columns([heading("02", "每日游戏时长", drop_hint("每日游戏时长", "图表或占位文字"))],
                    [heading("03", "今晚玩什么", drop_hint(choices[0]["name"]))], 0.65),
    ]
    if "距今天数" in b:
        use_hours = chart_hours(b) is not None
        content.append(("B", [daily_chart(b, use_hours)], daily_chart(b, False) if use_hours else None))
    else:
        content.append(block("paragraph", text("每日游戏时长 · 待配置", "gray")))
    showcase = achievements(a)
    content += [
        ("A", choices),
        *section("04", "全成就展柜" if "全成就" in a else "成就进度",
                 ("A", [showcase[0] if "全成就" in a else showcase[-1]])),
    ]
    picks = recommendations(a)
    if picks:
        content += section("05", "我的推荐", ("A", picks))
    memories = [("B", diary(b))]
    review = review_column(a)
    old = any_of(condition(review, "rich_text", "is_not_empty", True) if review in a else None,
                 condition("长评链接", "url", "is_not_empty", True) if "长评链接" in a else None)
    if old and "随机数" in a:
        memories.append(("A", [view(a, "随机旧评", "list", review_columns(a), old, ["随机数", "Name", "AppID"])]))
    content += section("06", "游戏回忆录", *memories)
    content += period_section("07", "近期与年度", d, e)
    subpages = [drop_hint(pages[key][0], "子页面") for key in ("lib", "topics", "time", "reports") if key in pages]
    return content + [
        block("divider"),
        block("heading_3", text("子页面", "gray"), is_toggleable=True, children=subpages),
    ]


def progress(a):
    return view(a, "游玩进度", "gallery", ["Name", "累计时长标签", "成就数量", "成就标签"],
                condition("状态", a["状态"]["type"], "is_not_empty", True),
                ["-RecentPlayedTimeMinutes", "-TotalPlaytimeMinutes", "Name"],
                ["状态", "平台", "游戏类别"], card_layout="compact")


def archive(pages, schemas):
    a = schemas["A"]
    filters = ["游戏类别", "平台", "状态", "评分", "难度", "个人标签"]
    top = ["-TotalPlaytimeMinutes", "Name"]
    card = game_card(a)
    wall = [view(a, "全部游戏", "gallery", card + ["显示平台", "评分"], sort=top, quick=filters),
            view(a, "待开封", "gallery", ["Name", "游戏类别"], all_of(*unopened()), ["-入库日期", "Name"]),
            view(a, "年度足迹", "gallery", ["Name", "PlayedYear"],
                 condition("PlayedYear", "multi_select", "is_not_empty", True), top, ["PlayedYear"]),
            view(a, "游戏清单", "table", ["Name", "状态", "显示平台", "游戏类别", "个人标签",
                 "入库日期", "价格", "未记录时长", "最近在玩", "StoreUrl"], sort=["-入库日期", "Name"], quick=filters)]
    content = [back(pages, "home", "topics", "time", "reports"), *section("01", "收藏墙", ("A", wall))]
    favorites = []
    if "评分" in a:
        favorites.append(view(a, "满分收藏", "gallery", review_columns(a), num("评分", "equals", 10), top))
    for label in ("特别喜欢", "值得重玩", "想联机"):
        if tag(a, label):
            favorites.append(view(a, label, "gallery", card + ["评分", review_column(a)], tag(a, label), tag_order(label)))
    if "截图" in a:
        favorites.append(view(a, "截图", "gallery", ["Name", "截图"],
                              condition("截图", "files", "is_not_empty", True), ["-评分", "-TotalPlaytimeMinutes", "Name"],
                              cover={"type": "property", "property_id": unquote(a["截图"]["id"])}))
    if favorites:
        content += section("02", "我的珍藏", ("A", favorites))
    if "状态" in a:
        content += section("03", "游玩进度", ("A", [progress(a)]))
    notes = []
    if "评分" in a:
        notes.append(view(a, "评分与简评", "table", review_columns(a),
                          num("评分", "is_not_empty", True), ["-评分", "Name"], filters))
    if "已评价" in a:
        notes.append(view(a, "所有评价", "table", review_columns(a), checked("已评价"), ["-评分", "-TotalPlaytimeMinutes", "Name"], filters))
    if "难度" in a:
        notes.append(view(a, "按难度", "table", review_columns(a), num("难度", "is_not_empty", True),
                          ["-难度", "Name"], ["游戏类别"]))
    if "长评链接" in a:
        notes.append(view(a, "长评索引", "list", review_columns(a),
                          condition("长评链接", "url", "is_not_empty", True), ["-评分", "-TotalPlaytimeMinutes", "Name"]))
    hints = [drop_hint(notes[0]["name"])] if notes else []
    hints.append(drop_hint(pages["reviews"][0], "子页面"))
    content.append(heading("04", "我的评价", *hints))
    if notes:
        content.append(("A", notes))
    challenge = sorted(achievements(a), key=lambda t: t["name"] != "临门一脚")
    content += section("05", "成就挑战", ("A", challenge))
    tidy = []
    if "游戏类别" in a:
        missing = condition("游戏类别", "relation", "is_empty", True)
        tidy.append(view(a, "近期玩过但未分类", "table", ["Name", "游戏类别", "最近在玩"],
                         all_of(missing, num("RecentPlayed", "equals", 1)), ["-RecentPlayedTimeMinutes", "Name"]))
        if "评分" in a:
            tidy.append(view(a, "高分未分类", "table", ["Name", "游戏类别", "评分"],
                             all_of(missing, *score_range()), ["-评分", "Name"]))
    if "已评价" in a and completed(a):
        tidy.append(view(a, "通关后还没写评价", "table", review_columns(a),
                         all_of(completed(a), checked("已评价", False)), ["-通关日期", "-全成就日期", "Name"]))
    if tidy:
        content += section("06", "待整理", ("A", tidy))
    return content


def review_book(pages):
    return [
        back(pages, "home", "lib", "topics"),
        block("heading_3", "我的文章", is_toggleable=True, children=[
            block("paragraph", "有些游戏，打完之后还想再说些什么。"),
            hint("将长评链接拖到本行下方，也可以直接新建文章")]),
    ]


def topic_index(pages, schemas):
    a, f = schemas["A"], schemas["F"]
    categories = [
        view(f, "类别画廊", "gallery", ["类别名", "类别介绍", "类别摘要"],
             sort=["-累计时长", "-收藏数", "类别名"], cover=None, cover_size="medium", wrap_all=True),
        view(f, "本类游戏", "table", ["类别名", "收藏数", "关联游戏"],
             sort=["-收藏数", "类别名"], wrap_all=True),
        view(f, "类别精选", "table", ["类别名", "类别介绍", "类别精选"],
             sort=["类别名"], wrap_all=True),
    ]
    # Group by the actual relation, not a frozen list of category titles or IDs.
    classified = condition("游戏类别", "relation", "is_not_empty", True)
    group = {"type": "relation", "property_id": unquote(a["游戏类别"]["id"]),
             "sort": {"type": "manual"}, "hide_empty_groups": True}
    quick = ["游戏类别", "状态", "平台", "评分"]
    order = ["-TotalPlaytimeMinutes", "Name"]
    games = [
        view(a, "类别清单", "table", ["Name", "状态", "评分", "难度", "累计时长标签", "成就数量", "显示平台"],
             classified, order, quick, group_by=group),
    ]
    return [
        back(pages, "home", "lib", "time", "reports"),
        *section("01", "类别总览", ("F", categories)),
        *section("02", "按类别看游戏", ("A", games)),
    ]


def time_machine(pages, schemas):
    b, d, e = schemas["B"], schemas["D"], schemas["E"]
    hours = "新增游戏时间" if "新增游戏时间" in b else "DeltaMinutes"
    ranks = ["GameLogRelation", "Period", total_column(d), "时长占比"]
    return [
        back(pages, "home", "lib", "topics", "reports"),
        heading("01", "翻翻日历", drop_hint("游玩日历")),
        ("B", [
            view(b, "游玩日历", "calendar", ["Name", hours], sort=["-DeltaMinutes"]),
            view(b, "按天回看", "table", ["GameLogRelation", "DeltaMinutes", "说明"],
                 sort=["-Date", "-DeltaMinutes"], group_by=day_group(b)),
            *diary(b),
        ]),
        heading("02", "查一款游戏", drop_hint("月度足迹")),
        ("D", [
            view(d, label, "table", ranks, kind_of_period(period),
                 ["-PeriodID"], ["GameLogRelation", "Period"])
            for label, period in (("月度足迹", "Month"), ("年度足迹", "Year"))
        ]),
        *period_section("03", "月与年", d, e, custom=True),
    ]


def report_index(pages, schemas):
    return [
        back(pages, "home", "lib", "topics", "time"),
        ("E", list(reversed(summaries(schemas["E"])))),
        block("heading_2", "游戏年鉴", is_toggleable=True, children=[
            hint("生成游戏年鉴后，将对应年份的子页面拖到本行下方")]),
    ]


def calendar_highlights(rows, year):
    daily = Counter()
    seen = set()
    for row in rows:
        fields = row["properties"]
        raw_date = (fields.get("Date", {}).get("date") or {}).get("start")
        try:
            day = date.fromisoformat(raw_date) if isinstance(raw_date, str) and len(raw_date) == 10 else None
        except ValueError:
            day = None
        app = fields.get("AppID", {}).get("number")
        minutes = fields.get("DeltaMinutes", {}).get("number")
        if (not day or day.year != year or type(app) not in (int, float) or app <= 0 or app != int(app)
                or type(minutes) not in (int, float) or minutes < 0 or minutes != int(minutes) or (day, app) in seen):
            return [block("paragraph", text("日历统计 · 待核对", "gray"))]
        seen.add((day, app))
        if minutes > 0:
            daily[day] += int(minutes)
    if not daily:
        return [block("paragraph", text("日历统计 · 暂无记录", "gray"))]

    dates_played = sorted(daily)
    streak = best = 0
    last = None
    for day in dates_played:
        streak = streak + 1 if last and (day - last).days == 1 else 1
        best = max(best, streak)
        last = day
    peak = max(dates_played, key=daily.get)
    matched = sum(v == daily[peak] for v in daily.values())
    peak_date = f"{peak.month} 月 {peak.day} 日" + (f" 等 {matched} 天" if matched > 1 else "")
    cards = [
        ("📆", "游玩天数", f"{len(daily)} 天"),
        ("🔥", "最长连续天数", f"{best} 天"),
        ("🏔️", "单日峰值", f"{daily[peak]:,} 分钟 · {peak_date}"),
    ]
    return [
        block("callout", text(label + "   ", "gray"), text(value, bold=True),
              icon={"type": "emoji", "emoji": icon}, color="gray_background")
        for icon, label, value in cards
    ]


def year_book(pages, schemas, year, rows=()):
    a, b, d, e = (schemas[k] for k in "ABDE")
    yearly = all_of(kind_of_period("Year"), select("Period", str(year)))
    monthly = all_of(kind_of_period("Month"), select("Year", str(year)))
    this_year = condition("Period", "title", "equals", str(year))
    last_year = condition("Period", "title", "equals", str(year - 1))
    gallery = []
    for field in ("通关日期", "全成就日期", "PlayedYear", "入库日期"):
        if field == "PlayedYear":
            gallery.append(view(a, "这一年玩过", "gallery", ["Name", "评分", "成就标签"],
                                all_of(num("AppID", "greater_than", 0),
                                       condition(field, "multi_select", "contains", str(year))),
                                ["-评分", "Name"], ["PlayedMonth"]))
        elif field in a:
            gallery.append(view(a, field[:-2], "gallery", ["Name", field],
                                all_of(num("AppID", "greater_than", 0), *by_year(field, year)["and"]), [field, "Name"]))
    journal = [
        block("heading_3", "🏆 我的年度最佳", is_toggleable=True, children=[
            block("callout", text("《［游戏名称］》", bold=True),
                  "\n这一年玩过那么多游戏，最后最想留下来的，还是这一款。"
                  "\n［写下它打动你的原因，或者一个至今仍然记得的瞬间。］",
                  icon={"type": "emoji", "emoji": "🌟"}, color="yellow_background"),
            hint("示例已就位，可将获奖游戏的链接拖到本行下方")]),
        block("heading_3", "年度总结", is_toggleable=True, children=[
            block("paragraph", "这一年，我在游戏里去了哪些地方，又遇见了怎样的故事？"
                  "\n［写下最难忘的经历、意外的惊喜，以及留给明年的愿望。］"),
            hint("示例已就位，可将自己的年度笔记拖到本行下方")]),
    ]
    return [
        back(pages, "home", "lib", "topics", "time", "reports"),
        two_columns(journal, calendar_highlights(rows, year), 0.62),
        heading("01", f"{year} 的游戏时光", drop_hint("十二个月")),
        ("E", [
            view(e, "十二个月", "table", summary_columns(e),
                 all_of(kind_of_period("Month"), condition("Period", "title", "starts_with", f"{year}-")), ["Period"]),
            view(e, "与上一年对照", "table", summary_columns(e),
                 all_of(kind_of_period("Year"), {"or": [this_year, last_year]}), ["-Period"]),
        ]),
        *section("02", "年度足迹", ("A", gallery)),
        two_columns([heading("03", "时间都给了谁", drop_hint("年度排行"))],
                    [heading("04", "单日高光", drop_hint("单款单日排行", "视图"))], 0.50),
        ("D", [
            view(d, "年度排行", "table", ["GameLogRelation", total_column(d), "时长占比"], yearly,
                 ["-PlayTimeMinutes", "AppID"], narrow=True),
            view(d, "每月排行", "table", ["GameLogRelation", total_column(d), "时长占比"], monthly,
                 ["-PlayTimeMinutes", "AppID"], narrow=True, group_by={
                     "type": "select", "property_id": unquote(d["Period"]["id"]),
                     "sort": {"type": "ascending"}, "hide_empty_groups": True}),
        ]),
        ("B", [view(b, "单款单日排行", "table", ["GameLogRelation", "Date",
                  "新增游戏时间" if "新增游戏时间" in b else "DeltaMinutes"],
                    by_year("Date", year), ["-DeltaMinutes", "-Date"], narrow=True)]),
    ]
