# 在 Notion 中手动建表

[返回项目首页](README.md) · [查看部署进度](cloudflare/README.md#第一次部署) · [已有表，直接检查访问权限](#创建同步用的连接)

> **当前版本需要手动建表。** 自动建表还在规划中。下面从自己的空白页面开始，全程在浏览器里操作。已有用户请保留原表、原数据源 ID 和历史记录，只核对缺少的列和访问权限。

第一次用 Notion，建议在电脑浏览器中同时开着本页、自己的 GitHub 仓库和 [Notion](https://www.notion.com/)。点 **Get Notion free（免费使用 Notion）** 或 **Log in（登录）**，按提示用邮箱完成验证。首次注册时选择个人使用，进入自己管理的工作区。创建连接需要[工作区所有者权限](https://developers.notion.com/guides/connections-and-tokens/internal-connections)。

## 先选要看的内容

| 想看什么 | 要建的表 | 下面怎么做 |
| --- | --- | --- |
| 每天玩了多久，还想看每月、每年的统计和总结（推荐） | 五张表 | 按顺序做完 A 到 E，日期公式按需添加 |
| 只看游戏库、每日时长和同步结果 | 三张表 | 做 A、B、C，跳过标有「五表」的行和 D、E |

两种方式都能配合 Cloudflare 收到微信日报。第一次就想统计月度和年度时长，建议直接建五张表。首次保存同步计划后，Steam 账号和数据源组合会参与校验。后加统计表属于配置迁移，直接改 ID 会触发保护。请保留原表并[核对配置](RECOVERY.md#存储与判定)。

## 先把所有空表建好

1. 在 Notion 左侧 **Private（私人）** 旁点 **＋**，新建一个空白页面，命名为「我的 Steam」。确认右上角 **Share（分享）** 中只有自己需要的访问权限。后续无需发布到网页。
2. 在「我的 Steam」中输入 `/page` 创建一个子页面，在新页面的 **Get started with（开始使用）→ ••• → Table（表格）** 下新建空数据库。也可以在「我的 Steam」正文空白行输入 `/database`，选 **Database – Full page（数据库 · 整页）**，再选 **New database（新建数据库）** 或 **Empty database（空数据库）**。能点列名设置类型、能将每一行作为页面打开，就建对了。普通的 **Simple table（简单表格）** 没有这些功能。
3. 第一张数据库命名为「游戏总表」。点上方路径回到「我的 Steam」，再重复上一步，依次新建「时长记录」「更新记录」「月度年度统计」「月度年度总结」。三表方案只建前三张。每次选新建空库，**不要点现有表上方的「＋ 新视图」**。五个视图可能指向同一份数据。
4. 分别检查新表，移除不需要的示例记录。底部灰色的 **＋ New（新建）** 是按钮，可以保留。首次初始化时，B、C 和已配置的 D、E 必须为空，A 不能已有 Steam 游戏页。新版允许 A 中已经有[手工游戏或草稿](#a-游戏总表)。已有用户切勿清空旧表。
5. 现在先不要运行 GitHub。下面逐表设置列。数据库标题可以自定，建议先用上面的中文名方便选择关联目标。**列名必须照抄**，注意英文大小写和前后空格。

相关界面见 [新建数据库](https://www.notion.com/help/create-a-database) 和 [属性类型](https://www.notion.com/help/database-properties)。

### 每一列怎么加

- **第一列**自带 `Aa` 图标，是 **Title（标题）**。点列名 → **Rename（重命名）**，按表格第一行改成 `Name`、`Index` 或 `Period`。每张表只需一个标题列。另加的「文本」列无法替代它。
- **其他列**点最右侧的 **＋（添加属性 / Add property）**，选择类型，粘贴下表第一栏的英文名称，回车确认。表格很宽时向右滚动。已有同名列就检查类型，点列名 → **Edit property（编辑属性）→ Change type（更改类型）** 可以改正类型。请在新表为空时修改，注意不要多建出带数字后缀的同名列。
- **数字 Number** 保持普通数字，时长列统一用分钟。**文本 Text** 是普通文本。**网址 URL** 用于链接。**日期 Date** 选择日期属性，「创建时间」和「最后编辑时间」由 Notion 维护，不能用来填写同步日期。
- **单选 Select** 点列名 → **Edit property（编辑属性）** → **Options（选项）** → **＋**，逐个添加列出的英文选项，不要把逗号一起复制。年月和多选标签可以留空，由有权限的同步连接按需添加。**Status（状态）** 和 **Select（单选）** 是两种属性。
- **关联 Relation** 选 **Relation（关联）** → 搜索下表指定的目标数据库，核对它位于「我的 Steam」下 → 保留 **No limit（无限制）** → 关闭 **Show on …（在对方表中显示）** 或双向关联 → **Add relation（添加关联）**。最后确认本列的英文名。例如在「时长记录」里添加 `GameLogRelation` 时，搜索并选中「游戏总表」，最后把 Notion 自动生成的列名改成 `GameLogRelation`。多张表中同名的列都要分别建。参见 [Notion 关联说明](https://www.notion.com/help/relations-and-rollups)。

## A 游戏总表

每行对应一款游戏。三表用户可跳过最后四列。**旧用户先[升级并确认新版运行成功](README.md#升级与部署)，再添加手工游戏。**

| 列名 | 类型 | 作用或关联目标 |
| --- | --- | --- |
| `Name` | 标题 | 把默认第一列改成这个名字 |
| `AppID` | 数字 | Steam 游戏编号，唯一正整数。手工游戏留空 |
| `TotalPlaytimeMinutes` | 数字 | Steam 累计分钟 |
| `UnrecordPlaytimeMinutes` | 数字 | 无法分配到具体日期的历史分钟 |
| `RecentPlayed` | 数字 | 近期列表中有这款游戏时为 1，否则为 0 |
| `RecentPlayedTimeMinutes` | 数字 | 近期两周的分钟数，可为空 |
| `TotalAchievement` | 数字 | 总成就数 |
| `AchievedAchievement` | 数字 | 已达成数 |
| `StoreUrl` | 网址 | 商店链接 |
| `HeaderImageUrl` | 网址 | 封面地址 |
| `IconImageUrl` | 网址 | 图标地址 |
| `MonthSummaryRelation` | 关联 | 五表 · 选「月度年度总结」，可关联多个月 |
| `YearSummaryRelation` | 关联 | 五表 · 也选「月度年度总结」，单独再建一列 |
| `PlayedYear` | 多选 Multi-select | 五表 · 如 `2026` |
| `PlayedMonth` | 多选 Multi-select | 五表 · 如 `2026-06` |

**手工游戏**可以只填名称，或另填平台、评分、难度、标签、日期和正文。保留上表列名与类型，Steam 维护的数字和关联留空，尤其不要给两项分钟设置默认值 0。手工日期不计入 Steam 月年总结。同名 Steam 游戏会有自己的页面。发现原有 Steam 页缺失编号时，请按[原页核对步骤](RECOVERY.md#核对游戏总表身份)处理。

## B 时长记录

有新增分钟的游戏才会产生明细。想看某天玩了多久，看 `Date` 和 `DeltaMinutes`。

| 列名 | 类型 | 作用或关联目标 |
| --- | --- | --- |
| `Name` | 标题 | 修改第一列 |
| `AppID` | 数字 | 游戏编号 |
| `Date` | 日期 | 时长归属日 |
| `TotalPlaytimeMinutes` | 数字 | 当次快照的累计分钟，和 A 表同名 |
| `DeltaMinutes` | 数字 | 相对上一次快照增加的分钟 |
| `GameLogRelation` | 关联 | 选「游戏总表」 |
| `PeriodRelation` | 关联 | 五表 · 选「月度年度统计」，同一行要放月、年两条关联 |

## C 更新记录

这张表决定是否初始化、如何恢复中断、微信显示哪次结果。**即使只用三张表，也要建齐这 12 列。**

| 列名 | 类型 | 作用或选项 |
| --- | --- | --- |
| `Index` | 标题 | 修改第一列。编号以文字保存 |
| `DateTime` | 日期 | 程序写入北京时间，包含时分秒 |
| `Mode` | 单选 | `Initial`、`Daily`、`SameDayRepeat` |
| `Status` | **单选 Select** | `Running`、`Success`。旧表已有的 `CompletedWithErrors` 可以保留 |
| `SteamGameNum` | 数字 | 本次从 Steam 合并得到的游戏数 |
| `NotionGameNum` | 数字 | 本次写入前 A 表的 Steam 游戏页数，不含手工页和草稿 |
| `CreatedGameNum` | 数字 | 新建的游戏数 |
| `UpdatedGameNum` | 数字 | 更新的游戏数 |
| `UnchangedGameNum` | 数字 | 无需改动的游戏数 |
| `CreatedPlaytimeRecordNum` | 数字 | 新增的每日时长记录数，微信中「新增」的含义 |
| `SkippedExtraNotionGameNum` | 数字 | A 表中有有效 AppID、本次 Steam 列表未返回的游戏数 |
| `ErrorNum` | 数字 | 0 表示没有已记录的异常。大于 0 时结合 `Status` 判断处理方式 |

`Success` 且有异常表示已经记账，请检查统计或近期活动。`Running` 且有异常表示需要[人工检查](RECOVERY.md#需要人工核对的情况)。无需添加新的单选选项。

**请保持更新记录私密。** 同步计划和创建进度在页面正文的代码块里，无需手动创建列。请勿给这张表套用自动添加正文的模板，也不要手动修改其代码块。同步连接需要读取、插入和更新内容的权限，Worker 的日报连接仍然只需读取本表。

三表用户可以直接去[创建同步用的连接](#创建同步用的连接)。

## D 月度年度统计

一款有游玩记录的游戏在每个月、每年各有一条统计。时长记录的 `PeriodRelation` 指向这里。

| 列名 | 类型 | 作用或关联目标 |
| --- | --- | --- |
| `Name` | 标题 | 修改第一列 |
| `PeriodID` | 文本 Text | 月份或年份加游戏编号，例如 `2026-06_12345` |
| `Period` | 单选 | 如 `2026`、`2026-06` |
| `Type` | 单选 | `Year`、`Month` |
| `Year` | 单选 | 如 `2026` |
| `Month` | 单选 | `1` 到 `12`，年度记录留空 |
| `AppID` | 数字 | 游戏编号 |
| `PlayTimeMinutes` | 数字 | 本游戏在该段时间的分钟数 |
| `GameLogRelation` | 关联 | 选「游戏总表」 |
| `SummaryRelation` | 关联 | 选「月度年度总结」 |

## E 月度年度总结

这里每行代表整个月或整年，把所有游戏汇总在一起。

| 列名 | 类型 | 作用或选项 |
| --- | --- | --- |
| `Period` | 标题 | 修改第一列。D 表的同名列用单选 |
| `Type` | 单选 | `Year`、`Month` |
| `NewGameNum` | 数字 | 入库游戏数，需要下方的日期和公式 |
| `CompleteGameNum` | 数字 | 通关游戏数，需要下方的日期和公式 |
| `FullAchievementGameNum` | 数字 | 全成就游戏数，需要下方的日期和公式 |
| `PlayedGameNum` | 数字 | 有时长统计的游戏数 |
| `TotalPlayTimeMinutes` | 数字 | 所有游戏在该段时间的总分钟 |

> **写入前重点核对**　游戏总表和时长记录用 `TotalPlaytimeMinutes`，统计用 `PlayTimeMinutes`，总结用 `TotalPlayTimeMinutes`。最后两个名字中的 `Time` 以大写 T 开头。五表依次有 15、7、12、10、7 列，三表依次有 11、6、12 列。这里不计可选列和自己添加的笔记。

## 创建同步用的连接

连接相当于给同步程序单独发一把钥匙。需要指定**能做什么**和**能打开哪些表**。这里先给 GitHub 创建读写连接，等部署 Worker 时再建另一把只读钥匙。

如果之前已建好有读写权限的连接，直接核对第 4、5 项即可。

1. 打开 [Notion 开发者门户](https://app.notion.com/developers/connections)，核对左上角是「我的 Steam」所在工作区。有多个工作区时先切换，创建后无法直接迁移。若没有创建权限，用自己能管理的个人工作区，或联系工作区所有者。
2. 在 **Developer connections（开发者连接）→ New connection（新建连接）**，名字填 `Steam 同步写入`，**Authentication method（身份验证方式）** 选 **API token（API 令牌）**，点 **Create connection（创建连接）**。旧版界面可从 [My integrations（我的集成）](https://www.notion.so/my-integrations) 进入，选 **New integration（新建集成）** 和 **Internal（内部）**。
3. 在 **Configuration（配置）→ Capabilities（权限）** 勾选 **Read content（读取内容）**、**Insert content（插入内容）**、**Update content（更新内容）**，保存。无需获取用户信息或评论。复制 **API token** 或 **Internal Integration Secret（内部集成密钥）**，立即按[添加仓库密钥](cloudflare/README.md#添加仓库密钥)的方法保存为 `NOTION_API_KEY`，只粘贴值本身。
4. 在连接的 **Content access（内容访问）→ Edit access（编辑访问权限）** 中勾选自己刚建的全部数据库，保存。若从 Notion 操作，逐张打开**原数据库**右上角 **••• → Connections（连接）→ ＋ Add connection（添加连接）**，搜索 `Steam 同步写入`，确认授权。两种入口任选其一。关联涉及的两端都要授权。
5. 回到 **Content access** 核对所有目标表都能访问。找不到表时先检查工作区、当前账号的权限和数据库的上级页面。不要把整个工作区或其他私人页面分享出去。

[Notion 内部连接与页面授权](https://developers.notion.com/guides/connections-and-tokens/internal-connections) · [权限说明](https://developers.notion.com/reference/capabilities)

## 复制数据源 ID

每个数据库都有自己的数据源，程序用它的编号确定读写哪张表。下面的动作在每张表各做一次。

1. 打开「我的 Steam」下的「游戏总表」，点表格右上方的**滑杆图标**打开数据库设置，在里面找 **Manage data sources（管理数据源）**。
2. 点对应数据源**那一行**旁边的 **•••** → **Copy data source ID（复制数据源 ID）**。找不到时先把表作为整页打开，确认点的是表格的设置。可对照 [Notion 官方截图](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03) 搜索 `Copy data source ID`，或查看[数据源管理入口](https://www.notion.com/help/data-sources-and-linked-databases)。
3. 打开自己 GitHub 仓库的 **Settings → Secrets and variables → Actions → Secrets → New repository secret**。**Name** 填下表右栏，**Secret** 粘贴刚才的 ID，点 **Add secret**。回到 Notion，换下一张表重复。不要从浏览器地址栏截取一段，也不要点页面「复制链接」，数据库 ID、视图 ID、页面 ID 可能看起来一样长。
4. 「更新记录」的 ID 在 Cloudflare 也要用一次，到时可回到这张表重新复制。GitHub 保存后只能看到密钥名，值不可回看。

| 复制 ID 的数据库 | GitHub 仓库密钥名 |
| --- | --- |
| A 游戏总表 | `NOTION_GAME_DATA_SOURCE_ID` |
| B 时长记录 | `NOTION_PLAYTIME_DATA_SOURCE_ID` |
| C 更新记录 | `NOTION_SYNC_LOG_DATA_SOURCE_ID` |
| D 月度年度统计（五表） | `NOTION_PERIOD_DATA_SOURCE_ID` |
| E 月度年度总结（五表） | `NOTION_SUMMARY_DATA_SOURCE_ID` |

**完成后回到[部署指南，核对密钥并首次运行](cloudflare/README.md#首次手动同步)**。新建的表现在都应该是空的，初次运行成功后先查看「游戏总表」和「更新记录」。

## 可选的日期统计

想统计每月及每年新入库、通关、全成就的游戏数，可以在**游戏总表**多加三列 **日期（Date）**，命名为 `入库日期`、`通关日期`、`全成就日期`。在游戏行中手动填写实际日期，没发生的留空。Steam 同步的成就数量不包含这些日期。

再按下表增加六列 **公式（Formula）**，点列名 → **Edit formula（编辑公式）**，逐行粘贴对应的表达式并保存。下面六条都在游戏总表设置，三个日期列需事先建好。已有公式输出年份 `YYYY` 和年月 `YYYY-MM` 或 `YYYYMM` 的用户可保留原设置。

| 公式列名 | 公式内容 |
| --- | --- |
| `BuyYear` | `if(empty(prop("入库日期")), "", formatDate(prop("入库日期"), "YYYY"))` |
| `BuyMonth` | `if(empty(prop("入库日期")), "", formatDate(prop("入库日期"), "YYYY-MM"))` |
| `CompleteYear` | `if(empty(prop("通关日期")), "", formatDate(prop("通关日期"), "YYYY"))` |
| `CompleteMonth` | `if(empty(prop("通关日期")), "", formatDate(prop("通关日期"), "YYYY-MM"))` |
| `FullAchievementYear` | `if(empty(prop("全成就日期")), "", formatDate(prop("全成就日期"), "YYYY"))` |
| `FullAchievementMonth` | `if(empty(prop("全成就日期")), "", formatDate(prop("全成就日期"), "YYYY-MM"))` |

例如把「通关日期」设为 2026 年 6 月 4 日，`CompleteYear` 应显示 `2026`，`CompleteMonth` 应显示 `2026-06`。下次同步重算总结时会使用这些值。没有设置公式或没有填写日期的项目不会计入对应数量，游玩时长和玩过的游戏数仍可统计。

## 可选的显示设置

- **看小时数**　在时长记录表新增名为「本次小时」的公式列，填 `round(prop("DeltaMinutes") / 60 * 10) / 10`。保留原有的数字列。更多写法见 [Notion 公式语法](https://www.notion.com/help/formula-syntax)。
- **看封面**　在游戏总表视图名称旁点 **＋ → Gallery（画廊）**，把 **Layout（布局）→ Card preview（卡片预览）** 设为 **Page cover（页面封面）**。这种情况下同一张表切换多个视图很方便。
- **看最新记录**　更新记录表用 `DateTime` 降序，时长记录表用 `Date` 降序。`Index` 是标题，按文字排序时「9」可能排在「10」前面。
- **写自己的评价**　可另加「评分」「笔记」等列。暂时不想看的程序列可以在视图中隐藏。请保留列名、类型和关联，尤其不要手改正在处理的同步计划。
