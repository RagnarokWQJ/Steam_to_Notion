# 从复制模板到每天自动同步

[项目首页](../README.md) · [导入 Steam](#首次手动同步) · [开启定时](#准备-cloudflare-和触发权限) · [维护与排查](../MAINTENANCE.md) · [同步失败](../RECOVERY.md)

## 第一次部署

准备一台能上网的电脑、邮箱和要记录的 Steam 账号。全程在浏览器里完成，可以边操作边注册账号。定时同步无需微信，想收日报再准备微信账号。

| 做到哪一步 | 完成标志 |
| --- | --- |
| [1. 复制模板](#复制自己的游戏空间) | 自己的 Notion 里出现首页和六张原表 |
| [2. 导入游戏](#创建并配置自己的-fork) | 游戏库出现自己的游戏，更新记录显示 `Initial / Success` |
| [3. 每天自动同步](#准备-cloudflare-和触发权限) | 到预定时间后，GitHub 运行成功，Notion 有更新记录。启用日报后还会收到微信 |

部分截图来自已配置的账号。你第一次打开时，运行记录、变量和定时规则可能为空。点图可放大。**从自己的副本取值，每复制一项就保存到指定位置。** 不要把密钥暂存在笔记、聊天、截图或代码里。

## 复制自己的游戏空间

1. 登录 [Notion](https://www.notion.com/)，打开[空白模板「我的游戏空间」](https://jolly-society-11d.notion.site/43feefc59de780ed99f7c7fe113fba19)。如果还没有账号，先用邮箱注册，选择自己管理的个人工作区。
2. 确认根页同时有「按任意键开始！」和「数据中心」，点右上角 **复制（两个重叠的方框）**，选择自己的工作区。只复制首页会漏掉原表。[找不到复制按钮或不确定是否复制完整](../dashboard/START.md#复制空白模板)

<a href="images/18.png"><img src="images/18.png" width="100%" alt="我的游戏空间根页，右上角两个重叠方框是复制入口"></a>

从左栏「私人」打开自己的副本。先收藏「按任意键开始！」，再打开同级的「数据中心」。「游戏类别」已有 22 项，其余五张表此时应为空。**按名称找表**，图中「更新记录」排在最后，文中用 C 称呼它。保持自己的副本私密。

<a href="images/19.png"><img src="images/19.png" width="210" alt="数据中心里的六张原表，更新记录在最下面"></a>

[找不到复制按钮或视图无权访问](../dashboard/START.md#复制空白模板) · [只想手动记录游戏](../dashboard/FIELDS.md#添加手工游戏)

## 创建并配置自己的 Fork

1. 打开 [GitHub 注册](https://github.com/signup)，按提示填写邮箱、密码、用户名并完成验证。已有账号直接[登录](https://github.com/login)。
2. 打开[项目原仓库](https://github.com/RagnarokWQJ/Steam_to_Notion)，点击右上方 **Fork（创建自己的仓库副本）**。在 **Owner（所有者）** 选择自己的账号，保留仓库名和 **Copy the main branch only（仅复制 main 分支）**，点 **Create fork（创建副本）**。如果已经有副本，直接打开原来的那份。

<a href="images/23.png"><img src="images/23.png" width="100%" alt="GitHub 项目首页，右上角 Watch 和 Star 之间是 Fork"></a>

上图用于定位 **Fork**。登录作者账号时按钮会呈灰色。你要在自己的账号下创建副本，之后所有设置都在副本里做。

1. 确认页面左上角是 **自己的用户名 / 仓库名**，下面小字有 **forked from**。例如网址是 `https://github.com/LinExample/Steam_to_Notion`，后面就用 `LinExample/Steam_to_Notion`。改过仓库名时按实际网址填写。`LinExample` 只是示例。建议把**自己仓库的首页**加入书签。
2. 在自己的 **Code（代码）** 页确认分支为 `main`，能看到 `cloudflare` 文件夹和 `sync_plan.py`。点 **Actions（工作流）**，首次使用时阅读提示并点击 **I understand my workflows, go ahead and enable them（我了解工作流，继续启用）**。选左侧 **Steam to Notion Sync**，如有 **Enable workflow（启用工作流）** 就点一下。此时先不点 **Run workflow**。

找不到仓库级 **Settings** 或 **Actions** 时，先确认网址中的用户名，再看顶部菜单最右边的 **…**。不用下载 ZIP、安装 Git、修改源文件或启用保活。[GitHub 创建 Fork](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/fork-a-repo) · [启用工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

## 先准备一个网址

第一次申请 Steam Web API 密钥要填写与项目关联的域名。想每天自动同步，建议现在就创建一个 Cloudflare Worker，稍后复用它的 [workers.dev 地址](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/)。这一步只创建空白项目，**暂时不要设置定时器**。已有 Steam 密钥或自己的关联域名且只想手动同步，可以跳到[首次手动同步](#首次手动同步)。

### 登录 Cloudflare

1. 打开 [Cloudflare 注册页](https://dash.cloudflare.com/sign-up)，输入邮箱和密码，点 **Create Account（创建账户）**，再打开验证邮件中的链接。已有账号直接登录。
2. 在 [Cloudflare 控制台](https://dash.cloudflare.com/) 选择自己的账号，找到 **Workers 和 Pages（Workers & Pages）**。可使用左侧搜索框查找。这个任务只需要免费档的一个定时触发器，无需购买域名。

### 创建空白 Worker

1. 在 Cloudflare 打开 **Workers 和 Pages（Workers & Pages）→ 创建应用程序（Create application）**，选择 **Start with Hello World!（从 Hello World 示例开始）** 或 **Hello World example（Hello World 示例）**，如有 **Get started（开始使用）** 则继续。这里无需连接 GitHub 代码仓库或上传文件。
2. 名称填 `steam-to-notion-scheduler`。首次使用若提示选择 `workers.dev` 子域名，选一个可用名称。
3. 点 **部署（Deploy）**。如果出现 **Continue to project（继续前往项目）**，点击进入。若已自动进入 **概述（Overview）**，直接继续。页面上方以 `.workers.dev` 结尾的地址就是 Worker 网址。已有同名同步 Worker 时，打开现有项目即可。

保留这个页面。稍后只取网址里的主机名，如 `steam-to-notion-scheduler.你的子域名.workers.dev`，去掉 `https://` 和末尾的斜杠。实际名称以自己的项目为准。

## 首次手动同步

### 核对 GitHub 的密钥清单

把自己的仓库设置开在一个标签页，另开标签页取 Steam 和 Notion 的值。先熟悉保存方法，再按表格从上往下操作。

#### 添加仓库密钥

1. 在**自己仓库顶部**点 **Settings（设置）**，左侧找到 **Secrets and variables（密钥和变量）→ Actions**。这里和右上角头像里的个人设置是两个入口。
2. 选 **Secrets（密钥）** 标签，在 **Repository secrets（仓库密钥）** 区点 **New repository secret（新建仓库密钥）**。不要选同页的 Variables 或 Environment secrets。
3. **Name（名称）** 填表中密钥名，**Secret（值）** 填自己查到的值。例如 `STEAM_ID64` 对应你的 17 位 Steam ID。每次只填一个值，不带引号、等号、空格或说明文字。
4. 点 **Add secret（添加密钥）**。保存后列表只显示名称。要改值时，点该行的铅笔图标，重新粘贴完整值并点 **Update secret（更新密钥）**。见 [GitHub 密钥说明](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)。

<a href="images/25.png"><img src="images/25.png" width="100%" alt="进入仓库 Settings，左侧选择 Secrets and variables 下的 Actions，右侧选择 New repository secret"></a>

这里展示了保存完毕的状态。首次打开时，**Repository secrets** 下面没有这八行很正常。按名称核对，不用调整排列顺序。

| 顺序 | GitHub 仓库密钥名 | 值从哪里来 |
| --- | --- | --- |
| 1 | `STEAM_ID64` | [Steam 账户明细](#找到-steam-账号和密钥)中的 17 位数字 |
| 2 | `STEAM_API_KEY` | Steam Web API 页面上的 Key |
| 3 | `NOTION_API_KEY` | [Steam 同步写入](../NOTION.md#创建同步用的连接)的读写令牌 |
| 4 | `NOTION_GAME_DATA_SOURCE_ID` | A「游戏数据总览」的数据源 ID，[逐表复制方法](../NOTION.md#复制数据源-id) |
| 5 | `NOTION_PLAYTIME_DATA_SOURCE_ID` | B「游戏时长记录」的数据源 ID |
| 6 | `NOTION_SYNC_LOG_DATA_SOURCE_ID` | C「更新记录」的数据源 ID，开启微信日报时 Cloudflare 也会用到它 |
| 7 | `NOTION_PERIOD_DATA_SOURCE_ID` | D「月度年度统计」的数据源 ID |
| 8 | `NOTION_SUMMARY_DATA_SOURCE_ID` | E「月度年度总结」的数据源 ID |

### 找到 Steam 账号和密钥

1. 用要记录游戏的账号登录 [Steam 账户明细](https://store.steampowered.com/account/)，找账户名称下方 **Steam ID** 后的 17 位数字。好友代码、登录用户名和昵称都不能代替它。如果个人资料网址是 `/profiles/数字`，也可核对这串数字。[Steam 官方查找方法](https://help.steampowered.com/en/faqs/view/2816-BE67-5B69-0FEC) 立即保存到清单第 1 项。
2. 打开 [Steam Web API 密钥页面](https://steamcommunity.com/dev/apikey)。已有 **Key** 就直接保存到第 2 项，不要撤销正在使用的密钥。首次注册在 **Domain Name** 填上面准备的主机名。
3. 阅读 [Steam Web API 使用条款](https://steamcommunity.com/dev/apiterms)，同意后点 **Register（注册）**，按页面提示完成账号验证或手机确认。复制 **Key** 后面的字符串，立即存到第 2 项。密钥只需放在 GitHub，Cloudflare 无需读取 Steam 数据。若页面提示账号无权申请，先处理 Steam 的账号限制，不要借用他人的密钥。[Steam 密钥说明](https://partner.steamgames.com/doc/webapi_overview/auth)
4. 如果稍后发现游戏数异常少、时长全空，先核对上述两项是否属于同一账号。再到 **Steam 个人资料 → 编辑个人资料 → 隐私设置** 检查「游戏详情」和「总游戏时间」的可见性。更改前请了解[隐私设置的影响](https://help.steampowered.com/en/faqs/view/588C-C67D-0251-C276)。

### 在 Notion 准备连接和数据源

1. 在浏览器新标签页打开[Notion 授权与取值图解](../NOTION.md#创建同步用的连接)。创建 `Steam 同步写入` 连接，授予读取、插入和更新权限，保存读写令牌到第 3 项。
2. 在自己的副本授权 A～E。按[管理数据源 → 拷贝数据源 ID](../NOTION.md#复制数据源-id)逐表取值，依次保存到第 4～8 项。**C 是更新记录，F 游戏类别不填。**
3. 回到仓库刷新列表，核对 8 项名称。每个 ID 都应取自自己的原表。这里无需添加 `GITHUB_TOKEN` 或展板工具的专用密钥。

### 运行并检查初始化

> [!IMPORTANT]
> 这次会写入自己的 Notion。请确认 A 里还没有 Steam 游戏页，B～E 为空，F 的 22 个预设类别可以保留。超过 3,000 款游戏建议先看[容量实测](../DESIGN.md#容量实测)。

1. 打开自己仓库的 **Actions → Steam to Notion Sync**。确认没有 **Queued（排队中）** 或 **In progress（运行中）** 的任务。
2. 点列表右上方 **Run workflow（运行工作流）**，分支选 `main`，日期输入框 `sync_date` **留空**，点面板里的绿色 **Run workflow** 确认一次。等几秒再刷新列表，不要反复点击。[GitHub 手动运行说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)

<a href="images/26.png"><img src="images/26.png" width="100%" alt="Steam to Notion Sync 的 Run workflow 面板，选择 main，sync_date 留空"></a>

新仓库没有图中那些历史任务。左侧请选择 **Steam to Notion Sync**。复制模板后无需运行「Notion 展板工具」。

**等运行结束，再核对下面三项。**

1. 点击列表最上方的新运行，进入左侧 **sync**，展开 **Run sync（执行同步）**。第一次可能需要较长时间，可以关掉网页稍后回来查看。黄色表示还没结束，绿色对勾表示脚本完成，红叉则展开失败的步骤，查看末尾几行。
2. 打开 Notion「更新记录」。应能看到 `Mode = Initial`、`Status = Success`、`ErrorNum = 0`。运行中可短暂显示 `Running`。首次 `NotionGameNum` 应为 0，它统计写入前已有的 Steam 游戏页，不计手工页。此时 B「游戏时长记录」为空很正常，下一次跨天同步才会记录新增分钟。**手动运行不会发微信。**
3. 查看 A「游戏数据总览」是否有自己的游戏，挑两款熟悉的对照累计分钟。日志中搜索 `Steam games owned=`，看已拥有和合并后的游戏数量（`merged`）是否合理。近期家庭共享游戏可能让结果和 Steam 客户端略有差异。

<a href="images/27.png"><img src="images/27.png" width="100%" alt="更新记录示例，最下面 Index 1 的 Mode 是 Initial，Status 是 Success，ErrorNum 为 0"></a>

看图中最下面第 1 条。首次只会有 `Initial`，上面的 `Daily` 和 `SameDayRepeat` 是之后运行留下的记录。游戏数因人而异。

**如果几百款游戏只出现几款，即使是绿色也先不要开定时。** 检查账号、密钥和游戏详情可见性。初始化要求已拥有和近期游玩两个接口均返回有效数据。若出现 `Steam owned library` 或 `Steam recent library` 的重试提示，请先核对相应接口。已写入的初始化记录会影响下一次记账，切勿为了重试清空记录。其他错误按[常见问题](../MAINTENANCE.md#常见问题与维护)或[中断恢复说明](../RECOVERY.md#出错后怎么处理)处理。

**手动同步到这里就完成了。** 可以先[逛逛展板](../dashboard/START.md#首页怎么玩)。希望每天自动同步，继续下面的步骤。

## 准备 Cloudflare 和触发权限

打开刚才创建的 Worker，保持这个标签页。没有建过的用户先[创建一个空白 Worker](#登录-cloudflare)。接下来只用同一个生产环境。Worker 按时触发 GitHub，GitHub 运行同步程序并写入 Notion。

### 不用微信

**只想每天同步，在下面的表里填第 1、2 项就够了。** 不需要注册 Server酱或创建 Notion 日报只读连接。Worker 触发后就结束，不核对结果、不自动补跑、不发消息。你可以在 GitHub Actions 和 Notion 的 C「更新记录」查看结果。

**想收微信日报并开启结果检查、自动补跑**，再把第 3～5 项一起填好。符合条件时，Worker 会为失败的同步请求一次补跑。

> [!IMPORTANT]
> 不用微信时，Worker 里的 `NOTION_MONITOR_TOKEN`、`NOTION_SYNC_LOG_DATA_SOURCE_ID`、`SERVERCHAN_SENDKEY` 三项都留空。只漏掉 SendKey 时，Worker 仍会尝试触发 GitHub，随后报配置错误。先查运行结果，避免重复触发。**GitHub 里的 8 个仓库密钥全部保留**，包括同名的 C 表 ID。

## 配置生产环境变量

以下变量都填在同一个 Worker 的 **生产（Production）** 环境。只定时填前 2 行，带微信日报填前 5 行。第一次可跳过第 6～9 行。

1. 在页面顶部确认项目名为 `steam-to-notion-scheduler`，环境为 **生产（Production）**。点击顶部标签栏的 **设置（Settings）**。
2. 找到 **运行时变量和密钥（Runtime Variables and Secrets，部分界面为 Variables and Secrets）**，确认该栏选中 **生产（Production）**。旁边的 **预览基础（Preview base）** 用于预览环境。
3. 点这一栏右侧的 **＋ 添加变量（Add variable / Add）**。下方 **绑定（Bindings）** 区域的 **＋ 添加绑定（Add binding）** 用于连接其他资源，这里可以留空。
4. 对照下表选择类型，复制英文名称和值。一次只能加一项时，保存后回到同一栏继续。只粘贴值本身，不加引号、等号和 `Bearer ` 前缀。

| 顺序 | 名称 | 类型 | 填什么 | 用途 |
| --- | --- | --- | --- | --- |
| 1 | `GITHUB_REPOSITORY` | 文本 Text | 自己的 `所有者/仓库名`，例如 `LinExample/Steam_to_Notion` | 定位自己的 Fork |
| 2 | `GITHUB_TOKEN` | 密钥 Secret | [GitHub 细粒度个人访问令牌](#为自己的仓库创建令牌) | 触发同步和查看运行状态 |
| 3 | `NOTION_MONITOR_TOKEN` | 密钥 Secret | [Steam 日报只读](#启用微信日报与自动补跑) 的令牌 | 读取 C，保留写入令牌在 GitHub |
| 4 | `NOTION_SYNC_LOG_DATA_SOURCE_ID` | 密钥 Secret | [C「更新记录」的数据源 ID](../NOTION.md#复制数据源-id) | 找到当天的同步结果 |
| 5 | `SERVERCHAN_SENDKEY` | 密钥 Secret | [Server酱 Turbo](https://sct.ftqq.com/) 的完整 `SCT` 开头的 SendKey | 给绑定的微信发日报 |
| 6 | `CHECK_DELAY_MINUTES` | 选填 · 文本 Text | 1～12 之间的整数，默认 10 | 开启日报后，触发到检查的等待时间 |
| 7 | `CF_ACCOUNT_ID` | 选填 · 密钥 Secret | Cloudflare 账户 ID，32 位十六进制字符 | [显示定时规则](#在状态页显示定时规则)，这三项一起填 |
| 8 | `CF_WORKER_NAME` | 选填 · 文本 Text | Worker 名称，例如 `steam-to-notion-scheduler`，无需域名 | 显示定时规则 |
| 9 | `CF_SCHEDULES_TOKEN` | 选填 · 密钥 Secret | [Cloudflare 只读令牌](#在状态页显示定时规则) | 显示定时规则 |

<a href="images/31.png"><img src="images/31.png" width="100%" alt="生产环境的运行时变量和密钥列表，右上角添加变量，下面的绑定区域留空"></a>

截图里变量的排列顺序和表格不同。顶部三个 `CF_` 变量只用来在状态页上显示定时规则。先把自己 Fork 的 `所有者/仓库名` 保存到第 1 项。下面每拿到一个值，就在同一栏保存。用密钥类型保存 ID 可避免在控制台直接显示。

### 为自己的仓库创建令牌

保留 Cloudflare 标签页。另开一页，登录有权运行该工作流的 GitHub 账号，打开[新建细粒度个人访问令牌](https://github.com/settings/personal-access-tokens/new)。也可以从右上角头像进入 **Settings（设置）→ Developer settings（开发者设置）→ Personal access tokens（个人访问令牌）→ Fine-grained tokens（细粒度令牌）→ Generate new token（生成新令牌）**。

<a href="images/29.png"><img src="images/29.png" width="100%" alt="GitHub 个人设置中的 Fine-grained tokens，右上角是 Generate new token"></a>

首次创建时，列表可以是空的。点击 **Generate new token**，对照下表设置。

| 界面字段 | 怎么填 |
| --- | --- |
| Token name（令牌名称） | `cloudflare-steam-to-notion` |
| Expiration（有效期） | 选一个合适的有效期并设好更换提醒。组织仓库以组织策略为准。 |
| Resource owner（资源所有者） | 选择自己 Fork 的所有者，例如 `LinExample` |
| Repository access（仓库访问范围） | **Only select repositories（仅选定的仓库）** |
| Selected repositories（已选仓库） | 仅选自己 Fork 后的仓库，改过名时选新的仓库名 |
| Permissions（权限） | 点击 **Add permissions（添加权限）**，在 **Repository permissions（仓库权限）** 中搜索 **Actions**，设为 **Read and write（读写）** |
| Metadata（元数据） | 保留 GitHub 自动附加的 **Read-only（只读）** |
| 其余权限 | Contents（仓库内容）、Workflows（工作流文件）、Secrets（密钥）和账号权限均保留默认值 |

确认权限摘要，点击 **Generate token（生成令牌）**，令牌只显示一次，立即复制到 Worker 的第 2 项 `GITHUB_TOKEN`。请设好到期前的更换提醒，代码、配置文件和 Git 提交中都不放令牌。GitHub 的 Actions 写权限还可管理该仓库的其他工作流，因此务必核对仓库选择范围。[令牌说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) · [有效期说明](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/github-credential-types) · [接口所需权限](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)

**不用微信的用户可以跳过下一节。** 点 **部署（Deploy）** 保存前两项，确认生产环境列出了自己的仓库名和已加密的令牌，然后直接[替换示例代码并发布](#替换示例代码并发布)。

### 启用微信日报与自动补跑

**先准备只读连接。**

1. 回到 [Notion 开发者门户](https://app.notion.com/developers/connections)，按[创建同步连接](../NOTION.md#创建同步用的连接)的前两步，新建名为 `Steam 日报只读` 的连接。在 **Configuration → Capabilities** 中只保留 **Read content（读取内容）** 并保存。此处只改新连接。不要替换 GitHub 里的 `NOTION_API_KEY`，也不要修改 `Steam 同步写入` 的权限。
2. 在新连接的 **Content access → Edit access** 中只授权自己副本的 C「更新记录」。复制这把只读令牌，按生产配置表第 3 行保存，供 Worker 核对同步结果。
3. [重新复制 C 的数据源 ID](../NOTION.md#复制数据源-id)，按总表第 4 行保存，与 GitHub 中的 C 指向同一张表。

**再绑定收消息的微信。**

1. 在电脑上打开 [Server酱 Turbo](https://sct.ftqq.com/)，用**最终收日报的微信**扫码登录。如提示绑定或关注服务号（例如「方糖Connect」），在微信里完成，回到网页确认绑定成功。
2. 打开 **消息通道**，确认默认通道中勾选了**微信服务号**，有保存按钮时点保存。想看到通知横幅，可在微信里打开该服务号的设置，检查是否开启了消息免打扰。参见[通道设置](https://sct.ftqq.com/docs/getting-started/channels/)。
3. 打开 **SendKey** 页面，点复制。确认以大写 `SCT` 开头，按生产配置表第 5 行保存。Server酱³ 的 `sctp` 密钥和这里不通用。[获取 SendKey](https://sct.ftqq.com/docs/getting-started/sendkey/)

**保存并检查**　点击 **部署（Deploy）**，确认生产列表里有自己的仓库名和 4 个显示为已加密的值。核对英文全名，特别是图里显示不全的 `NOTION_SYNC_LOG_DATA_SOURCE_ID`。如还有待部署的更改，再点 **部署**。[创建 Worker](https://developers.cloudflare.com/learning-paths/workers/get-started/first-worker/) · [文本变量](https://developers.cloudflare.com/workers/configuration/environment-variables/) · [密钥](https://developers.cloudflare.com/workers/configuration/secrets/)

## 替换示例代码并发布

1. 回到 **概述（Overview）**，点击右上角 **编辑代码（Edit code）**，选中左侧原来的入口文件（通常叫 `worker.js`）。
2. 在**自己仓库的 `main` 分支**打开 `cloudflare` 文件夹里的 [worker.js](worker.js)，点代码右上角 **Copy raw file（复制原始文件内容）**。回到 Cloudflare，先点进编辑区域，再按 `Ctrl+A` 全选旧代码、`Ctrl+V` 粘贴覆盖（Mac 用 `⌘A`、`⌘V`）。只粘贴文件内容，不用改变量名或填入任何密钥。
3. 修改代码后点 **部署（Deploy）**，确认发布到生产环境。可在顶部 **部署（Deployments）** 标签查看最新版本。
4. 在编辑器右侧打开 **预览（Preview）**，路径用 `/`。部署后也可从概述页点击 **访问（Visit）** 查看生产环境。打开和刷新状态页只会读取状态，不会启动同步。

<a href="images/32.png"><img src="images/32.png" width="100%" alt="左侧是 worker.js 入口，右侧预览状态页，部署按钮在右上角"></a>

### 如何看状态页

生产网址默认可被知道地址的人打开。页面可见仓库名、最近运行摘要、日报设置情况和可选的定时信息，不会显示令牌。**请勿把这个网址当作私人后台。**

点击 **仓库 · main** 旁的链接，确认打开的是自己 Fork 的 **Actions → Steam to Notion Sync**。若跳到了上游仓库，请检查 `GITHUB_REPOSITORY` 和令牌授权范围。

先看是否显示 **已连接 GitHub**，再看 **微信日报** 一栏。

| 显示内容 | 下一步 |
| --- | --- |
| 未启用 | 只做定时同步时，这是正常状态。继续设置触发时间 |
| 触发后 10 分钟检查 | 日报配置格式通过检查。调整过等待时间时会显示你设置的分钟数 |
| 配置未完成 | 回到[生产环境变量](#配置生产环境变量)检查第 3～5 项和等待时间。不用微信时移除第 3～5 项，重新部署 |

刷新页面不会触发同步或试发微信。图中「Cloudflare 定时」是[可选显示项](#在状态页显示定时规则)，首次设置时没有这一行也正常。[状态页各项含义](../MAINTENANCE.md#读取状态页)

## 设置或修改自己的触发时间

**建议选你通常已经退出游戏、还没有开始第二天游玩的时刻。** 例如你一般凌晨 2 点睡、早上 8 点起，可以选北京时间 05:20。下文默认北京时间（UTC+8），住在其他地区可直接查[当地时间换算表](#在其他时区设置触发时间)。尽量避开北京时间零点，给排队、同步和可能的补跑留出时间。

### 确认只有一个定时来源

默认仓库的两个工作流都由 `workflow_dispatch` 触发。Cloudflare 只调用 **Steam to Notion Sync**，不会调用 **Notion 展板工具**。保持同步工作流启用，并且只在 Cloudflare 设置一条每日规则。如果曾配置 GitHub 定时，请先按[切回 Cloudflare](../github-schedule/README.md#切回-cloudflare)移除它。

1. 打开 **设置（Settings）**，向下查找 **触发器（Triggers）→ Cron 触发器（Cron Triggers）**。如果页面显示 **触发事件（Trigger Events）**，点击该栏的 **添加（Add）**，再选 **Cron 触发器（Cron Trigger）**。
2. 如果已有规则，点 **编辑（Edit）**。只看到垃圾桶时，先抄下旧规则，确认没有任务在运行，删除这条再添加新规则。首次添加时选择 **自定义（Custom）** 或切换到 **Cron 表达式（Cron expression）**。
3. Cloudflare 使用 **UTC**。每天运行一次的格式为 `分钟 UTC小时 * * *`。北京时间的小时数减 8，结果小于 0 时加 24，分钟照填。下面只列换算示例。

| 希望触发的北京时间 | 对应的 UTC 时间 | Cloudflare Cron 示例 |
| --- | --- | --- |
| 每天 02:15 | 前一天 18:15 | `15 18 * * *` |
| 每天 05:20 | 前一天 21:20 | `20 21 * * *` |
| 每天 09:10 | 当天 01:10 | `10 1 * * *` |

<a href="images/33.png"><img src="images/33.png" width="100%" alt="设置中的触发事件，添加 Cron 触发器，选择 Cron 表达式，查看预计执行时间 UTC"></a>

图中已存在一条规则。初次添加时，点「触发事件」下面的「＋ 添加」，避开上方的 CI/CD 令牌。复制一个符合自己作息的表达式，保留五段和空格，不要加引号。点 **保存（Save）** 或 **添加（Add）**，再查看规则列表，确认只保留一个每日触发时间。这里的星号代表不限制日期、月份和星期。若规则为 `20 21 * * *`，控制台按 UTC 显示的 `At 09:20 PM` 即北京时间次日 05:20。核对「下次」先看时区标注。规则更新可能需要最多约 15 分钟生效。[Cloudflare Cron 文档](https://developers.cloudflare.com/workers/configuration/cron-triggers/)

### 在其他时区设置触发时间

**只想和北京时间 05:20 同时运行**，无论住在哪里，都用 `20 21 * * *`。**想在自己当地的 05:20 运行**，按下表选一条。表中「前一天」相对于当地日期。

| 当地每天 05:20 | 对应 UTC | 填入 Cloudflare 的 Cron | 对应北京时间 |
| --- | --- | --- | --- |
| 北京（UTC+8） | 前一天 21:20 | `20 21 * * *` | 05:20 |
| 东京（UTC+9） | 前一天 20:20 | `20 20 * * *` | 04:20 |
| 新德里（UTC+5:30） | 前一天 23:50 | `50 23 * * *` | 07:50 |
| 伦敦（冬令时 / 夏令时） | 05:20 / 04:20 | `20 5 * * *` / `20 4 * * *` | 13:20 / 12:20 |
| 纽约（冬令时 / 夏令时） | 10:20 / 09:20 | `20 10 * * *` / `20 9 * * *` | 18:20 / 17:20 |
| 洛杉矶（冬令时 / 夏令时） | 13:20 / 12:20 | `20 13 * * *` / `20 12 * * *` | 21:20 / 20:20 |
| 悉尼（冬令时 / 夏令时） | 前一天 19:20 / 前一天 18:20 | `20 19 * * *` / `20 18 * * *` | 03:20 / 02:20 |

- **其他城市或时刻**　用当地时间减去当地当天的 UTC 偏移量。新德里 05:20 减去 5 小时 30 分钟，得到前一天 23:50，先填分钟再填小时。纽约冬令时是 UTC−5，05:20 加 5 小时得到 10:20。每天都运行时，跨日也保留最后三个星号。
- **有夏令时的地区**　[Cloudflare Cron 按 UTC 运行](https://developers.cloudflare.com/workers/configuration/cron-triggers/)。如果要固定当地钟点，换季时编辑原规则，按当前偏移量换算。只保留一条，别同时添加冬夏两条。保存后在控制台核对下次触发时间。
- **日历记在哪天**　改 Cron 只会改变采样时刻。Worker 状态页和日报按北京时间显示，初始化后每天首次同步把新增分钟记到**北京时间的前一天**。例如东京周一 00:30 还是北京周日 23:30，若为北京周日首次同步，新增分钟会记到周六。改在东京周一 05:20 触发，就是北京周一 04:20，首次同步会记到周日。当前没有切换记账时区的配置。

已经决定用 GitHub 自带定时器的用户，按[当地时区设置](../github-schedule/README.md#在其他时区运行)，无需再添加 Cloudflare 规则。

## 确认第一次自动同步

**等下一次自然触发。** 先看自己仓库的 **Actions → Steam to Notion Sync** 是否在预定时刻附近出现成功的运行。Worker 调用的是 `workflow_dispatch`，界面可能显示 **Manually run（手动运行）**。再看 Notion 的 C「更新记录」，按北京时间找到当天首次的 `Daily` 或 `Initial`，应为 `Success` 且 `ErrorNum = 0`。同一天已记过账时，本次会显示 `SameDayRepeat`，不会再记一次时长。

**不用微信，核对到这里就完成了。** 如有异常，按[日志和运行记录](../MAINTENANCE.md#微信没有收到)核对。正常后可以[逛逛展板](../dashboard/START.md#首页怎么玩)。

### 读懂微信消息

如果启用了日报，例如设在北京时间 05:20，默认等 10 分钟，约 05:30 看微信。允许有少量排队或网络延迟。手动运行 GitHub 和刷新 Worker 首页都无法测试整条通知流程。

<a href="images/35.png"><img src="images/35.png" width="365" alt="微信方糖 Connect 的通知卡片，点击左下角查看详情"></a>

图中是「已记账」提醒，点开查看详情后再判断是否需要核查。正常日报如「同步成功 05:20，新增 2 条」表示当日首次每日快照的记录时间为 05:20，新增两条时长明细。它和微信送达时间、入库游戏数都可能不同。微信卡片可能只显示标题，点「查看详情」可找到 GitHub 链接。若今天初始化后又刷新一次，日报显示「初始化完成」也符合预期。

**收到「GitHub 已受理补跑」时**，点进微信详情查看 GitHub，等补跑结束后再查 Notion 的状态。不要立刻手动再跑一次。其他异常请看[如何安全恢复](../RECOVERY.md#出错后怎么处理)。

首次没有收到消息时，先看[从触发到微信的排查顺序](../MAINTENANCE.md#微信没有收到)，避免重复运行。

[修改时间或更换令牌](../MAINTENANCE.md) · [了解各个展板](../dashboard/START.md#首页怎么玩) · [生成游戏年鉴](../dashboard/START.md#生成游戏年鉴)

## 选配功能

### 展板工具专用密钥

<details>
<summary>第一次同步请跳过。生成年鉴或自行建库时才展开</summary>

在同一个仓库的 Repository secrets 中添加专用连接和本次任务的目标页。只需要一项页面链接，使用 Notion 目标页右上角的「复制链接」。这些配置仅供手动运行的「Notion 展板工具」使用。

| 名称 | 什么时候填 | 取值 |
| --- | --- | --- |
| `NOTION_DASHBOARD_API_KEY` | 所有展板工具操作 | [另建一个读写连接](../NOTION.md#创建同步用的连接)，按[本次任务](../dashboard/START.md#准备专用连接和位置)给目标页和所需原表授权。保留日常同步连接的权限不变 |
| `NOTION_REPORT_PAGE` | 生成游戏年鉴 | 自己的「年度报告」页面链接 |
| `NOTION_DASHBOARD_PARENT_PAGE` | 新建六表和展板、只建六表、用已有表另装展板 | 放置结果的普通页面链接。新建表时选独立空白页 |

生成游戏年鉴、用已有表另装展板会复用[GitHub 密钥清单](#核对-github-的密钥清单)里的 A、B、D、E 四项 ID。新建六表只需专用令牌和目标页。不要为试装覆盖日常同步的 ID。填好后[回到展板工具预览和执行](../dashboard/START.md#预览和执行)。完成后可移除本次专用密钥和授权。

</details>

### 在状态页显示定时规则

<details>
<summary>可选，只希望定时运行可以跳过</summary>

**可选。** 不启用也能按时触发。启用此项后，每次打开或刷新页面都会[查询该 Worker 的当前 Cron 规则](https://developers.cloudflare.com/api/workers/scripts/schedules/methods/get/)。公开网址的访客也能看到仓库、运行记录摘要和定时规则。页面不显示密钥。

1. 在 [Workers 和 Pages（Workers & Pages）](https://dash.cloudflare.com/) 的 **账户详细信息（Account Details）** 复制 **账户 ID（Account ID）**，再记下生产 Worker 的名称。[查找账户 ID](https://developers.cloudflare.com/fundamentals/account/find-account-and-zone-ids/)
2. 打开 **管理账户（Manage account）→ 账户 API 令牌（Account API tokens）→ 创建令牌（Create token）**。新版界面可从 **管理账户 → 设置（Settings）→ 账户设置（Account settings）** 进入「账户 API 令牌」。
3. 在 **权限策略（Permission policies）** 选择 **从头开始（Start from scratch）**。范围选 **指定 Workers（Specified Workers）**，只选此 Worker。权限选 **Individual Workers → Metadata Read-only（仅读取元数据）**。该权限也能读取此 Worker 的日志和指标，请妥善保管。点 **检查令牌（Review token）→ 创建令牌（Create token）**，复制令牌。[创建账户令牌](https://developers.cloudflare.com/fundamentals/api/get-started/account-owned-tokens/) · [Worker 权限范围](https://developers.cloudflare.com/workers/authorization/workers/)
4. 回到[生产配置总表](#配置生产环境变量)，补齐最后三行并部署。

**Cloudflare 定时** 一栏会把每日单一时刻换算为北京时间，鼠标悬停可看 UTC 原式。复杂规则直接显示 UTC 原式，多条规则分行展示。未添加这三项时整行隐藏。显示「未设置」表示查到的规则列表为空，请[添加一条 Cron](#设置或修改自己的触发时间)。显示「读取失败」时检查令牌权限、有效期和 Worker 名称。读取失败只影响展示，定时触发不使用这三项配置。

</details>
