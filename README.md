# Steam到Notion同步工具

欢迎使用我制作的统计工具。
代码完全由Codex生成，如果有问题，可以发ISSUE，最好能由Github Actions运行记录！

## 游戏库规模与容量限制

> **大游戏库请在部署前看这里。** 同步计划必须放进一次 [Notion 创建页面请求](https://developers.notion.com/reference/request-limits)，程序上限为 **500 KB（500,000 字节）**。初始化通常要保存整个游戏库。本次离线模拟中，3,000 款可用明文，5,000 和 6,000 款可自动压缩，8,000 款压缩后仍超限。**目前不支持分批初始化。**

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

**日常更新只保存发生变化的游戏和必要的恢复信息。** 本次模拟中，更新 100 款已有游戏的时长只需 18.2 KB。初始化成功后，即使游戏库继续扩大，只要单次变动能装进一个请求，就能继续同步。详见[测量方法和完整结果](RECOVERY.md#容量实测)。

## 升级与部署

**已有 Fork 升级**　先等正在执行的旧任务结束，再在自己仓库点击 **Sync fork → Update branch**。原有 GitHub Secrets、Notion 表和定时任务可以继续使用。请同步整个仓库，`main.py` 需要同目录的 `sync_plan.py` 和 `notion_tools.py`。本次没有新增 Python 依赖或必填数据库列。

需要自选触发时间或微信日报，请看 [Cloudflare 部署指南](cloudflare/README.md)。旧 Worker 仍可仅触发同步，启用检查、补跑和推送需在 Cloudflare 单独更新 Worker。设计和故障处理见[中断恢复设计](RECOVERY.md)。

## 描述

+ 该项目通过Steam API获取指定用户的游戏数据，并导入到notion数据库中供页面展示。
+ 可以同步游戏列表、时长、成就信息，每天固定时间运行以统计详细的每日游戏时长。
+ 附带一些手动填写的项目，非英文名字段和非函数类型的自动都可以手动编辑。
+ 支持统计功能，能自动统计月度/年度的单游戏时长和总时长。
+ 如果用户提供入库时间、通关时间等信息，还可以统计月度/年度周期中新增/玩过/通关/全成就的信息。
+ 自动同步steam最近游戏列表。
+ 支持手动启动更新，但是成就信息和时长信息只能每天同步。
+ 支持不定期更新，中断一段时间后可以继续统计，但是如果跨月/年不保证月度/年度统计信息逻辑正确。
+ 时长记录的日期为首次每日快照的北京时间日期减一天。例如 1 月 1 日清晨采集到的新增时长会记到 12 月 31 日。

## 功能

- 从Steam Web API抓取指定用户拥有的游戏，并用最近游玩游戏补充家庭共享游戏。
- 从Notion游戏总表读取历史游戏数据。
- 按`AppID`新增或更新Notion游戏总表。
- 每日首次同步时，按游戏将累计分钟和相对上次的正增量写入时长记录表。
- 非重复统计日查询Steam成就，并同步总成就数和已完成成就数。
- 为游戏总表写入Steam封面URL和图标URL，并把Notion页面cover和icon设置为对应图片。
- 使用Notion更新记录表判断同日重复运行，不依赖GitHub Actions cache。
- 保留 Steam 本次未返回的游戏及其历史记录，清理过期的近期游玩标记。
- 每日更新先保存计划，意外中断后续跑原计划。关键读写失败时退出码非零，GitHub Actions 会显示失败。

## 环境变量

必须在GitHub Actions Secrets中配置：

- `STEAM_API_KEY`
- `STEAM_ID64`
- `NOTION_API_KEY`
- `NOTION_GAME_DATA_SOURCE_ID`
- `NOTION_PLAYTIME_DATA_SOURCE_ID`
- `NOTION_SYNC_LOG_DATA_SOURCE_ID`

可选：

- `NOTION_PERIOD_DATA_SOURCE_ID`，月度/年度统计表data source id；未配置时会跳过周期统计，但不影响基础时长记录写入。
- `NOTION_SUMMARY_DATA_SOURCE_ID`，月度/年度总结表data source id；未配置时会跳过总结关联，但不影响基础时长记录写入。
- `NOTION_VERSION`，默认值为`2025-09-03`。
- `STEAM_ACHIEVEMENT_MAX_WORKERS`，默认值为`5`，表示成就查询并发线程数。
- `STEAM_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS`，默认值为`0.2`，表示所有成就请求共享同一个启动间隔，默认最多每秒5个请求。

程序从环境变量读取配置，不读取 `.env`。

## Notion字段要求

游戏总表需要这些字段：

| 字段名 | 类型 |
| --- | --- |
| `Name` | title |
| `AppID` | number |
| `TotalPlaytimeMinutes` | number |
| `StoreUrl` | url |
| `HeaderImageUrl` | url |
| `IconImageUrl` | url |
| `UnrecordPlaytimeMinutes` | number |
| `RecentPlayed` | number，`1`表示本次`GetRecentlyPlayedGames`包含该游戏，否则为`0` |
| `RecentPlayedTimeMinutes` | number，本次`GetRecentlyPlayedGames`返回的`playtime_2weeks`分钟数；没有近期时长时为空 |
| `TotalAchievement` | number |
| `AchievedAchievement` | number |
| `MonthSummaryRelation` | relation，关联到月度/年度总结表的月度条目 |
| `YearSummaryRelation` | relation，关联到月度/年度总结表的年度条目 |
| `PlayedYear` | multi_select，格式为`YYYY` |
| `PlayedMonth` | multi_select，格式为`YYYY-MM` |
| `BuyYear` | formula，购买年份，输出数字`YYYY` |
| `BuyMonth` | formula，购买年月，输出数字`YYYYMM`或文本`YYYY-MM` |
| `CompleteYear` | formula，通关年份，输出数字`YYYY` |
| `CompleteMonth` | formula，通关年月，输出数字`YYYYMM`或文本`YYYY-MM` |
| `FullAchievementYear` | formula，全成就年份，输出数字`YYYY` |
| `FullAchievementMonth` | formula，全成就年月，输出数字`YYYYMM`或文本`YYYY-MM` |

时长记录表需要这些字段：

| 字段名 | 类型 |
| --- | --- |
| `Name` | title |
| `AppID` | number |
| `Date` | date |
| `TotalPlaytimeMinutes` | number |
| `DeltaMinutes` | number |
| `GameLogRelation` | relation，关联到游戏总表 |
| `PeriodRelation` | relation，关联到月度/年度统计表 |

月度/年度统计表需要这些字段：

| 字段名 | 类型 |
| --- | --- |
| `Name` | title |
| `PeriodID` | rich_text |
| `Period` | select，例如`2026`或`2026-06` |
| `Type` | select，选项为`Year`或`Month` |
| `Year` | select，例如`2026` |
| `Month` | select，选项为`1`到`12`，年度记录为空 |
| `AppID` | number |
| `PlayTimeMinutes` | number |
| `GameLogRelation` | relation，关联到游戏总表 |
| `SummaryRelation` | relation，关联到月度/年度总结表 |

月度/年度总结表需要这些字段：

| 字段名 | 类型 |
| --- | --- |
| `Period` | title，例如`2026`或`2026-06` |
| `Type` | select，选项为`Year`或`Month` |
| `NewGameNum` | number |
| `CompleteGameNum` | number |
| `FullAchievementGameNum` | number |
| `PlayedGameNum` | number |
| `TotalPlayTimeMinutes` | number |

更新记录表需要这些字段：

| 字段名 | 类型 |
| --- | --- |
| `Index` | title，数字文本，数字越大表示记录越新 |
| `DateTime` | date，完整日期时间，程序写入带`+08:00`偏移的北京时间 |
| `Mode` | select，选项为`Initial`、`Daily`、`SameDayRepeat` |
| `Status` | select，执行中为 `Running`，完成为 `Success`，兼容旧版 `CompletedWithErrors` |
| `SteamGameNum` | number |
| `NotionGameNum` | number |
| `CreatedGameNum` | number |
| `UpdatedGameNum` | number |
| `UnchangedGameNum` | number |
| `CreatedPlaytimeRecordNum` | number |
| `SkippedExtraNotionGameNum` | number |
| `ErrorNum` | number |

## 同步规则

- 使用`AppID`作为唯一键。
- 每次同步会同时查询`GetOwnedGames`和`GetRecentlyPlayedGames`。
- `GetOwnedGames`结果优先，`GetRecentlyPlayedGames`只补充前者没有的`AppID`。
- 家庭共享游戏只有最近玩过时才可能通过`GetRecentlyPlayedGames`进入同步列表。
- 每次同步会按本次`GetRecentlyPlayedGames`结果全库同步`RecentPlayed`和`RecentPlayedTimeMinutes`；包含的游戏`RecentPlayed`目标值为`1`，近期时长取`playtime_2weeks`，其他游戏`RecentPlayed`目标值为`0`且近期时长为空；如果两个字段当前值都已经等于目标值会跳过写入，如果该接口失败则全部按未近期游玩处理。
- Steam有、Notion没有：新增游戏总表记录。
- 如果Notion游戏总表已有`HeaderImageUrl`，程序不会处理该字段。
- 如果`HeaderImageUrl`为空，程序会请求`https://store.steampowered.com/api/appdetails?appids={appid}&cc=us`，读取`{appid}.data.header_image`写入该字段。
- 如果`appdetails`请求失败或没有返回`header_image`，程序会尝试回退到`https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg`。
- 回退URL只有在能成功返回图片内容时才会写入`HeaderImageUrl`，否则保持为空。
- 每个游戏的`IconImageUrl`由Steam返回的`img_icon_url`拼接为`http://media.steampowered.com/steamcommunity/public/images/apps/{appid}/{img_icon_url}.jpg`。
- Notion页面cover使用同一个封面URL，画廊视图可以选择页面封面作为卡片封面。
- Notion页面icon使用同一个图标URL，画廊视图可以显示页面图标。
- 使用北京时间。每天最多一份 `Daily` 计划，日期取本次快照的前一天。当天后续的 `SameDayRepeat` 不再记时。中断恢复沿用原计划的日期和累计值。
- 只有完整查询成功且整个更新记录表确实为空时才进入 `Initial`。初始化更新总时长、成就和 `UnrecordPlaytimeMinutes`，不创建每日时长记录。
- 每日首次更新会同步总时长和成就字段。新发现的游戏总时长大于 0 且不超过 480 分钟时，写入一条时长记录，`DeltaMinutes = TotalPlaytimeMinutes`。
- 新增游戏总时长为0时，只写入游戏总表，不写时长记录，也不更新周期统计和游玩年月分组。
- 只有在 `Daily` 首次发现且累计超过 480 分钟时，才将这款游戏的累计值记入 `UnrecordPlaytimeMinutes`，不写时长明细。已有游戏的新增时长不受这个门槛影响。
- 新写入的时长记录会在`GameLogRelation`字段中关联到相同`AppID`的游戏总表页面。
- 正常写入时长记录时，会同步年度和月度统计表，并在时长记录的`PeriodRelation`字段中关联对应的两条统计记录。
- 年度统计`PeriodID`格式为`YYYY_AppID`，月度统计`PeriodID`格式为`YYYY-MM_AppID`。
- 正常写入时长记录时，会确保对应的月度/年度总结条目存在；周期统计条目会写入`SummaryRelation`。
- 游戏总表会追加对应的`MonthSummaryRelation`、`YearSummaryRelation`、`PlayedYear`和`PlayedMonth`，用于Notion分组和筛选。
- 写入每日明细后，从明细重算该游戏受影响的月份和年份。每次同步结束前再重算月度/年度总结表的 `NewGameNum`、`CompleteGameNum`、`FullAchievementGameNum`、`PlayedGameNum` 和 `TotalPlayTimeMinutes`。未配置周期统计表时保留总结中已有的游玩数量和总分钟数。
- 总结数字中，购买、通关、全成就数量来自游戏总表的`BuyYear`/`BuyMonth`、`CompleteYear`/`CompleteMonth`、`FullAchievementYear`/`FullAchievementMonth`；游玩数量来自月度/年度统计表中相同`Period + Type`的条目数；总游玩时长来自这些条目的`PlayTimeMinutes`总和。
- 同日再次运行时只刷新游戏资料、图片和近期游玩信息，并重算总结。保留原累计时长及成就基准，当天后续新增的分钟留到下一次每日快照再计算。
- `Initial` 和 `Daily` 先写更新记录，成功后修改同一页的状态。同日重复运行成功后另记一条 `SameDayRepeat`。
- 成就接口成功且包含`achievements`时，统计总成就数和已完成成就数。
- 成就接口成功但没有`achievements`时，写入`0 / 0`。
- 成就接口失败或返回结构异常时，不覆盖Notion旧成就字段，只输出日志。
- 非重复运行遇到 Steam 累计时长回退会停止并报告 AppID，避免降低基准后再次计算旧时长。
- Notion 有但 Steam 两个接口都没有的游戏会保留，按本次最近游玩列表清理近期标记，不删除历史时长。

## 跨GitHub Actions运行状态

每次启动先读取更新记录。最新记录为 `Running` 时先验证计划并完成旧任务，之后再按当前北京时间判断是否需要新计划。失败时检查 Actions 日志和未完成的记录，修正原因后使用 **Run workflow**。请勿手动删除或改写待恢复的更新记录。

**手动调整历史时长前，请确认本次计划已经 `Success`。** 存在 `Running` 计划时，保留正文、游戏累计分钟、每日明细、日期和关联。明文和压缩计划都有完整性校验，都未加密，请留意更新记录表的共享权限。

默认无需增加 Notion 属性。更新记录的 `Status` 沿用 select，集成有父数据源写权限时会自动加入 [Running 选项](https://developers.notion.com/reference/page-property-values#select)。若写入选项被拒绝，可手动在原列补上同名选项。每日记录通过已有的 `AppID` 和 `Date` 核对。

详见[设计原则、恢复步骤与离线验证](RECOVERY.md)。

## Notion维护工具

修复已有时长记录的`GameLogRelation`字段：

```bash
python notion_tools.py repair-relations ^
  --game-data-source-id <游戏总表data_source_id> ^
  --playtime-data-source-id <时长记录表data_source_id>
```

将指定模板应用到指定data source下的所有页面：

```bash
python notion_tools.py apply-template ^
  --data-source-id <目标data_source_id> ^
  --template-id <模板id>
```

如果需要先清空页面内容再应用模板，可以显式追加`--erase-content`。这个选项会删除页面现有内容，使用前需要确认。

从CSV同步游戏总表的`入库日期`字段：

```bash
python notion_tools.py sync-entry-dates ^
  --data-source-id <游戏总表data_source_id> ^
  --csv-file-path <csv文件路径>
```

CSV默认需要`游戏名`和`入库日期`两列。游戏名会先删除括号及括号中的内容，再与Notion游戏总表的`Name`字段按同样规则完全匹配。入库日期支持`YYYY 年 M 月 D 日`和`D Mon YYYY`两种格式，例如`2026 年 6 月 1 日`或`29 May 2026`。如果CSV列名不同，可以追加`--game-name-column`和`--entry-date-column`覆盖。

从游戏时长记录表全量重建派生统计数据：

```bash
python notion_tools.py rebuild-derived-stats ^
  --game-data-source-id <游戏总表data_source_id> ^
  --playtime-data-source-id <时长记录表data_source_id> ^
  --period-data-source-id <月度年度统计表data_source_id> ^
  --summary-data-source-id <月度年度总结表data_source_id> ^
  --dry-run
```

确认`--dry-run`输出后，去掉`--dry-run`即可实际写入。重建会按时长记录表中的`Date`和`DeltaMinutes`重新生成月度/年度统计、修复时长记录的`GameLogRelation`和`PeriodRelation`、覆盖游戏总表的`PlayedYear`、`PlayedMonth`、`YearSummaryRelation`、`MonthSummaryRelation`，并重算月度年度总结数字。多余的月度年度统计页默认归档；如果只想报告不归档，可以追加`--keep-extra-period-stats`。

工具默认从`NOTION_API_KEY`读取密钥，也可以用`--notion-api-key`覆盖；`NOTION_VERSION`默认值与主程序一致。

## 本地运行

```bash
pip install -r requirements.txt
python main.py
```

如果没有配置必填环境变量，程序会输出缺失项并以失败状态退出。

## GitHub Actions

仓库根目录为`steam_sync`时，项目已经提供`.github/workflows/steam-to-notion.yml`。上传到GitHub后会在北京时间每天凌晨`03:40`自动执行，并支持在Actions页面通过`workflow_dispatch`手动启动。

工作流使用`cron: "40 3 * * *"`和`timezone: "Asia/Shanghai"`指定北京时间。

希望由 Cloudflare 单独负责定时的用户，在[部署 Worker](cloudflare/README.md)并确认触发成功后，进入自己仓库的 **Settings → Secrets and variables → Actions → Variables → New repository variable**，将 `DISABLE_GITHUB_SCHEDULE` 设为 `true`。GitHub 自带的定时事件仍可能显示为跳过，手动和 API 触发照常执行。删除此变量即可恢复原生定时。不要停用整个同步工作流。

通过 GitHub 手动运行时，`sync_date` 留空即可。Cloudflare 会传入计划触发的北京时间日期，跨日排队的旧请求不能为新的一天创建计划。保活工作流不受这个开关影响。

### 定时保活

GitHub会在公开仓库连续60天没有活动时自动停用定时工作流，fork后的定时工作流也默认停用，详见[GitHub说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)。

`.github/workflows/keepalive.yml`提供`Repository Keepalive`工作流，每周一北京时间`04:17`运行，也支持手动启动。它包含两个独立任务，互不依赖；其中一个失败时，另一个仍会执行。保活不需要Steam或Notion Secrets，不受数据同步任务成功或失败影响。

1. **API保活**：每次运行都为`steam-to-notion.yml`和`keepalive.yml`调用GitHub启用接口。处于`active`或`disabled_inactivity`状态时调用；处于`disabled_manually`或`disabled_fork`状态时跳过，保留用户主动停用或尚未启用fork的选择。一个工作流查询或启用失败后，仍会尝试另一个，最终将任务标记为失败。
2. **默认分支空提交**：读取默认分支最新提交的提交者时间，满30天（按24小时计算）才添加一次空提交，否则成功结束且不产生提交。正常代码更新、合并上游和保活空提交都参与该判断，手动运行也遵循同一规则。空提交不改动任何文件，不需要时间戳文件。

没有其他代码更新时，正常约每35天产生一次空提交；某周漏跑或推送失败后，下一周会重新检查。检查本身和API调用不会改变用于判断的Git提交时间。

- 使用GitHub自动提供的`GITHUB_TOKEN`，API任务请求`actions: write`，空提交任务请求`contents: write`，不需要额外配置个人访问令牌。仓库或组织策略需要允许这些权限；默认分支保护规则如果禁止Actions直接推送，空提交任务会失败，但API任务仍会尝试保活。
- 只在默认分支运行保活。推送不使用强制覆盖；若运行期间默认分支有并发更新导致推送被拒绝，会明确失败，留待后续检查。
- GitHub[启用接口](https://docs.github.com/en/rest/actions/workflows#enable-a-workflow)明确支持将工作流设为`active`，对已启用工作流重复调用以保活的做法可参考[gh-workflow-keepalive](https://github.com/liskin/gh-workflow-keepalive)。官方没有承诺每次调用都重置60天计时，因此同时保留空提交机制。
- 两个任务仍依赖GitHub的定时调度。如果`Repository Keepalive`本身已经停用，需要先在Actions页面重新启用；本方案不能保证在长期调度中断或持续权限错误时自动恢复。
- 旧版本创建的`actions-keepalive`分支不再使用，可以保留，无需合并到默认分支。

### Fork使用与后续更新

使用 Cloudflare 定时触发时，可按[首次配置 fork](cloudflare/README.md#创建并配置自己的-fork)设置自己的仓库和密钥。已有部署可直接查看[同步上游更新](cloudflare/README.md#同步上游更新)，确认这次更新是否需要重新部署 Worker。

1. Fork仓库，只复制默认分支即可；在自己的仓库配置上述Actions Secrets。
2. 进入Actions页面启用工作流。确认`Steam to Notion Sync`和`Repository Keepalive`都已启用。
3. 选择`Repository Keepalive`，点击`Run workflow`，选择默认分支并运行一次，确认两个任务都成功。默认分支最新提交未满30天时，空提交任务会显示跳过，这是正常行为；API任务仍会执行。需要立即同步数据时，再手动运行`Steam to Notion Sync`。
4. 上游发布新版本后，在自己仓库的Code页面点击`Sync fork` → `Update branch`，更新默认分支即可。更新包含本功能时，同样按第2、3步检查并启动保活。

上游和fork都可能在默认分支生成空提交，提交历史因此可能分叉，`Sync fork`更新时可能产生合并提交。空提交不改文件，本身不会引入内容冲突；如果只配置Secrets、不自行修改代码，仍可通过`Sync fork`更新。不要为了清除保活历史而强制覆盖分支。

Secrets保存在仓库设置中，`Sync fork`不会覆盖它们。为保持更新简单，请通过Secrets配置个人信息；自行修改默认分支中的Python文件、README或工作流，仍可能与未来上游修改产生冲突。保活推送后，本地再次提交代码前可先运行`git pull --rebase origin main`（有未提交修改时先提交或暂存），以接收远程空提交。
