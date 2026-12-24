"""Column names, descriptions and formulas shared by new installs, upgrades and the manual."""

TABLES = {
    "A": ("游戏数据总览", "NOTION_GAME_DATA_SOURCE_ID"),
    "B": ("游戏时长记录", "NOTION_PLAYTIME_DATA_SOURCE_ID"),
    "C": ("更新记录", "NOTION_SYNC_LOG_DATA_SOURCE_ID"),
    "D": ("月度年度统计", "NOTION_PERIOD_DATA_SOURCE_ID"),
    "E": ("月度年度总结", "NOTION_SUMMARY_DATA_SOURCE_ID"),
    "F": ("游戏类别", None),
}

# Schema names and single-direction relations follow NOTION.md.
BASE = {
    "A": {
        "title": "Name",
        "number": "AppID TotalPlaytimeMinutes UnrecordPlaytimeMinutes RecentPlayed RecentPlayedTimeMinutes TotalAchievement AchievedAchievement",
        "url": "StoreUrl HeaderImageUrl IconImageUrl",
        "multi_select": "PlayedYear PlayedMonth",
    },
    "B": {"title": "Name", "number": "AppID TotalPlaytimeMinutes DeltaMinutes", "date": "Date"},
    "C": {
        "title": "Index", "date": "DateTime", "select": "Mode Status",
        "number": "SteamGameNum NotionGameNum CreatedGameNum UpdatedGameNum UnchangedGameNum CreatedPlaytimeRecordNum SkippedExtraNotionGameNum ErrorNum",
    },
    "D": {
        "title": "Name", "rich_text": "PeriodID", "select": "Period Type Year Month",
        "number": "AppID PlayTimeMinutes",
    },
    "E": {
        "title": "Period", "select": "Type",
        "number": "NewGameNum CompleteGameNum FullAchievementGameNum PlayedGameNum TotalPlayTimeMinutes",
    },
}

RELATIONS = {
    "A": {"MonthSummaryRelation": "E", "YearSummaryRelation": "E"},
    "B": {"GameLogRelation": "A", "PeriodRelation": "D"},
    "D": {"GameLogRelation": "A", "SummaryRelation": "E"},
}

OPTIONS = {
    "Mode": ["Initial", "Daily", "SameDayRepeat"],
    "Status": ["Running", "Success"],
    "Type": ["Month", "Year"],
    "Month": [str(i) for i in range(1, 13)],
    "状态": ["正在玩", "搁置中", "已通关", "全成就", "已弃坑"],
    "个人标签": ["个人代表作", "特别喜欢", "想玩", "近期想玩", "想联机", "值得重玩", "长期游玩"],
    "平台": ["NS", "PS", "Xbox", "Epic", "GOG", "手机", "其他"],
}
CATEGORY_ICONS = {
    "解谜": "🧩", "逻辑解谜": "🧠", "推理解谜": "🔍", "点击解谜": "🖱️",
    "平台解谜": "💠", "纸笔解谜": "🔢", "动作": "⚔️", "平台跳跃": "🍄",
    "RPG": "🧙🏼", "类银河战士恶魔城": "🏰", "策略": "♟️", "模拟经营": "🏪",
    "卡牌": "🃏", "肉鸽": "🎲", "生存建造": "⛏️", "射击": "🔫",
    "恐怖": "👻", "剧情": "📖", "塔防": "🛡️", "竞速": "🏎️",
    "弹幕": "🛩️", "联机": "👥",
}
CATEGORIES = list(CATEGORY_ICONS)
EXTRA = {
    "A": {"select": "状态 平台", "multi_select": "个人标签", "number": "评分 难度 价格",
          "rich_text": "简评", "url": "长评链接", "date": "入库日期 通关日期 全成就日期", "files": "截图"},
    "B": {"rich_text": "说明"},
    "E": {"rich_text": "总结"},
    "F": {"title": "类别名", "rich_text": "类别介绍"},
}

DESCRIPTIONS = {
    "A": {
        "Name": "游戏名称，Steam 页由同步更新，手工页自由填写。",
        "AppID": "Steam 唯一正整数编号，手工页留空。",
        "TotalPlaytimeMinutes": "累计分钟基准，手工页留空，勿填 0。",
        "UnrecordPlaytimeMinutes": "未分配到每日记录的历史分钟，手工页留空。",
        "RecentPlayed": "Steam 近期列表中出现记 1，否则记 0。",
        "RecentPlayedTimeMinutes": "Steam 近两周分钟，未知可空。",
        "TotalAchievement": "Steam 成就总数，未知可空。",
        "AchievedAchievement": "已达成数量，0 与未知分开。",
        "StoreUrl": "Steam 商店地址。",
        "HeaderImageUrl": "封面来源地址，可能为空。",
        "IconImageUrl": "图标来源地址，可能为空。",
        "PlayedYear": "有正增量的年份，动态添加 YYYY。",
        "PlayedMonth": "有正增量的月份，动态添加 YYYY-MM。",
        "MonthSummaryRelation": "指向 E 的月总结，可多条。手工页留空。",
        "YearSummaryRelation": "指向 E 的年总结，可多条。手工页留空。",
        "游戏类别": "手选分类。可选 F 中一个或多个类别。请从这里维护归属。",
        "状态": "个人游玩进度，可留空，独立于 Steam 成就。",
        "平台": "手工游戏所属平台。Steam 页无需填写。",
        "个人标签": "代表作、心愿和偏好，可自定义，不代替游戏类别。",
        "评分": "个人喜爱程度，建议 0～10，可填小数，空白表示未评。",
        "难度": "挑战程度，建议 0～10，可填小数，0 表示很容易。不参与推荐或已评分统计。",
        "价格": "实际购入金额，统一币种。免费填 0，未知留空。",
        "简评": "对整款游戏的简短评价。",
        "长评链接": "粘贴独立长评页面或文章的网址。",
        "入库日期": "取得游戏的日期，支持手填及 Steam 页 CSV 导入。",
        "通关日期": "完全手填，由本人认定通关。同步不会根据成就或状态推算。",
        "全成就日期": "可选。完整成就同步仅在空白且时间可信时尝试补入北京时间日期。已有值保留，可自行校正，清空后可能再补。",
        "截图": "一款游戏可以添加多张截图，选填。",
    },
    "B": {
        "Name": "游戏名称快照。", "AppID": "与归属日期共同标识一款游戏的每日明细。",
        "Date": "北京时间归属日，日期不带时刻。", "DeltaMinutes": "本次计入该日的新增分钟。",
        "TotalPlaytimeMinutes": "生成明细时的累计分钟。",
        "GameLogRelation": "指向 A 的原游戏页。", "PeriodRelation": "指向 D 的对应月、年两条统计。",
        "说明": "仅这一条游玩记录的笔记。",
    },
    "C": {
        "Index": "顺序编号，标题保存正整数字符串。", "DateTime": "北京时间快照时刻，包含时间。",
        "Mode": "初始化、每日同步或同日刷新。", "Status": "执行状态，旧 CompletedWithErrors 保留。",
        "SteamGameNum": "本次合并的 Steam 游戏数。", "NotionGameNum": "写入前 A 的 Steam 页数。",
        "CreatedGameNum": "计划新增游戏页数。", "UpdatedGameNum": "计划更新游戏页数。",
        "UnchangedGameNum": "无需更新的游戏数。", "CreatedPlaytimeRecordNum": "新增每日明细数。",
        "SkippedExtraNotionGameNum": "A 中本次 Steam 未返回的有效游戏数。",
        "ErrorNum": "异常数，结合 Status 判断是否已记账。",
    },
    "D": {
        "Name": "统计标题。", "PeriodID": "周期与编号构成的唯一键，如 2026-06_12345。",
        "Period": "动态周期 YYYY 或 YYYY-MM。", "Type": "月或年。", "Year": "动态年份 YYYY。",
        "Month": "月份 1～12，年度行留空。", "AppID": "对应游戏的 Steam 编号。",
        "PlayTimeMinutes": "本游戏该期新增分钟之和。", "GameLogRelation": "指向 A 的原游戏页。",
        "SummaryRelation": "指向 E 的同类型、同周期唯一总结。",
    },
    "E": {
        "Period": "周期标题 YYYY 或 YYYY-MM。", "Type": "月或年。",
        "NewGameNum": "按 A 入库日期统计的 Steam 游戏数。", "CompleteGameNum": "按通关日期统计的 Steam 游戏数。",
        "FullAchievementGameNum": "按全成就日期统计的 Steam 游戏数。", "PlayedGameNum": "本期有时长统计的游戏数。",
        "TotalPlayTimeMinutes": "本期各游戏分钟之和。",
        "总结": "个人手写的月度或年度感想，与自动生成的周期摘要分开保留。",
    },
    "F": {"类别名": "每个平级类别一页，可自行增删改名。", "类别介绍": "类别的简短导语，长介绍可以写入正文。",
          "关联游戏": "自动联动，勿手改。由 A 的游戏类别生成，改动会改变分类归属。",
          "类别精选": "手选本类的代表作。单向指向 A，不改变分类，未归入本类的选择不展示。"},
}


# Calendar arithmetic on a date-only anchor avoids adding eight hours to a user's local clock.
DAY = 'floor((timestamp(now()) + 28800000) / 86400000)'
TODAY = f'dateAdd(parseDate("1970-01-01"), {DAY}, "days")'
STEAM = 'prop("AppID") > 0 and prop("AppID") == floor(prop("AppID"))'
KNOWN = ('prop("TotalAchievement") > 0 and format(prop("AchievedAchievement")) != "" '
         'and prop("AchievedAchievement") >= 0 and prop("AchievedAchievement") <= prop("TotalAchievement")')
CLEARED = ('["已通关", "全成就"].includes(current.prop("状态")) or not empty(current.prop("通关日期")) '
           'or not empty(current.prop("全成就日期"))')


def hours(name):
    return f'if(format(prop("{name}")) == "", empty(), round(prop("{name}") / 6) / 10)'


def duration(name, unknown=""):
    return (f'lets(m, prop("{name}"), tenths, round(m / 6), ifs(format(m) == "", "{unknown}", '
            'm < 60, format(m) + " 分钟", format(floor(tenths / 10)) + "." + format(tenths % 10) + " 小时"))')


PERIOD_START = ('lets(p, prop("Period"), k, prop("Type"), ifs('
                'k == "Month" and test(p, "^[1-9][0-9]{3}-(0[1-9]|1[0-2])$"), parseDate(p + "-01"), '
                'k == "Year" and test(p, "^[1-9][0-9]{3}$"), parseDate(p + "-01-01"), empty()))')
PERIOD_DISTANCE = (f'lets(t, {TODAY}, p, prop("周期首日"), if(empty(p), empty(), '
                   'if(prop("Type") == "Year", year(t) - year(p), (year(t) - year(p)) * 12 + month(t) - month(p))))')

# Insertion order is also the manual creation order. Add dependent formulas last.
FORMULAS = {k: {} for k in TABLES}
for field, prefix in (("入库日期", "Buy"), ("通关日期", "Complete"), ("全成就日期", "FullAchievement")):
    for suffix, fmt in (("Year", "YYYY"), ("Month", "YYYY-MM")):
        FORMULAS["A"][prefix + suffix] = (f'{field}的 {fmt}，供 Steam 总结读取。',
            f'if(empty(prop("{field}")), "", formatDate(prop("{field}"), "{fmt}"))')

FORMULAS["A"].update({
    "显示平台": ("有有效编号时显示 Steam，否则显示手填平台。", f'if({STEAM}, "Steam", format(prop("平台")))'),
    "游戏时长": ("累计小时，保留一位小数。", hours("TotalPlaytimeMinutes")),
    "未记录时长": ("未分配到每日记录的历史小时，未知留空。", hours("UnrecordPlaytimeMinutes")),
    "最近在玩": ("Steam 近期列表标记为 1 时勾选，与手填状态独立。", 'prop("RecentPlayed") == 1'),
    "最近游戏时长": ("近两周小时，保留一位小数。", hours("RecentPlayedTimeMinutes")),
    "累计时长标签": ("不足一小时显示分钟，未知留空。", duration("TotalPlaytimeMinutes")),
    "近期时长标签": ("近两周带单位的时长。", duration("RecentPlayedTimeMinutes")),
    "成就数量": ("显示已达成数和总数。",
             f'if({KNOWN}, "成就 " + format(prop("AchievedAchievement")) + " / " + format(prop("TotalAchievement")), "")'),
    "成就完成百分比": ("原始进度比例，可设置成百分比进度条。",
                f'if({KNOWN}, prop("AchievedAchievement") / prop("TotalAchievement"), empty())'),
    "全成就": ("当前已达成全部 Steam 成就。",
            f'{STEAM} and {KNOWN} and prop("AchievedAchievement") == prop("TotalAchievement")'),
    "成就标签": ("真实达成全部才显示金色徽章，普通进度向下截取。",
             f'ifs(not ({STEAM} and {KNOWN}), "", prop("全成就"), style("✦ 👑 全成就 · 100% ✦", "b", "yellow"), '
             'prop("AchievedAchievement") == 0, "🏆 0%", '
             '"🏆 " + format(floor(prop("AchievedAchievement") * 1000 / prop("TotalAchievement")) / 10) + "%")'),
    "近半年活跃月数": ("本月及前五个自然月内的不同活跃月数。",
               f'lets(t, {TODAY}, months, [0, 1, 2, 3, 4, 5].map(formatDate(dateSubtract(t, current, "months"), "YYYY-MM")), '
               'prop("PlayedMonth").unique().filter(months.includes(current)).length())'),
    "随机数": ("同一北京时间日期和游戏保持相同顺序。",
            f'lets(d, {DAY}, s, if({STEAM}, "S" + format(prop("AppID")), "M" + id()), '
            'n, s.match(".").map((index + 1) * (index + 17) * let(ch, current, findIndex("0123456789abcdefMS-".match("."), current == ch))).sum(), '
            '((n + d) * (n + 3 * d + 17)) % 1000003)'),
    "已评价": ("有效评分、简评或长评任一项即可，单填难度不算。",
            '(format(prop("评分")) != "" and prop("评分") >= 0 and prop("评分") <= 10) or '
            'not empty(prop("简评")) or not empty(prop("长评链接"))'),
})
FORMULAS["B"] = {
    "新增游戏时间": ("当日新增小时，保留计算精度，显示可设一位小数。",
                 'if(format(prop("DeltaMinutes")) == "", empty(), prop("DeltaMinutes") / 60)'),
    "总游戏时间": ("生成这条明细时的累计小时快照，不能跨日求和。", hours("TotalPlaytimeMinutes")),
    "距今天数": ("按北京时间，昨日为 1。",
             f'if(empty(prop("Date")), empty(), dateBetween({TODAY}, dateStart(prop("Date")), "days"))'),
    "往年同日": ("往年同月同日，闰日只匹配闰日。",
             f'lets(t, {TODAY}, d, prop("Date"), if(empty(d), false, year(d) < year(t) and '
             'formatDate(d, "MM-DD") == formatDate(t, "MM-DD")))'),
    "往年同期": ("历年同期前后三天，跨年按窗口内各日比较。",
             f'lets(t, {TODAY}, d, prop("Date"), if(empty(d), false, '
             '[-3, -2, -1, 0, 1, 2, 3].some(lets(x, dateAdd(t, current, "days"), '
             'year(d) < year(x) and formatDate(d, "MM-DD") == formatDate(x, "MM-DD")))))'),
}
for key in "DE":
    FORMULAS[key] = {"周期首日": ("合法月或年对应的第一天。", PERIOD_START),
                     "距今期数": ("本期 0，上期 1，筛选前区分月与年。", PERIOD_DISTANCE)}
FORMULAS["D"].update({
    "游戏名": ("只去掉标题开头的年或年月前缀，保留游戏名内部的下划线。",
            'replace(prop("Name"), "^[1-9][0-9]{3}(-(0[1-9]|1[0-2]))?_", "")'),
    "总游戏时长": ("本游戏本期小时。", hours("PlayTimeMinutes")),
    "时长占比": ("本游戏分钟除以唯一匹配的总结分钟。",
             'lets(rows, prop("SummaryRelation"), if(rows.length() != 1 or empty(prop("周期首日")) or '
             'format(prop("PlayTimeMinutes")) == "" or prop("PlayTimeMinutes") < 0, empty(), '
             'lets(r, rows.first(), total, r.prop("TotalPlayTimeMinutes"), '
             'if(total > 0 and r.prop("Type") == prop("Type") and r.prop("Period") == prop("Period"), '
             'prop("PlayTimeMinutes") / total, empty()))))'),
})
FORMULAS["E"].update({
    "总时间": ("全库本期小时。", hours("TotalPlayTimeMinutes")),
    "玩过": ("本期游玩数。", 'prop("PlayedGameNum")'), "新增": ("本期入库数。", 'prop("NewGameNum")'),
    "通关": ("本期通关数。", 'prop("CompleteGameNum")'), "全成就": ("本期全成就数。", 'prop("FullAchievementGameNum")'),
    "周期摘要": ("月度和年度的游玩时长及四项数量，未知用破折号。",
             'if(empty(prop("周期首日")), "", "游玩 " + ' + duration("TotalPlayTimeMinutes", "—") +
             ''.join(f' + " · {label} " + if(format(prop("{field}")) == "", "—", format(prop("{field}")) + " 款")'
                     for label, field in [("玩过", "PlayedGameNum"), ("新增", "NewGameNum"),
                                          ("通关", "CompleteGameNum"), ("全成就", "FullAchievementGameNum")]) + ')'),
})
FORMULAS["F"] = {
    "收藏数": ("关联游戏页数。", 'prop("关联游戏").length()'),
    "已玩数": ("Steam 看累计分钟，手工页看游玩状态或通关、全成就日期。",
            'prop("关联游戏").filter(if(format(current.prop("AppID")) == "", '
            f'["正在玩", "搁置中", "已弃坑"].includes(current.prop("状态")) or {CLEARED}, '
            'current.prop("AppID") > 0 and current.prop("AppID") == floor(current.prop("AppID")) and '
            'current.prop("TotalPlaytimeMinutes") > 0)).length()'),
    "通关数": ("按状态或通关、全成就日期判断，同页只计一次。",
            f'prop("关联游戏").filter({CLEARED}).length()'),
    "全成就数": ("当前全成就、状态为全成就或有全成就日期，满足任一项即计入，同页只计一次。",
              'prop("关联游戏").filter(current.prop("全成就") or current.prop("状态") == "全成就" '
              'or not empty(current.prop("全成就日期"))).length()'),
    "累计时长": ("先合计已知分钟再换算小时，全部未知时留空。",
             'lets(games, prop("关联游戏").filter(format(current.prop("TotalPlaytimeMinutes")) != ""), '
             'if(games.length() == 0, empty(), round(games.map(current.prop("TotalPlaytimeMinutes")).sum() / 6) / 10))'),
    "累计花费": ("本类已填价格之和，合计后保留两位小数。免费计 0，全部未知时留空。",
              'lets(games, prop("关联游戏").filter(format(current.prop("价格")) != ""), '
              'if(games.length() == 0, empty(), round(games.map(current.prop("价格")).sum(), 2)))'),
    "已评分数": ("仅统计 0～10 的个人评分，不包含单填难度的页面。",
             'prop("关联游戏").filter(format(current.prop("评分")) != "" and '
             'current.prop("评分") >= 0 and current.prop("评分") <= 10).length()'),
    "代表游戏": ("仅展示本类的个人代表作和类别精选，重合的游戏只显示一次。",
             'lets(picks, prop("类别精选"), prop("关联游戏").filter('
             'current.prop("个人标签").includes("个人代表作") or picks.includes(current)))'),
    "类别摘要": ("画廊摘要，空类别只显示提示，未知时长和花费不当作零。",
             'if('
             'prop("收藏数") == 0,'
             'style("尚未收藏这类游戏。", "gray"),'
             'lets('
             'hours, prop("累计时长"),'
             'cost, prop("累计花费"),'
             'cents, if(format(cost) == "", 0, round(cost * 100)),'
             '"🎮 收藏 " + style(format(prop("收藏数")), "b") + " 款" +'
             '"  ·  已玩 " + style(format(prop("已玩数")), "b") + " 款\\n" +'
             '"🏆 通关 " + style(format(prop("通关数")), "b") + " 款" +'
             '"  ·  全成就 " + style(format(prop("全成就数")), "yellow", "b") + " 款\\n" +'
             '"⏱ " + if('
             'format(hours) == "",'
             'style("时长未记录", "gray"),'
             'style(format(hours) + " 小时", "b")'
             ') + "\\n" +'
             '"💰 " + if('
             'format(cost) == "",'
             'style("花费未记录", "gray"),'
             '"¥" + format(floor(cents / 100)) + "." +'
             'if(cents % 100 < 10, "0", "") + format(cents % 100)'
             ')'
             ')'
             ')'),
}


def fields(key):
    """Name -> type, description, column requirement, value maintainer."""
    result = {}
    for kind, names in BASE.get(key, {}).items():
        for name in names.split():
            owner = "同步"
            if key == "A":
                owner = "同步／手填" if name == "Name" else "同步"
            result[name] = (kind, DESCRIPTIONS[key][name], "五表必建", owner)
    for name in RELATIONS.get(key, {}):
        result[name] = ("relation", "同步维护，勿手改。" + DESCRIPTIONS[key][name], "五表必建", "同步")
    for kind, names in EXTRA.get(key, {}).items():
        for name in names.split():
            required = "类别必建" if kind == "title" else "展板增补"
            owner = {"入库日期": "手填／CSV", "全成就日期": "手填／同步补空"}.get(name, "手填")
            result[name] = (kind, DESCRIPTIONS[key][name], required, owner)
    if key in "AF":
        name = "游戏类别" if key == "A" else "关联游戏"
        result[name] = ("relation", DESCRIPTIONS[key][name], "类别必建", "手选" if key == "A" else "反向联动")
    if key == "F":
        result["类别精选"] = ("relation", DESCRIPTIONS["F"]["类别精选"], "展板增补", "手选")
    for name, (description, _) in FORMULAS[key].items():
        result[name] = ("formula", description, "展板增补", "公式")
    return result


def properties(key, ids, review="简评"):
    # The F backlink is created only by A. Its formula columns follow ID verification.
    result = {}
    for name, (kind, description, _, _) in fields(key).items():
        settings = {}
        if kind == "relation":
            if name in ("游戏类别", "关联游戏"):
                continue
            target = "A" if key == "F" else RELATIONS[key][name]
            settings = {"data_source_id": ids[target], "type": "single_property", "single_property": {}}
        elif kind in ("select", "multi_select"):
            settings = {"options": [{"name": value} for value in OPTIONS.get(name, [])]}
        elif key == "A" and name == "价格":
            settings = {"format": "yuan"}
        elif kind == "formula":
            expression = FORMULAS[key][name][1]
            if key == "A" and review == "评价":
                expression = expression.replace('prop("简评")', 'prop("评价")')
            settings = {"expression": expression}
        if key == "A" and name == "简评":
            name = review
        result[name] = {kind: settings, "description": description}
    return result


def category_property(target):
    return {"relation": {"data_source_id": target, "type": "dual_property", "dual_property": {}},
            "description": DESCRIPTIONS["A"]["游戏类别"]}


def validate(key, schema, ids):
    for kind, names in BASE[key].items():
        for name in names.split():
            if schema.get(name, {}).get("type") != kind:
                raise ValueError(f"{TABLES[key][0]} 的 {name} 应为 {kind}，请核对数据源。")
    for name, target in RELATIONS.get(key, {}).items():
        prop = schema.get(name, {})
        rel = prop.get("relation", {})
        if (prop.get("type") != "relation" or rel.get("data_source_id") != ids[target]
                or rel.get("type") != "single_property"):
            raise ValueError(f"{TABLES[key][0]} 的 {name} 应单向指向{TABLES[target][0]}。")
