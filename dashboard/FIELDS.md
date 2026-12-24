# 游戏展板填表图解

[回到项目首页](../README.md) · [复制和接入](START.md) · [六表字段与公式](MANUAL.md) · [母版制作](TEMPLATE.md)

[填写范围](#哪些内容可以改) · [手工游戏](#添加手工游戏) · [日期](#三个日期怎么填) · [机器人列](#机器人标记清单) · [详情分组](#游戏详情的三个部分) · [B～F 属性图](#其他五张表的属性截图)

**第一次填写**　打开 A「游戏数据总览」，选一款游戏，在「游戏类别」里选分类，再填状态和简评。进入 F「游戏类别」就能看到关联结果。想给某一类写一句话，直接填「类别介绍」。

## 哪些内容可以改

以下说的都是**记录里的值**。保留原有的列名、类型、公式和关联方向。喜欢别的排法，可以调整图标、顺序、可见性和视图，也可以加自己的列。

| 原表 | 可以填写 | 需要保留 |
| --- | --- | --- |
| **A 游戏数据总览** | 价格、个人标签、状态、游戏类别、评分、难度、简评、长评链接、截图，以及下方的三个日期。手工游戏另填名称和平台 | 🤖 同步列、Σ 公式、Steam 游戏的标题 `Name`。Steam 游戏的「平台」留空，「显示平台」会显示 Steam |
| **B 游戏时长记录** | 只填「说明」，写下这一天玩这款游戏时发生的事 | 游戏、日期、时长、关联及公式 |
| **C 更新记录** | 没有手填项 | 整表和记录正文都交给程序，保留同步与恢复记录 |
| **D 月度年度统计** | 没有手填项 | 游戏、周期、时长、关联及公式 |
| **E 月度年度总结** | 只填「总结」，记录这个月或这一年的感想 | 周期、计数、分钟和公式。要写文字请选择「总结」，「周期摘要」会自动生成 |
| **F 游戏类别** | 新增或改名类别，填写「类别介绍」、选择「类别精选」，自定图标、封面和正文。介绍默认留空 | 「关联游戏」与 A 的「游戏类别」双向联动，请在 A 分类。F 的「代表游戏」等 Σ 列自动计算 |

> [!CAUTION]
> 给 C「更新记录」设置自动填充正文的模板，或改动记录里的代码块，可能影响中断恢复。请让同步程序管理整张表和正文。

## 添加手工游戏

1. 进入 A「游戏数据总览」，新建一页，填 `Name`，例如「我的主机游戏」。选「平台」，再按喜好写评分、笔记或通关日期。只看到「显示平台」时，展开「隐藏」找「平台」。
2. **所有 🤖 列保持空白**，尤其是 `AppID`、`TotalPlaytimeMinutes` 和 `UnrecordPlaytimeMinutes`。数字 0 也算填了值。若用默认模板，检查这几列和月年关联是否被预填。
3. 在「游戏类别」选一个分类，在类别专题里就能找到它。手工页和草稿不计入 Steam 游戏数、近期活动、每日明细和月年统计，手填的日期也不影响 Steam 总结。

将来在 Steam 购买同名游戏，同步会按 `AppID` 单独建档，保留这张手工页。**不要清空原有 Steam 页的 `AppID` 来切换平台。** 出现 `GAME_IDENTITY` 时先[核对原页](../RECOVERY.md#核对游戏总表身份)。

## 三个日期怎么填

在 A 里把这三列放在一起。图标帮助区分写入方式，**只换属性图标，不把符号写进列名**。三个日期都用单日，关闭时刻和结束日期。留空表示未知。

| 建议图标和原列名 | 谁来填 | Steam 游戏在 E 中的对应统计 |
| --- | --- | --- |
| 📅 入库日期 | 手填，也可以单独用 [CSV 导入工具](../TOOLS.md#从-csv-导入入库日期)。同名匹配可能改写原日期，先核对文件和游戏名 | 新增，依赖 `BuyYear`、`BuyMonth` |
| 🏁 通关日期 | 自己认定通关的那一天。把「状态」选成「已通关」或「全成就」不会写入日期 | 通关，依赖 `CompleteYear`、`CompleteMonth` |
| 🏆 全成就日期 | 可手填、校正。完整同步在成就全部达成、解锁时间可信且本列为空时，尝试填入最后解锁的北京时间日期。已有值保留，清空后可能再补 | 全成就，依赖 `FullAchievementYear`、`FullAchievementMonth` |

**举例**　5 月通关、6 月才拿齐成就，分别填两个日期。E 在 5 月算通关，在 6 月算全成就，即便某个月没有游玩记录。只填全成就日期不会增加 E 的通关数。F 的分类通关数还会参考状态和全成就日期。

**什么时候自动补日期**　初始化或新一天完整同步时，没有新时长的老游戏也会检查。同日刷新不会重新向 Steam 拉取成就。没有成就、尚未集齐或解锁时间不可靠时，日期仍会留空。手工游戏请自己填。

**想保留第一次达成的日期**　Steam 提供当前列表。DLC 增加成就后重新集齐，最后解锁时间可能已经变了。如果记得第一次的日期，直接填上即可。公式「全成就」反映当前进度，历史日期仍保留。

**什么时候能在报告里看到**　先等 A 的年月公式刷新，下一次正常同步会重算 E 的历史月份和年份。游玩款数和总时长仍按 D 统计。[统计没变化时怎么查](../RECOVERY.md#全成就日期补录) · [六个年月公式](../NOTION.md#可选的日期统计)

## 机器人标记清单

A 表给下列 **14 列**选机器人图标。按下方顺序对照「在表格中显示」的截图，从 `MonthSummaryRelation` 开始，最后一项是 `IconImageUrl`。

| 顺序 | 同步维护的属性 |
| --- | --- |
| 01–02 | `MonthSummaryRelation`、`AppID` |
| 03–06 | `TotalPlaytimeMinutes`、`RecentPlayedTimeMinutes`、`RecentPlayed`、`UnrecordPlaytimeMinutes` |
| 07–08 | `TotalAchievement`、`AchievedAchievement` |
| 09–11 | `PlayedYear`、`PlayedMonth`、`YearSummaryRelation` |
| 12–14 | `StoreUrl`、`HeaderImageUrl`、`IconImageUrl` |

- **标题例外**　`Name` 保留 Aa。Steam 游戏的名称会随同步更新，手工游戏的名称可以自己写。建议在属性说明里写「Steam 名称随同步更新，手工游戏可填写」。Steam 游戏按 `AppID` 识别。
- **公式例外**　所有 Σ 保留公式图标，包括上面的六个英文年月公式。它们为统计提供数据，不能删掉或改成手填数字。
- **其他表**　B～F 保留原生类型图标即可。按页首表格填写，不能只看字段是不是中文。图标和分组只作提示，不会阻止编辑。

<details>
<summary>图 1　A 表的完整列顺序和 14 个机器人图标</summary>

打开表格设置里的「属性可见性」，纵向核对列名和图标。图中三个日期都是日历，「通关日期」在「已评价」下方。可以按上表另换旗帜和奖杯，便于区分。点击图片可看原图。

<a href="images/game-fields.png"><img src="images/game-fields.png" width="380" alt="A 表属性列表，六个年月公式之后是 14 个机器人字段"></a>

</details>

## 游戏详情的三个部分

「在表格中显示」控制当前视图的列。要调整点开游戏后看到的属性，在 **A 原库 → 自定义布局 → 属性组 → 添加部分** 中建立「基础」「隐藏」「程序控制」，拖动属性排序，预览后应用到所有页面。布局对整张表生效。模板正文里的关联视图需要单独设置。[Notion 详情布局说明](https://www.notion.com/help/layouts)

建议按下表排。A 共 48 列，标题 `Name` 在页首，其余 47 列各放一次。想经常记录主机游戏，也可以把「平台」移到「基础」。

| 部分 | 从上到下的属性顺序 |
| --- | --- |
| 基础（17） | 价格、累计时长标签、近期时长标签、个人标签、状态、游戏类别、成就数量、成就标签、入库日期、通关日期、全成就日期、显示平台、评分、难度、简评、长评链接、截图 |
| 隐藏（10） | 已评价、平台、成就完成百分比、最近游戏时长、全成就、最近在玩、未记录时长、近半年活跃月数、游戏时长、随机数 |
| 程序控制（20） | BuyYear、BuyMonth、CompleteYear、CompleteMonth、FullAchievementYear、FullAchievementMonth、AppID、RecentPlayed、RecentPlayedTimeMinutes、TotalPlaytimeMinutes、UnrecordPlaytimeMinutes、TotalAchievement、AchievedAchievement、YearSummaryRelation、MonthSummaryRelation、PlayedYear、PlayedMonth、StoreUrl、IconImageUrl、HeaderImageUrl |

「隐藏」只是部分名称。检查右侧眼睛的可见性，或把不常看的属性移到详情面板。置顶或单独展示的属性可能已移出属性组。

<details>
<summary>图 2　游戏详情模板中的属性组</summary>

图中「隐藏」有 9 个折叠项，「程序控制」有 20 个。长图拼接处重复出现的「平台」只需放一次。

<a href="images/game-sections.png"><img src="images/game-sections.png" width="380" alt="带时长统计模板中的基础、隐藏、程序控制三个部分"></a>

</details>

## 其他五张表的属性截图

展开对应的表，按「属性可见性」列表从上往下核对。列名被截断时查[六表字段字典](MANUAL.md#3-六表字段字典)。

<details>
<summary>B 游戏时长记录 · 只填「说明」</summary>

<a href="images/playtime-fields.png"><img src="images/playtime-fields.png" width="380" alt="B 的说明位于新增游戏时间下方"></a>

</details>

<details>
<summary>C 更新记录 · 无需手填，保留记录和正文</summary>

<a href="images/log-fields.png"><img src="images/log-fields.png" width="380" alt="C 的记录编号、时间、模式、状态和同步计数"></a>

列表末行完整列名为 `SkippedExtraNotionGameNum`。

</details>

<details>
<summary>D 月度年度统计 · 无需手填，保留统计和关联</summary>

<a href="images/period-fields.png"><img src="images/period-fields.png" width="380" alt="D 的统计周期、时长、游戏关联和程序标识"></a>

</details>

<details>
<summary>E 月度年度总结 · 只填「总结」</summary>

<a href="images/summary-fields.png"><img src="images/summary-fields.png" width="380" alt="E 的总结位于周期摘要下方"></a>

</details>

<details>
<summary>F 游戏类别 · 可以编辑前三项，最后一项由 A 联动</summary>

<a href="images/category-fields.png"><img src="images/category-fields.png" width="380" alt="F 的类别名、类别介绍和类别精选在上方，关联游戏在最下方"></a>

</details>
