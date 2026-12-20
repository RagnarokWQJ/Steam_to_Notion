# Steam → Notion 游戏时长记录

每天自动把 Steam 游戏库、游玩时长和成就更新到自己的 Notion。可以按天看明细，按月、按年看各款游戏的时长和总计。早上打开微信，就能知道同步结果和新增了几条记录。

**[第一次使用？从这里开始部署 →](cloudflare/README.md#第一次部署)**

只需要电脑浏览器、邮箱、自己的 Steam 账号和微信。GitHub、Notion、Cloudflare、Server酱都可以跟着步骤注册。无需安装编程软件、使用命令行或让电脑整夜开机。**当前版本需要在 Notion [手动建表](NOTION.md)**，这一步最花时间，指南列出了每一列的名称、类型和关联目标。

| 你现在想做什么 | 从这里开始 |
| --- | --- |
| 第一次使用，还没有自己的仓库 | [注册 GitHub，点 Fork 创建自己的副本](cloudflare/README.md#创建并配置自己的-fork) |
| 已经有副本，准备 Notion | [手动建表和授权](NOTION.md) → [首次手动同步](cloudflare/README.md#首次手动同步) |
| 已能手动同步，想每天自动运行并收微信 | [创建 Cloudflare Worker](cloudflare/README.md#登录-cloudflare) → [配置日报](cloudflare/README.md#启用微信日报与自动补跑) → [定时与验收](cloudflare/README.md#设置或修改自己的触发时间) |
| 已经用了一段时间，想跟上新版 | [老用户升级和切换定时来源](#升级与部署) |
| 想同时收藏主机游戏或其他平台的游戏 | [在游戏总表添加手工游戏](#在游戏总表添加手工游戏) |
| 微信没来、收到异常消息或想手动补跑 | [排查配置和通知](cloudflare/README.md#常见问题与维护) · [安全补跑与中断恢复](RECOVERY.md#出错后怎么处理) |
| 只想用 GitHub 原生定时 | [备用方案](github-schedule/README.md)，需要手动切换，没有微信日报 |

> **旧 Fork 升级前请注意**　新版取消了 GitHub 自带的每日定时和每周保活。只依赖旧定时的用户合并新版后会停止自动同步。**请让 Steam to Notion Sync 工作流保持启用**，Cloudflare 和手动同步都通过它运行。

## 开始前先了解

- **默认分工**　Cloudflare 每天发起一次请求，GitHub Actions 运行同步程序并写入 Notion。Worker 默认等待 10 分钟再核对结果，符合条件时申请一次补跑，最后通过 Server酱 Turbo 向微信推送一条消息。收到「已受理补跑」后请自行查看结果。定时器和通知在同一个 Worker 中，没收到消息也应检查。
- **第一次同步只建立起点**　先导入游戏和累计时长，以前每天玩了多久无法从总时长倒推。等下一天有新增分钟，才会生成每日明细和相应的月年时长统计。微信的「新增」指时长记录条数。
- **选一个平时不玩游戏的时间**　项目统一用北京时间。每天首次采样的新增分钟记到前一天，适合设在睡觉期间。具体时间由你设置。详见[日期与时长规则](#同步规则)。
- **隐私**　Fork 会复制仓库代码和[提交历史](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-repository-from-a-template)，每个人仍需配置自己的空表和[仓库密钥](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)。公开仓库的 [Actions 运行日志](https://docs.github.com/en/actions/how-tos/monitor-workflows/use-workflow-run-logs)仍会显示运行时间、计划编号、计数、异常周期和操作序号。新版日常同步省略具体游戏名、AppID、个人时长和接口原文。旧日志和本地维护工具的输出可能含明细。Worker 公开状态页显示仓库和运行摘要。Notion 更新记录正文含游戏明细，明文和压缩计划都未加密。请先确认可接受这些可见范围，密钥只保存在自己的 GitHub Secrets 和 Cloudflare 密钥中。

## 游戏库规模与容量限制

> **大游戏库请在部署前看这里。** 同步计划必须放进一次 [Notion 创建页面请求](https://developers.notion.com/reference/request-limits)，程序上限为 **500 KB（500,000 字节）**。初始化通常要保存整个游戏库。项目离线模拟中，3,000 款可用明文，5,000 和 6,000 款可自动压缩，8,000 款压缩后仍超限。**目前不支持分批初始化。**

默认可以在 Notion「更新记录」页面正文直接查看日期、游戏名、时长和成就。明文超限时程序自动压缩，无需设置。压缩后仍超限时，程序在创建本次计划和修改游戏数据之前停止，在 Actions 日志中报告原因和请求大小。

下表为模拟初始化时的**完整请求体**，1 KB = 1,000 字节。压缩列用于对照，明文能放下时直接使用明文。

| 游戏数量 | 明文请求大小 | 压缩请求大小 | 自动存储方式 | 本组样本能否保存 |
| ---: | ---: | ---: | --- | --- |
| 100 | 14.5 KB | 9.4 KB | 明文 | ✅ |
| 1,000 | 128.6 KB | 81.8 KB | 明文 | ✅ |
| 3,000 | 382.5 KB | 239.0 KB | 明文 | ✅ |
| 5,000 | 636.7 KB | 397.0 KB | 自动压缩 | ✅ |
| 6,000 | 763.5 KB | 475.8 KB | 自动压缩 | ✅ |
| 8,000 | 1,017.3 KB | 633.2 KB | 停止写入 | ❌ |

**没有固定的游戏数量上限。** 名称长度和语言、图片网址、成就信息及压缩率都会影响容量。另一组 3,000 款多语言游戏含带参数的封面网址，明文约 769.2 KB，需要压缩到 345.2 KB 才能保存。表中结果仅供估算，实际以日志为准。

**日常更新只保存发生变化的游戏和必要的恢复信息。** 日常模拟中，更新 100 款已有游戏的时长只需 18.5 KB。初始化成功后，即使游戏库继续扩大，只要单次变动能装进一个请求，就能继续同步。详见[测量方法和完整结果](RECOVERY.md#容量实测)。

## 升级与部署

**本次可靠性更新需要同步仓库，并把新版 [worker.js](cloudflare/worker.js) 部署到原 Worker。** 用户已有的 V2 明文、压缩计划和无正文历史记录可继续使用。无需新增字段、密钥、依赖或定时器。**保留现有 Notion 表、数据源 ID、仓库密钥和全部更新记录，跳过手动建表和初始化。** 先等本轮同步、检查和可能的补跑结束。若有未结束的 `Running`，先[确认原因](RECOVERY.md#出错后怎么处理)。旧版因错误反复中断时，可以保留现场，用完整新版接续。新计划含独立进度块，完成前请勿回退到旧程序。

1. 在自己的 GitHub 仓库进入 **Code（代码）→ main → Sync fork（同步 Fork）→ Update branch（更新分支）**。确认合并的是完整新版。出现冲突时先保留原修改，见[同步上游更新](cloudflare/README.md#同步上游更新)。
2. 打开 **Actions → Steam to Notion Sync**，确保工作流已启用。默认的[工作流文件](.github/workflows/steam-to-notion.yml)仅保留 `workflow_dispatch`，允许网页和 Worker 调用。不必配置保活。旧变量 `DISABLE_GITHUB_SCHEDULE` 对新版无效。
3. 已经在用 Cloudflare 的用户，按[替换并部署](cloudflare/README.md#替换示例代码并发布)更新**原来的**生产 Worker，保留变量、密钥和单条 Cron。同步 Fork 不会同步 Cloudflare 上线版本。
4. 如果以前只依赖 GitHub 定时，选择[接入 Cloudflare 和微信](cloudflare/README.md#登录-cloudflare)或[手动启用备用定时](github-schedule/README.md)。保持一个定时来源，下一次运行后按[验收清单](cloudflare/README.md#确认第一次自动同步)确认。
5. 等下一次正常定时，核对 Actions 运行的提交包含本次更新，原有待恢复计划先完成，再检查当日记录、明细与微信。确认 `Success` 且 `ErrorNum = 0` 后再添加手工游戏。旧版程序会因空 AppID 停止。

## 在游戏总表添加手工游戏

直接在 [A 游戏总表](NOTION.md#a-游戏总表)新建一页，填名称即可，草稿也可以暂时没有标题。平台、个人标签、评分、难度、日期和笔记均可自定，三表和五表用户都无需加列。**请将 `AppID`、`TotalPlaytimeMinutes`、`UnrecordPlaytimeMinutes` 和月年总结关联留空，数字格不要填 0。** 若使用默认模板，请检查它有没有自动填入这些值。

- 同步按唯一的正整数 `AppID` 匹配 Steam 游戏。以后在 Steam 买了同名游戏，程序会单独建立或更新 Steam 页，保留手工页。平台和名称不参与身份判断。
- 手工页不进入 Steam 同步计划、游戏计数、近期清理、每日明细和月年统计。手填的入库、通关和全成就日期也不会算进 Steam 总结。
- 不要通过清空原有 Steam 页的 `AppID` 来转换平台。系统发现身份冲突时会停止，日志里的 `GAME_IDENTITY` 和 `page_end` 可帮助[定位原页](RECOVERY.md#核对游戏总表身份)。公开运行日志可能显示冲突页 ID 的末 8 位。

## 同步规则

### 哪一天记多少分钟

| 「更新记录」中的模式 | 什么时候出现 | 会看到什么 |
| --- | --- | --- |
| `Initial` 初始化 | 游戏总表没有 Steam 页，更新记录、时长记录及已配置的统计、总结表都确认为空 | 建立累计分钟和成就基准。已有总时长进入 `UnrecordPlaytimeMinutes`，不生成历史每日记录 |
| `Daily` 每日同步 | 初始化后，北京时间进入新的一天 | 以 Steam 累计时长减上一次基准，正增量按游戏写入前一天 |
| `SameDayRepeat` 同日刷新 | 同一天已经完成初始化或每日同步 | 刷新游戏资料、图片和近期游玩，重算总结。保留已有累计和成就基准，当天新增留待下一天 |

例如周二清晨某款游戏的累计分钟从 480 变成 600，周一记 120 分钟。周二下午又玩了 30 分钟，手动刷新不会重复记周一。若之后没有再玩，周三清晨会给周二记 30 分钟。

- 如果首次快照拖到白天，当天上午玩的分钟可能被算到昨天。整天没采到数据时，多日差额会合在下次快照的前一天。月末和年末也按此规则归属。
- `Daily` 首次发现游戏，累计 0 分钟只建档，1～480 分钟计入时长，超过 480 分钟按历史未记录时长处理。这个门槛只针对刚发现的游戏，避免把家庭库里的旧时长全部算到一天。已有游戏一天多玩 8 小时也会正常记录。
- 同日刷新发现新游戏，最多 480 分钟先用 0 建立基准，超过 480 分钟则把当前累计记为历史未记录。例如下午首次见到 930 分钟，次日变成 937 分钟，只记 7 分钟。发现累计回退时会停下核查。
- 旧版同日刷新可能留下累计和未记录分钟都为空的游戏。程序先按 AppID 查时长记录，确认没有历史才按新游戏规则处理。有历史却缺少累计基准时请先核对原数据。
- 例行换密钥不影响同步。若出现 `SCOPE_MISMATCH`，核对 Steam ID 和原来的各个数据源 ID。换库、增减统计表都可能改变校验结果，请先看[配置核对](RECOVERY.md#存储与判定)。

### 在哪里查看结果

| Notion 表 | 用法 |
| --- | --- |
| 游戏总表 | 按 `AppID` 区分游戏。可看累计分钟、成就、近期活动和商店链接。可另外加评分、笔记和[画廊视图](NOTION.md#可选的显示设置) |
| 时长记录 | 按 `Date` 筛选某天，对 `DeltaMinutes` 求和。`TotalPlaytimeMinutes` 是当时的累计值，不能跨天相加 |
| 更新记录 | 按 `DateTime` 倒序查看。`Success` 且 `ErrorNum` 为 0 表示本次完成。`Running` 时先查 GitHub 任务状态 |
| 月度年度统计 | 每款游戏按月和年各汇总。`PeriodID` 为 `YYYY-MM_AppID` 或 `YYYY_AppID` |
| 月度年度总结 | 按月和年看全部游戏的游玩数量与总分钟。入库、通关和全成就数量还需[手动填日期并建立公式](NOTION.md#可选的日期统计) |

**看到 GitHub 绿色对勾，还要看 `ErrorNum`。** `Success` 且大于 0 表示核心记账已完成，近期数据或部分统计需要核对。下次同步会再检查，先别重做明细。`Running` 且大于 0 表示需要[人工核查](RECOVERY.md#需要人工核对的情况)，Worker 不会为它追加补跑。

想修改历史时长，先确认计划已成功结束并备份。`Running` 期间请保留更新记录正文、累计分钟、每日明细、日期和关联。程序会在下次启动时先恢复未完成计划，再读取本次 Steam 数据。见[中断恢复原理和处理步骤](RECOVERY.md)。

<details>
<summary>更多同步细节 · 家庭共享、近期游玩、成就、图片和月年关联</summary>

- 程序合并 Steam 的 `GetOwnedGames` 和 `GetRecentlyPlayedGames`，相同 AppID 优先采用前者。家庭共享游戏只有近期玩过且接口返回时才可能出现。仅存在于 Notion 的游戏和历史明细都会保留。
- `RecentPlayed` 和 `RecentPlayedTimeMinutes` 取自近期列表和 `playtime_2weeks`。仅在近期列表有效时清除未出现游戏的近期标记。近期接口失败，初始化会暂停，日常保留近期值并提示异常。已拥有游戏列表缺失、为空、数量不符、AppID 重复或累计无效时不生成新计划。
- 成就接口成功且有 `achievements` 时统计总数和完成数。明确返回空数组时记为 0/0。缺少该项、请求失败或结构异常时保留旧值。
- 已有 `HeaderImageUrl` 时保留。缺失时从 Steam 商店 `appdetails` 读取 `header_image`，取不到时尝试标准封面地址并检查图片。`IconImageUrl` 根据 Steam 图标哈希生成。页面封面和图标使用对应的图片。
- 启用月年统计后，时长记录通过 `GameLogRelation` 关联游戏、通过 `PeriodRelation` 关联月和年。程序从明细重算受影响的统计。启用总结后，统计通过 `SummaryRelation` 关联总结，并为游戏追加月年总结关联和 `PlayedMonth`、`PlayedYear` 标签。
- 总结里的游玩数和总分钟来自同一周期的统计条目数与 `PlayTimeMinutes` 之和，入库、通关、全成就数来自游戏总表对应的年月公式。仅配置总结、未配置统计时保留总结中已有的游玩数和总分钟。

</details>

## 环境变量

浏览器部署按[GitHub 仓库密钥清单](cloudflare/README.md#核对-github-的密钥清单)和 [Worker 生产配置](cloudflare/README.md#配置生产环境变量)填写。**两处共用同一个更新记录数据源 ID，使用不同的 Notion 令牌。** 读写令牌放 GitHub，日报只读令牌放 Cloudflare。

<details>
<summary>开发者参考 · 本地运行和环境变量</summary>

[同步主程序](main.py)直接读取运行环境，不加载 `.env`。本地运行需自行设置环境变量，GitHub 的仓库密钥不会下载到电脑。

| 环境变量 | 用途 |
| --- | --- |
| `STEAM_API_KEY`、`STEAM_ID64` | Steam Web API 密钥和账号编号 |
| `NOTION_API_KEY` | 可读取、新建和更新相关页面的 Notion 连接令牌 |
| `NOTION_GAME_DATA_SOURCE_ID`、`NOTION_PLAYTIME_DATA_SOURCE_ID`、`NOTION_SYNC_LOG_DATA_SOURCE_ID` | 游戏总表、时长记录和更新记录的三个数据源 |
| `NOTION_PERIOD_DATA_SOURCE_ID`、`NOTION_SUMMARY_DATA_SOURCE_ID` | 可选的统计和总结数据源，建议同时配置 |
| `NOTION_VERSION` | 默认 `2025-09-03` |
| `STEAM_ACHIEVEMENT_MAX_WORKERS`、`STEAM_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS` | 成就查询并发默认 5，所有请求共用的启动间隔默认 0.2 秒 |
| `SYNC_EXPECTED_DATE` | 工作流传入的预期北京时间日期。常规手动运行留空，不能用来补指定历史日期 |

仓库工作流使用 Python 3.11，Notion 版本和两项成就配置在工作流中直接给定。在本地从仓库根目录执行以下命令会**真实写入**所配置的 Notion，请先确认没有其他同步在运行。只做离线测试请看[本地验证](RECOVERY.md#本地验证)。

```sh
python -m pip install -r requirements.txt
python main.py
```

</details>

## Notion 维护工具

<details>
<summary>进阶操作 · 修复关联、从 CSV 导入日期、应用模板或重建统计</summary>

请先备份数据、暂停自动触发，并确认没有正在执行或未完成的计划。下面的示例在仓库根目录用 **PowerShell** 执行，假设已安装依赖、在本机设置好相应的环境变量。除带 `--dry-run` 的重建预览外，命令会直接写入 Notion。这里的模板操作会修改已有页面，不能用来创建数据库。

关联修复、CSV 入库日期导入和统计重建只处理游戏总表中的 Steam 页。执行关联修复和正式统计重建前，在本机设置已有的 `NOTION_SYNC_LOG_DATA_SOURCE_ID`，使用 GitHub 中同一张更新记录表的 ID。此项用来检查是否存在未结束的计划。CSV 和模板命令不会自动检查更新记录，执行前请自行确认。维护输出含私人数据，请勿公开。

**补齐已有时长记录中为空的 `GameLogRelation`**。已有正确关联会跳过，关联与 AppID 冲突时停止核查。

```powershell
python notion_tools.py repair-relations `
  --game-data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --playtime-data-source-id $env:NOTION_PLAYTIME_DATA_SOURCE_ID
```

**对指定数据源下的所有页面应用模板**

下面以游戏总表为例，先将 `TEMPLATE_ID` 替换为对应数据库的模板 ID。**`apply-template` 会处理目标数据源的全部页面，包括手工游戏和草稿。** 请勿对更新记录表批量套用模板。

```powershell
python notion_tools.py apply-template `
  --data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --template-id "TEMPLATE_ID"
```

如果需要先清空页面内容再应用模板，可以显式追加 `--erase-content`。**该选项会删除页面现有内容**，使用前请确认已备份。

**从 CSV 同步游戏总表的 `入库日期`**

将文件放在仓库根目录并命名为 `entry-dates.csv`，或者把示例路径换成你的 CSV 完整路径。请勿将私人文件提交到仓库。

```powershell
python notion_tools.py sync-entry-dates `
  --data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --csv-file-path ".\entry-dates.csv"
```

CSV 默认需要 `游戏名` 和 `入库日期` 两列。工具先排除手工页，再将 CSV 游戏名和 Steam 页的 `Name` 都去掉括号及括号内的内容，按剩余文字完全匹配。多个 Steam 页匹配时会全部更新。入库日期支持 `YYYY 年 M 月 D 日` 和 `D Mon YYYY` 两种格式，例如 `2026 年 6 月 1 日` 或 `29 May 2026`。如果 CSV 列名不同，可以追加 `--game-name-column` 和 `--entry-date-column` 覆盖。

**从每条时长记录重建统计**

```powershell
python notion_tools.py rebuild-derived-stats `
  --game-data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --playtime-data-source-id $env:NOTION_PLAYTIME_DATA_SOURCE_ID `
  --period-data-source-id $env:NOTION_PERIOD_DATA_SOURCE_ID `
  --summary-data-source-id $env:NOTION_SUMMARY_DATA_SOURCE_ID `
  --dry-run
```

先核对 `--dry-run` 输出。确认后去掉 `--dry-run` 才会写入。重建按 `Date` 和 `DeltaMinutes` 重新生成月度和年度统计、修复时长记录的 `GameLogRelation` 和 `PeriodRelation`、覆盖游戏总表的 `PlayedYear`、`PlayedMonth`、`YearSummaryRelation`、`MonthSummaryRelation`，并重算月度和年度总结。遇到重复、来源缺失或找不到明细的统计页时停止，请先核对原始数据。工具不会自动归档。旧命令的 `--keep-extra-period-stats` 参数仍可使用。降低已有数字前还会复查来源，缺失的可选公式不会用来覆盖原计数。

工具默认从 `NOTION_API_KEY` 读取密钥，`NOTION_VERSION` 默认值与主程序一致。用 `python notion_tools.py --help` 查看可用命令。

</details>

## 反馈问题

欢迎使用我制作的统计工具。项目代码由 Codex 生成。遇到问题可以到[项目 Issues](https://github.com/RagnarokWQJ/Steam_to_Notion/issues)反馈，最好能有 GitHub Actions 运行记录！请说明卡在哪一步、北京时间、出错步骤和脱敏后的报错末尾几行。不要贴密钥、完整计划、私人网址或含个人信息的截图。
