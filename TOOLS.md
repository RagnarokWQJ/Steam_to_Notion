# 在本机维护 Notion 游戏数据

[第一次安装](cloudflare/README.md#第一次部署) · [日常填写](dashboard/FIELDS.md) · [生成游戏年鉴](dashboard/START.md#生成游戏年鉴) · [同步中断处理](RECOVERY.md#出错后怎么处理)

**刚复制模板，直接回安装指南。** `notion_tools.py` 处理已存在的记录。复制模板、首次同步、日常同步、生成年鉴均不需要手动运行它。

| 什么时候用 | 命令 | 涉及哪些表 |
| --- | --- | --- |
| 明细的游戏链接空了 | [补齐游戏关联](#补齐游戏关联) | 读 A、B、C，写 B |
| 合并一份已整理的购买日期 | [从 CSV 导入入库日期](#从-csv-导入入库日期) | 只读写 A 中的 Steam 游戏 |
| 核对并更正过历史明细，需要重新计算月年统计 | [重建统计](#重建统计) | 读 A～E，写 A、B、D、E |
| 希望整张表的每一页都套用同一份详情模板 | [批量应用详情模板](#批量应用详情模板) | 目标表所有页面，包括手工游戏和草稿。禁止用于 C |

同步失败时先看[安全补跑](RECOVERY.md#出错后怎么处理)。维护命令不会替你完成中断的同步计划。

## 本机设置

在仓库根目录打开终端，建议使用 Python 3.11。下方以 Windows PowerShell 为例，[macOS 或 Linux](#macos-和-linux) 用 bash 或 zsh。运行本地命令无法读取 GitHub 仓库里保存的密钥。

```powershell
python -m pip install -r requirements.txt
python notion_tools.py --help
```

**本机变量集中在这里。** 只准备所选命令用到的项。GitHub 与 Cloudflare 的部署配置请看[仓库密钥](cloudflare/README.md#核对-github-的密钥清单)和 [Worker 配置](cloudflare/README.md#配置生产环境变量)。

| 环境变量 | 用途 |
| --- | --- |
| `STEAM_API_KEY`、`STEAM_ID64` | 仅运行同步主程序时需要 Steam 密钥和账号编号 |
| `NOTION_API_KEY` | 可读取、新建和更新相关页面的 Notion 连接令牌 |
| `NOTION_GAME_DATA_SOURCE_ID`、`NOTION_PLAYTIME_DATA_SOURCE_ID`、`NOTION_SYNC_LOG_DATA_SOURCE_ID` | 游戏总表、时长记录和更新记录的三个数据源 |
| `NOTION_PERIOD_DATA_SOURCE_ID`、`NOTION_SUMMARY_DATA_SOURCE_ID` | D、E 的数据源 ID。完整模板同步和重建统计均需设置 |
| `NOTION_VERSION` | 默认 `2025-09-03`，通常留空 |
| `STEAM_ACHIEVEMENT_MAX_WORKERS`、`STEAM_ACHIEVEMENT_REQUEST_INTERVAL_SECONDS` | 成就查询并发默认 5，所有请求共用的启动间隔默认 0.2 秒 |
| `SYNC_EXPECTED_DATE` | 工作流传入的预期北京时间日期。常规手动运行留空，不能用来补指定历史日期 |

在当前 PowerShell 会话里输入 Notion 的读写令牌，然后[从自己的副本逐表复制 ID](NOTION.md#复制数据源-id)。这里只设置临时环境变量，关闭终端后失效。维护工具从环境读取令牌和 C 的 ID，其他表的 ID 由下方命令作为参数传入。使用 CSV 时只需令牌和 A 的 ID。

```powershell
$env:NOTION_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Notion 读写令牌' -AsSecureString)).Password
$env:NOTION_GAME_DATA_SOURCE_ID = Read-Host 'A 游戏数据总览'
$env:NOTION_PLAYTIME_DATA_SOURCE_ID = Read-Host 'B 游戏时长记录'
$env:NOTION_SYNC_LOG_DATA_SOURCE_ID = Read-Host 'C 更新记录'
$env:NOTION_PERIOD_DATA_SOURCE_ID = Read-Host 'D 月度年度统计'
$env:NOTION_SUMMARY_DATA_SOURCE_ID = Read-Host 'E 月度年度总结'
```

只在本机运行完整同步时，还要在同一终端设置以下两项。

```powershell
$env:STEAM_ID64 = Read-Host 'Steam ID64'
$env:STEAM_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Steam Web API 密钥' -AsSecureString)).Password
```

### macOS 和 Linux

<details>
<summary>展开 bash 或 zsh 的设置与只读预览示例</summary>

以下示例预览 A 和 B 的关联修复。打开自己的终端，先[备份和暂停定时](#先预览再决定是否写入)。按提示粘贴令牌和三张原表的数据源 ID。输入内容不回显，按回车继续。

```bash
python3 -m venv "$HOME/.venvs/steam2notion"
source "$HOME/.venvs/steam2notion/bin/activate"
python -m pip install -r requirements.txt
python notion_tools.py --help

export NOTION_API_KEY="$(python -c 'from getpass import getpass; print(getpass("Notion 读写令牌: "))')"
export NOTION_GAME_DATA_SOURCE_ID="$(python -c 'from getpass import getpass; print(getpass("A 游戏数据总览: "))')"
export NOTION_PLAYTIME_DATA_SOURCE_ID="$(python -c 'from getpass import getpass; print(getpass("B 游戏时长记录: "))')"
export NOTION_SYNC_LOG_DATA_SOURCE_ID="$(python -c 'from getpass import getpass; print(getpass("C 更新记录: "))')"

python notion_tools.py repair-relations --dry-run \
  --game-data-source-id "$NOTION_GAME_DATA_SOURCE_ID" \
  --playtime-data-source-id "$NOTION_PLAYTIME_DATA_SOURCE_ID"
```

其他命令所需变量按上表用相同方式设置。把 PowerShell 的 `$env:变量名` 换成 `"$变量名"`，续行符换成行末反斜杠 `\`，CSV 路径用 `./entry-dates.csv`。完成后关闭该终端。

</details>

## 先预览再决定是否写入

1. 核对目标确实是自己的副本。先备份，暂停定时触发，确认 GitHub 没有排队或运行中的任务，C「更新记录」没有 `Running`。关联修复和重建会在正式写入前检查 C。CSV 和模板操作需自行确认同步已结束。
2. 以下示例都保留 `--dry-run`。预览会访问 Notion 读取数据，不发写入请求。核对预计处理数量、跳过原因和警告。预览无法验证写权限。请勿公开本机维护输出，重建明细中可能含名称、编号和分钟数。
3. 确认后，在同一窗口重新运行选定的命令，去掉 `--dry-run`。每条命令都可能改动多行。失败时退出码非零，已提交的操作不会自动撤回。请先在 Notion 查看实际结果，尤其不要对已套用模板的页面重复执行。完成核对后恢复原来的定时。

## 补齐游戏关联

```powershell
python notion_tools.py repair-relations --dry-run `
  --game-data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --playtime-data-source-id $env:NOTION_PLAYTIME_DATA_SOURCE_ID
```

先按 `AppID` 核对所有明细与 Steam 游戏。只补 B 的空 `GameLogRelation`，已正确的链接会保留。找不到对应游戏、重复 AppID 或已有链接冲突时，先手动核对原表。此命令不重算时长。

## 从 CSV 导入入库日期

把自己的 CSV 保存在本地，使用 UTF-8 编码。不要把私人文件提交到仓库。示例文件内容如下。

```csv
游戏名,入库日期
示例游戏 A,2026 年 6 月 1 日
示例游戏 B,29 May 2026
```

```powershell
python notion_tools.py sync-entry-dates --dry-run `
  --data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --csv-file-path ".\entry-dates.csv"
```

**此操作可以覆盖已有入库日期。** 工具会去掉中英文括号及括号里的内容，再按剩余名称完全匹配 Steam 页。匹配多页会提示 CSV 行号和数量，正式运行会写入所有匹配页。若只想改其中一页，请从 CSV 中移除这行，再到 Notion 单独填写。

缺少名称、日期无效、同名日期互相冲突或无法匹配的行会跳过。没有可用行时停止。列名不同时，用 `--game-name-column "名称" --entry-date-column "购买日期"` 指定实际列名。

## 重建统计

```powershell
python notion_tools.py rebuild-derived-stats --dry-run `
  --game-data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --playtime-data-source-id $env:NOTION_PLAYTIME_DATA_SOURCE_ID `
  --period-data-source-id $env:NOTION_PERIOD_DATA_SOURCE_ID `
  --summary-data-source-id $env:NOTION_SUMMARY_DATA_SOURCE_ID
```

先在 B 核实每个 `AppID + Date` 只有一条明细。即使分钟数不同，同一天的同款游戏也不能有两条记录。没有历史明细、关联冲突、重复或发现没有明细支撑的统计页时，会停止并保留现场。

重建按 `Date` 和 `DeltaMinutes` 重新生成月度和年度统计、修复时长记录的 `GameLogRelation` 和 `PeriodRelation`、覆盖游戏总表的 `PlayedYear`、`PlayedMonth`、`YearSummaryRelation`、`MonthSummaryRelation`，并重算月度和年度总结。手工游戏不参与。日期公式缺失时会保留受影响的既有计数。重建无法从 Steam 累计分钟还原每日历史。

## 批量应用详情模板

> [!CAUTION]
> 不要对 C「更新记录」批量套用模板。`--erase-content` 会清空每页原有正文，API 无法撤销这一操作。请先在测试副本检查。

**这是整表操作。** 只想让以后新建的记录带有详情时，请在 Notion [设置默认模板](dashboard/TEMPLATE.md#设置数据库详情模板)。现有 22 张类别卡已经有各自的视图，复制后无需再套模板。

下面以 A 为例。在目标数据库的「新建」菜单中打开需要的模板，复制模板链接，取路径末尾的 32 位模板 ID，忽略链接的查询参数。核对它属于目标数据库。详见 [Notion 模板 ID 说明](https://developers.notion.com/guides/data-apis/creating-pages-from-templates)。

```powershell
python notion_tools.py apply-template --dry-run `
  --data-source-id $env:NOTION_GAME_DATA_SOURCE_ID `
  --template-id "TEMPLATE_ID"
```

预览只检查目标记录及数量，无法验证模板内容或最终样式。正式运行后，受理数量表示请求已被接收，Notion 还会异步合并模板属性和正文。先在测试副本确认效果。重复套用可能叠加正文。详见 [Notion 页面更新说明](https://developers.notion.com/reference/patch-page)。

## 在本机运行完整同步

只做维护时跳过这里。日常同步也可以在本地运行。按上面的本机变量表配置 Steam 的两项、读写令牌和 A～E 的五个 ID，与 GitHub 使用相同的游戏库和表。程序直接读取环境变量，不加载 `.env` 文件。确认没有自动任务并发后运行 `python main.py`。这会写入 Notion，本机需保持开机和联网，此命令不会触发 Cloudflare 的微信日报。
