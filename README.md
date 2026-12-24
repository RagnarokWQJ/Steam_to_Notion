# Steam → Notion 游戏时长记录

把 Steam 游戏库、时长和成就同步到自己的 Notion。翻日历看昨天玩了什么，给喜欢的游戏写短评，年底生成一本游戏年鉴。开启定时后，电脑关机也能同步。微信日报可选。

**[复制 Notion 空白模板](https://jolly-society-11d.notion.site/43feefc59de780ed99f7c7fe113fba19)**　·　**[跟着图文教程安装](cloudflare/README.md#第一次部署)**　·　[看成品](#展板预览)　·　[日常使用与维护](#日常使用与维护)

## 第一次安装

全程可以用电脑浏览器完成。只想手动整理游戏，做完第 1 步就能开始。

| 你现在想做什么 | 从这里开始 |
| --- | --- |
| 1. 在 Notion 里建好游戏库 | [复制整个「我的游戏空间」](dashboard/START.md#复制空白模板)，检查首页和数据中心 |
| 2. 导入自己的 Steam 游戏 | [创建 GitHub 仓库副本](cloudflare/README.md#创建并配置自己的-fork) → [保存 8 个仓库密钥](cloudflare/README.md#核对-github-的密钥清单) → [首次同步](cloudflare/README.md#运行并检查初始化) |
| 3. 每天自动同步 | [配置 Cloudflare](cloudflare/README.md#准备-cloudflare-和触发权限) → [设置触发时间](cloudflare/README.md#设置或修改自己的触发时间) → [验收自动同步](cloudflare/README.md#确认第一次自动同步) |

[不用微信，只做定时同步](cloudflare/README.md#不用微信)　·　[在其他时区设置时间](cloudflare/README.md#在其他时区设置触发时间)

> [!IMPORTANT]
> 第一次同步会导入累计时长，无法还原以前每天玩了多久。日历开始时为空很正常。手动运行不发微信。

## 展板预览

以下是个人游戏库的实际页面。复制的模板不含这些游戏记录，布局和字段图标以[母版填表图解](dashboard/FIELDS.md)为准。点图可放大，也可以直接看[各个栏目怎么用](dashboard/START.md#首页怎么玩)。

<a href="dashboard/images/home.webp"><img src="dashboard/images/home.webp" width="100%" alt="个人介绍、代表作和最近两周玩过的游戏"></a>

<details>
<summary>每日游戏时长、今晚玩什么和全成就展柜</summary>

<a href="dashboard/images/home-activity.webp"><img src="dashboard/images/home-activity.webp" width="100%" alt="按天统计的时长柱状图、游戏盲盒和全成就收藏"></a>

</details>

<details>
<summary>游戏档案馆</summary>

<a href="dashboard/images/archive.webp"><img src="dashboard/images/archive.webp" width="100%" alt="按封面浏览收藏、个人珍藏和游玩进度"></a>

</details>

<details>
<summary>类别专题</summary>

<a href="dashboard/images/categories.webp"><img src="dashboard/images/categories.webp" width="100%" alt="类别卡片和展开的解谜游戏清单"></a>

</details>

<details>
<summary>时光机</summary>

<a href="dashboard/images/history.webp"><img src="dashboard/images/history.webp" width="100%" alt="游玩日历、单款游戏的足迹和月度排行"></a>

</details>

<details>
<summary>年度报告</summary>

<a href="dashboard/images/annual.webp"><img src="dashboard/images/annual.webp" width="100%" alt="历年汇总与游戏年鉴入口"></a>

</details>

<details>
<summary>游戏年鉴</summary>

<a href="dashboard/images/yearbook.webp"><img src="dashboard/images/yearbook.webp" width="100%" alt="年度最佳、游玩天数、月度回顾与年度足迹"></a>

</details>

<details>
<summary>单款游戏详情</summary>

<a href="dashboard/images/game-detail.webp"><img src="dashboard/images/game-detail.webp" width="640" alt="游戏评分、个人标签、月度统计与逐日时长"></a>

</details>

## 开始前先了解

- **每天什么时候记账**　初始化后，程序按北京时间（UTC+8）把每天首次同步的新增分钟记到前一天。可以按当地作息设置触发时间，记账日仍按北京时间划分。漏采几天时，多天差额会合并。[查看日期示例](DESIGN.md#日期示例)
- **游戏库较大**　超过 3,000 款建议先看[容量实测](DESIGN.md#容量实测)。这是提醒值，实际取决于名称和图片网址等内容。目前不支持分批初始化。
- **哪些内容会公开**　[Fork](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/fork-a-repo) 会带上代码和提交历史。你需要在自己的副本里配置密钥。公开仓库的运行时间、计数、异常周期和部分定位信息可见，Worker 状态页也可能公开。不要把令牌写进代码、截图或公开日志。
- **保留私人副本**　C「更新记录」正文含游戏明细与恢复计划，压缩内容也未加密。想展示自己的首页，先看[分享范围](dashboard/TEMPLATE.md#公开模板和分享个人展板)。

<details>
<summary>每天的数据怎样流转</summary>

```mermaid
flowchart TD
    W["Cloudflare 定时触发"] -->|启动同步| G["GitHub Actions"]
    G -->|查询游戏和成就| S["Steam"]
    S -->|返回数据| G
    G -->|写入| N["Notion 游戏库"]
    N --> P["个人展板与年度报告"]
    W -->|开启日报后默认等待 10 分钟| V["检查运行和更新记录"]
    G -->|运行状态| V
    N -->|只读 C 表| V
    V -->|满足条件时补跑一次| G
    V --> M["Server酱推送微信日报"]
```

手动同步直接从 GitHub Actions 开始。只开启定时同步时，Worker 负责触发，跳过后续检查、补跑和微信通知。游戏年鉴通过单独的[手动工作流](dashboard/START.md#生成游戏年鉴)生成。

</details>

## 日常使用与维护

| 你现在想做什么 | 从这里开始 |
| --- | --- |
| 选今晚玩的游戏、回看日历、写长评 | [展板使用指南](dashboard/START.md#首页怎么玩) |
| 给游戏分类、打分或记录通关 | [六张表的填写范围](dashboard/FIELDS.md#哪些内容可以改) · [三个日期](dashboard/FIELDS.md#三个日期怎么填) |
| 记录主机或其他平台的游戏 | [添加手工游戏](dashboard/FIELDS.md#添加手工游戏) |
| 回顾某一年 | [生成游戏年鉴](dashboard/START.md#生成游戏年鉴) |
| 同步失败、时长不对或需要补跑 | [先判断是否已记账](RECOVERY.md#出错后怎么处理) · [同步原理](DESIGN.md) |
| 微信没来、想换令牌、暂停或改时间 | [日常维护与排查](MAINTENANCE.md) |
| 获取最新功能 | [同步上游更新](MAINTENANCE.md#同步上游更新) |

## 环境变量

| 运行位置 | 设置清单 |
| --- | --- |
| GitHub Actions | [同步的 8 个密钥](cloudflare/README.md#核对-github-的密钥清单) · [生成或安装展板的专用密钥](cloudflare/README.md#展板工具专用密钥) |
| Cloudflare Worker | [定时用 2 项，开启微信日报再加 3 项](cloudflare/README.md#配置生产环境变量) |
| 自己的电脑 | [本机变量与依赖](TOOLS.md#本机设置) |

<details>
<summary>进阶选项与本地维护工具</summary>

- [在本机维护数据](TOOLS.md)支持修复关联、导入购买日期、重建统计和批量应用详情模板。请先只读预览。
- [云端手动建库](dashboard/START.md#运行云端工具) · [本地安装器](dashboard/README.md) · [本地和云端的区别](dashboard/START.md#本地和云端的区别)
- [完整六表手册](dashboard/MANUAL.md) · [精简建表参考](NOTION.md#手动建表参考) · [制作可复制的空白模板](dashboard/TEMPLATE.md)
- [GitHub 自带定时](github-schedule/README.md)不发微信日报。请只保留一个定时来源。

</details>

## 反馈问题

项目代码由 Codex 生成。欢迎在[项目 Issues](https://github.com/RagnarokWQJ/Steam_to_Notion/issues)反馈，请附上出错步骤、北京时间、运行状态和脱敏后的报错末尾几行。请勿贴出密钥、私人网址、完整计划或含个人信息的截图。
