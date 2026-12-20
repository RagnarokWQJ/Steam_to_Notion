# 从零部署 Steam 同步和微信日报

[项目首页](../README.md) · [Notion 手动建表](../NOTION.md) · [老用户升级](#同步上游更新) · [常见问题](#常见问题与维护) · [同步失败后怎么办](../RECOVERY.md#出错后怎么处理)

## 第一次部署

准备一台能上网的电脑、邮箱、要统计的 Steam 账号和接收消息的微信。GitHub、Notion、Cloudflare 和 Server酱账号可以边做边注册。只用浏览器，整段复制一次现成的 Worker 代码即可。以后电脑关机也能运行。

| 顺序 | 做什么 | 做完应能看到 |
| --- | --- | --- |
| 1 | [创建 GitHub 副本、设置 Steam、在 Notion 手动建表](#创建并配置自己的-fork) | 自己仓库里有 8 个密钥，简化版有 6 个 |
| 2 | [首次手动同步](#首次手动同步) | 游戏总表有自己的游戏，更新记录为 `Initial / Success` |
| 3 | [创建 Cloudflare Worker](#登录-cloudflare) 和 [GitHub 令牌](#为自己的仓库创建令牌) | 有一个 Worker，令牌只授权给自己的仓库 |
| 4 | [配置生产环境和微信](#配置生产环境变量)，[粘贴并发布代码](#替换示例代码并发布) | 生产环境有 5 项配置，状态页显示自己的仓库和检查间隔 |
| 5 | [设定每天的触发时间](#设置或修改自己的触发时间) | 生产环境下有且仅有一条每日规则 |
| 6 | [确认第一次自动同步](#确认第一次自动同步) | GitHub、Notion 和微信三处对得上 |

**已经有数据的用户**，请先看[同步上游更新](#同步上游更新)。只用 GitHub 定时的旧 Fork 合并新版后会停止自动运行，请提前准备好切换方式。若只是要给现有 Worker 加微信，可以直接去[启用微信日报与自动补跑](#启用微信日报与自动补跑)，再核对代码版本。

> **先区分三个位置。** GitHub 仓库存放程序，Actions 负责在云端运行它。Notion 保存游戏数据，当前需要[手动建表](../NOTION.md)。Cloudflare Worker 负责定时触发、检查结果和发送通知。全程使用自己的账号。公开 Fork 的[运行日志](https://docs.github.com/en/actions/how-tos/monitor-workflows/use-workflow-run-logs)会显示时间、条数、计划编号、操作序号和异常周期。旧版日志可能还有具体游戏信息。请先确认能接受这个可见范围，密钥只填在指定的密钥框里。

## 准备自己的仓库和数据

### 创建并配置自己的 Fork

1. 打开 [GitHub 注册](https://github.com/signup)，按提示填写邮箱、密码、用户名并完成验证。已有账号直接[登录](https://github.com/login)。
2. 打开[项目原仓库](https://github.com/RagnarokWQJ/Steam_to_Notion)，点击右上方 **Fork（创建自己的仓库副本）**。在 **Owner（所有者）** 选择自己的账号，保留仓库名和 **Copy the main branch only（仅复制 main 分支）**，点 **Create fork（创建副本）**。如果已经有副本，直接打开原来的那份。
3. 确认页面左上角是 **自己的用户名 / 仓库名**，下面小字有 **forked from**。例如网址是 `https://github.com/LinExample/Steam_to_Notion`，后面就用 `LinExample/Steam_to_Notion`。改过仓库名时按实际网址填写。`LinExample` 只是示例。建议把**自己仓库的首页**加入书签。
4. 在自己的 **Code（代码）** 页确认分支为 `main`，能看到 `cloudflare` 文件夹和 `sync_plan.py`。点 **Actions（工作流）**，首次使用时阅读提示并点击 **I understand my workflows, go ahead and enable them（我了解工作流，继续启用）**。选左侧 **Steam to Notion Sync**，如有 **Enable workflow（启用工作流）** 就点一下。此时先不点 **Run workflow**。

找不到仓库级 **Settings** 或 **Actions** 时，先确认网址中的用户名，再看顶部菜单最右边的 **…**。不用下载 ZIP、安装 Git、修改源文件或启用保活。[GitHub 创建 Fork](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/fork-a-repo) · [启用工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

### 添加仓库密钥

以下操作每拿到一个值就做一次。建议保留这个浏览器标签页，另开标签页获取各项值。

1. 在**自己仓库顶部**点 **Settings（设置）**，左侧找到 **Secrets and variables（密钥和变量）→ Actions**。这里和右上角头像里的个人设置是两个入口。
2. 选 **Secrets（密钥）** 标签，在 **Repository secrets（仓库密钥）** 区点 **New repository secret（新建仓库密钥）**。不要选同页的 Variables 或 Environment secrets。
3. **Name（名称）** 填英文配置名，例如 `STEAM_ID64`。**Secret（值）** 填你自己的 17 位数字。每次只填一个值，不带引号、等号、空格或说明文字。
4. 点 **Add secret（添加密钥）**。保存后列表只显示名称。要改值时，点该行的铅笔图标，重新粘贴完整值并点 **Update secret（更新密钥）**。见 [GitHub 密钥说明](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)。

### 找到 Steam 账号和密钥

1. 用要记录游戏的账号登录 [Steam 账户明细](https://store.steampowered.com/account/)，找账户名称下方 **Steam ID** 后的 17 位数字，按上面的方法保存为 `STEAM_ID64`。好友代码、登录用户名和昵称都不能代替它。如果个人资料网址是 `/profiles/数字`，也可核对这串数字。[Steam 官方查找方法](https://help.steampowered.com/en/faqs/view/2816-BE67-5B69-0FEC)
2. 打开 [Steam Web API 密钥页面](https://steamcommunity.com/dev/apikey)。已有 **Key（密钥）** 时复制现有值，避免撤销正在使用的密钥。首次注册时，在 **Domain Name（域名）** 填与自己项目关联的域名。若还没有域名，可先按下文[登录 Cloudflare](#登录-cloudflare)并[创建空白 Worker](#创建空白-worker)，取其实际地址中的主机名，例如 `steam-to-notion-scheduler.你的子域名.workers.dev`，去掉 `https://` 和末尾的斜杠。不要照抄示例或填作者的域名。此时先不加定时器。
3. 阅读 [Steam Web API 使用条款](https://steamcommunity.com/dev/apiterms)，同意后点 **Register（注册）**，按页面提示完成账号验证或手机确认。复制 **Key** 后面的字符串，保存到 GitHub 的 `STEAM_API_KEY`。密钥只需放在 GitHub，Cloudflare 无需读取 Steam 数据。若页面提示账号无权申请，先处理 Steam 的账号限制，不要借用他人的密钥。[Steam 密钥说明](https://partner.steamgames.com/doc/webapi_overview/auth)
4. 如果稍后发现游戏数异常少、时长全空，先核对上述两项是否属于同一账号。再到 **Steam 个人资料 → 编辑个人资料 → 隐私设置** 检查「游戏详情」和「总游戏时间」的可见性。更改前请了解[隐私设置的影响](https://help.steampowered.com/en/faqs/view/588C-C67D-0251-C276)。

### 在 Notion 手动建表

另开标签页，照着 **[Notion 手动建表指南](../NOTION.md)** 逐列建表、创建读写连接，复制每张表的**数据源 ID**。第一次推荐五张表。已有用户保留原表和记录。完成后回到本页，对照下一张表检查 GitHub 密钥。

## 首次手动同步

### 核对 GitHub 的密钥清单

| GitHub 仓库密钥名 | 值从哪里来 |
| --- | --- |
| `STEAM_ID64` | [Steam 账户明细](#找到-steam-账号和密钥)中的 17 位数字 |
| `STEAM_API_KEY` | Steam Web API 页面上的 Key |
| `NOTION_API_KEY` | [Steam 同步写入](../NOTION.md#创建同步用的连接)的读写令牌 |
| `NOTION_GAME_DATA_SOURCE_ID` | [游戏总表的数据源 ID](../NOTION.md#复制数据源-id) |
| `NOTION_PLAYTIME_DATA_SOURCE_ID` | 时长记录的数据源 ID |
| `NOTION_SYNC_LOG_DATA_SOURCE_ID` | 更新记录的数据源 ID，稍后在 Cloudflare 再填一次 |
| `NOTION_PERIOD_DATA_SOURCE_ID` | 月度年度统计的数据源 ID，三表方案略过 |
| `NOTION_SUMMARY_DATA_SOURCE_ID` | 月度年度总结的数据源 ID，三表方案略过 |

**确认名称都有、每个 ID 来自不同的表。** 五表共 8 项，三表共 6 项，略过的两项不用创建。这个列表里无需添加 `GITHUB_TOKEN`。

### 运行并检查初始化

> **这一步会真实写入 Notion。** 仅首次建立 Steam 基准时需要初始化。游戏总表可保留[手工游戏或草稿](../NOTION.md#a-游戏总表)，其余已配置的表须为空。已有正常记录的用户可[继续配置 Cloudflare](#登录-cloudflare)，白天主动运行可能让今天刚玩的分钟被记到昨天。

1. 打开自己仓库的 **Actions → Steam to Notion Sync**。确认没有 **Queued（排队中）** 或 **In progress（运行中）** 的任务。
2. 点列表右上方 **Run workflow（运行工作流）**，分支选 `main`，日期输入框 `sync_date` **留空**，点面板里的绿色 **Run workflow** 确认一次。等几秒再刷新列表，不要反复点击。[GitHub 手动运行说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
3. 点击列表最上方的新运行，进入左侧 **sync**，展开 **Run sync（执行同步）**。第一次可能需要较长时间，可以关掉网页稍后回来查看。黄色表示还没结束，绿色对勾表示脚本完成，红叉则展开失败的步骤，查看末尾几行。
4. 打开 Notion「更新记录」。应能看到 `Mode = Initial`、`Status = Success`、`ErrorNum = 0`。运行中可短暂显示 `Running`。首次 `NotionGameNum` 应为 0，它统计写入前已有的 Steam 游戏页，不计手工页。此时「时长记录」为空很正常，下一次跨天同步才会记录新增分钟。**手动运行不会发微信。**
5. 查看「游戏总表」是否有自己的游戏，挑两款熟悉的对照累计分钟。日志中搜索 `Steam games owned=`，看已拥有和合并后的游戏数量（`merged`）是否合理。近期家庭共享游戏可能让结果和 Steam 客户端略有差异。

**如果几百款游戏只出现几款，即使是绿色也先不要开定时。** 检查账号、密钥和游戏详情可见性。初始化要求已拥有和近期游玩两个接口均返回有效数据。若出现 `Steam owned library` 或 `Steam recent library` 的重试提示，请先核对相应接口。已写入的初始化记录会影响下一次记账，切勿为了重试清空记录。其他错误按[常见问题](#常见问题与维护)或[中断恢复说明](../RECOVERY.md#出错后怎么处理)处理。

到这里已经能手动同步。默认方案继续下文。只想使用 GitHub 自带定时的用户，可转到[备用方案](../github-schedule/README.md#启用每日同步)。

## 准备 Cloudflare 和触发权限

### 登录 Cloudflare

1. 打开 [Cloudflare 注册页](https://dash.cloudflare.com/sign-up)，输入邮箱和密码，点 **Create Account（创建账户）**，再打开验证邮件中的链接。已有账号直接登录。
2. 在 [Cloudflare 控制台](https://dash.cloudflare.com/) 选择自己的账号，找到 **Workers 和 Pages（Workers & Pages）**。可使用左侧搜索框查找。这个任务只需要免费档的一个定时触发器，无需购买域名。

### 创建空白 Worker

1. 在 Cloudflare 打开 **Workers 和 Pages（Workers & Pages）→ 创建应用程序（Create application）**，选择 **Start with Hello World!（从 Hello World 示例开始）** 或 **Hello World example（Hello World 示例）**，如有 **Get started（开始使用）** 则继续。这里无需连接 GitHub 代码仓库或上传文件。
2. 名称填 `steam-to-notion-scheduler`。首次使用若提示选择 `workers.dev` 子域名，选一个可用名称。
3. 点 **部署（Deploy）**。如果出现 **Continue to project（继续前往项目）**，点击进入。若已自动进入 **概述（Overview）**，直接继续。页面上方以 `.workers.dev` 结尾的地址就是 Worker 网址。已有同名同步 Worker 时，打开现有项目即可。

如果是从 Steam 密钥步骤跳到这里，先[回去完成 Steam 配置](#找到-steam-账号和密钥)。已经有 Worker 的用户直接使用原来的项目。

### 为自己的仓库创建令牌

保留 Cloudflare 标签页。另开一页，登录有权运行该工作流的 GitHub 账号，打开[新建细粒度个人访问令牌](https://github.com/settings/personal-access-tokens/new)。也可以从右上角头像进入 **Settings（设置）→ Developer settings（开发者设置）→ Personal access tokens（个人访问令牌）→ Fine-grained tokens（细粒度令牌）→ Generate new token（生成新令牌）**。

| 界面字段 | 怎么填 |
| --- | --- |
| Token name（令牌名称） | `cloudflare-steam-to-notion` |
| Expiration（有效期） | 选择有效期并在到期前替换。个人仓库想连续运行超过一年且页面允许时，可选 **No expiration（永不过期）**，此时令牌泄露后需要主动撤销。组织仓库以组织策略为准。 |
| Resource owner（资源所有者） | 选择自己 Fork 的所有者，例如 `LinExample` |
| Repository access（仓库访问范围） | **Only select repositories（仅选定的仓库）** |
| Selected repositories（已选仓库） | 仅选自己 Fork 后的仓库，改过名时选新的仓库名 |
| Permissions（权限） | 点击 **Add permissions（添加权限）**，在 **Repository permissions（仓库权限）** 中搜索 **Actions**，设为 **Read and write（读写）** |
| Metadata（元数据） | 保留 GitHub 自动附加的 **Read-only（只读）** |
| 其余权限 | Contents（仓库内容）、Workflows（工作流文件）、Secrets（密钥）和账号权限均保留默认值 |

确认权限摘要，点击 **Generate token（生成令牌）**，复制一次性显示的令牌，先别关页面。选了到期日的用户请给自己设一个提前更换的提醒。把令牌当作密码保管。只填到下文的密钥输入框，代码、配置文件和 Git 提交中都不放令牌。GitHub 的 Actions 写权限还可管理该仓库的其他工作流，因此务必核对仓库选择范围。[令牌说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) · [有效期说明](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/github-credential-types) · [接口所需权限](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)

## 配置生产环境变量

1. 在页面顶部确认项目名为 `steam-to-notion-scheduler`，环境为 **生产（Production）**。点击顶部标签栏的 **设置（Settings）**。
2. 找到 **运行时变量和密钥（Runtime Variables and Secrets，部分界面为 Variables and Secrets）**，确认该栏选中 **生产（Production）**。旁边的 **预览基础（Preview base）** 用于预览环境。
3. 点这一栏右侧的 **＋ 添加变量（Add variable / Add）**。下方 **绑定（Bindings）** 区域的 **＋ 添加绑定（Add binding）** 用于连接其他资源，这里可以留空。
4. 按下表先添加仓库名，再点一次 **添加变量（Add variable）** 添加令牌。若面板一次只允许保存一项，先保存第一项，再回到同一栏添加第二项。

| 类型（Type） | 名称（Name / Variable name） | 值（Value） |
| --- | --- | --- |
| **文本（Text）** | `GITHUB_REPOSITORY` | 创建 Fork 时记下的 `所有者/仓库名`，例如 `LinExample/Steam_to_Notion`，省略网址前缀和 `.git` |
| **密钥（Secret）** | `GITHUB_TOKEN` | 刚才复制的 GitHub 个人访问令牌，省略引号和 `Bearer ` 前缀 |

点击 **部署（Deploy）** 使设置生效。回到「生产」列表，检查两个名称和类型，仓库名应可读，令牌值应隐藏。若点击 **保存（Save）** 后还有待部署的更改，继续点 **部署（Deploy）**。[创建 Worker](https://developers.cloudflare.com/learning-paths/workers/get-started/first-worker/) · [变量配置](https://developers.cloudflare.com/workers/configuration/environment-variables/) · [密钥配置](https://developers.cloudflare.com/workers/configuration/secrets/)

### 启用微信日报与自动补跑

继续在同一个 Worker 的 **设置 → 运行时变量和密钥 → 生产** 添加三项。过去只填了两项 GitHub 配置的 Worker 仍能触发同步，补齐下面三项才会核对结果和申请补跑。

**先准备只读连接。**

1. 回到 [Notion 开发者门户](https://app.notion.com/developers/connections)，按[创建同步连接](../NOTION.md#创建同步用的连接)的前两步，新建名为 `Steam 日报只读` 的连接。在 **Configuration → Capabilities** 中只保留 **Read content（读取内容）** 并保存。此处只改新连接。不要替换 GitHub 里的 `NOTION_API_KEY`，也不要修改 `Steam 同步写入` 的权限。
2. 在新连接的 **Content access → Edit access** 中**只授权「更新记录」数据库**，无需勾选「我的 Steam」父页。复制新连接的令牌，回到 Worker，选择 **密钥（Secret）**，名称填 `NOTION_MONITOR_TOKEN`。这把钥匙能读取更新记录及其正文，请同样保密。
3. 返回 Notion 的「更新记录」，点表格设置 → **管理数据源 → 对应数据源旁的 … → 复制数据源 ID**。把它保存为 Worker 的**文本（Text）** `NOTION_SYNC_LOG_DATA_SOURCE_ID`，和 GitHub 中同名项指向同一张表。[找不到复制入口](../NOTION.md#复制数据源-id)

**再绑定收消息的微信。**

1. 在电脑上打开 [Server酱 Turbo](https://sct.ftqq.com/)，用**最终收日报的微信**扫码登录。如提示绑定或关注服务号（例如「方糖Connect」），在微信里完成，回到网页确认绑定成功。
2. 打开 **消息通道**，确认默认通道中勾选了**微信服务号**，有保存按钮时点保存。想看到通知横幅，可在微信里打开该服务号的设置，检查是否开启了消息免打扰。参见[通道设置](https://sct.ftqq.com/docs/getting-started/channels/)。
3. 打开 **SendKey** 页面，点复制。确认以大写 `SCT` 开头。Server酱³ 的 `sctp` 密钥和这里不通用。[获取 SendKey](https://sct.ftqq.com/docs/getting-started/sendkey/)
4. 回到 Worker，类型选 **密钥（Secret）**，名称填 `SERVERCHAN_SENDKEY`，值粘贴完整 SendKey，保存并部署。只填这个值，别把发送网址、截图或密钥贴到代码里。

| 类型 | 名称 | 值 |
| --- | --- | --- |
| 密钥（Secret） | `NOTION_MONITOR_TOKEN` | 上面创建的 Notion 只读密钥 |
| 文本（Text） | `NOTION_SYNC_LOG_DATA_SOURCE_ID` | 自己的更新记录数据源 ID，可含连字符 |
| 密钥（Secret） | `SERVERCHAN_SENDKEY` | Server酱 Turbo SendKey |
| 文本（Text），选填 | `CHECK_DELAY_MINUTES` | 等待 1～12 整数分钟，省略时为 10。保留时间给网络请求和推送 |

**保存并部署后，回到「生产」清点一次。** 默认应有 2 个文本、3 个密钥，三个密钥的值均显示为已加密。若不想调整等待时间，跳过最后的可选行。

- [ ] 文本有 `GITHUB_REPOSITORY`、`NOTION_SYNC_LOG_DATA_SOURCE_ID`。
- [ ] 密钥有 `GITHUB_TOKEN`、`NOTION_MONITOR_TOKEN`、`SERVERCHAN_SENDKEY`。
- [ ] 只读连接指向自己的「更新记录」，微信扫码用的是实际接收日报的账号。

触发时间由 Cron 决定。假设在北京时间 05:20 触发，等待 10 分钟，则约在 05:30 检查。修改等待时间只需要改变量，不增加定时器。[Cloudflare 异步等待](https://developers.cloudflare.com/workers/runtime-apis/scheduler/)计入 Cron 的 15 分钟总运行时间。免费版 CPU 预算为每次 10 ms，网络等待不算 CPU。见 [Workers 限制](https://developers.cloudflare.com/workers/platform/limits/)。

## 替换示例代码并发布

1. 回到 **概述（Overview）**，点击右上角 **编辑代码（Edit code）**，选中左侧原来的入口文件（通常叫 `worker.js`）。
2. 在**自己仓库的 `main` 分支**打开 `cloudflare` 文件夹里的 [worker.js](worker.js)，点代码右上角 **Copy raw file（复制原始文件内容）**。回到 Cloudflare，先点进编辑区域，再按 `Ctrl+A` 全选旧代码、`Ctrl+V` 粘贴覆盖（Mac 用 `⌘A`、`⌘V`）。只粘贴文件内容，不用改变量名或填入任何密钥。
3. 修改代码后点 **部署（Deploy）**，确认发布到生产环境。可在顶部 **部署（Deployments）** 标签查看最新版本。
4. 在编辑器右侧打开 **预览（Preview）**，路径用 `/`。部署后也可从概述页点击 **访问（Visit）** 查看生产环境。打开和刷新状态页只会读取状态，不会启动同步。

### 如何看状态页

生产网址默认可被知道地址的人打开。页面可见仓库名、最近运行摘要、日报设置情况和可选的定时信息，不会显示令牌。**请勿把这个网址当作私人后台。**

点击 **仓库 · main** 旁的链接，确认打开的是自己 Fork 的 **Actions → Steam to Notion Sync**。若跳到了上游仓库，请检查 `GITHUB_REPOSITORY` 和令牌授权范围。

- **微信日报** 显示是否已配置和等待分钟数。状态页不访问 Notion 或 Server酱，也不会主动试发消息。配置完整只能说明变量格式通过检查。
- **右上角时钟** 显示当前北京时间。刷新页面会重新校时。
- **已连接 GitHub** 表示能读取已启用的工作流。等到[首次定时运行](#确认第一次自动同步)，再核对触发权限和 Notion 写入结果。[GitHub 工作流读取与触发权限](https://docs.github.com/en/rest/actions/workflows#get-a-workflow)
- **最近运行（手动 / API）** 显示 GitHub 创建最近一次 `workflow_dispatch` 的北京时间和运行结果。手动点击和 Cloudflare 调用都计入，GitHub 自带的 `schedule` 不计入。没有相应记录时显示「暂无记录」。
- **需要检查** 时按页面提示排查。若只在预览里提示缺少变量，先点「访问」检查生产环境。底部时间是 GitHub 状态的检查时间，结果最多缓存 1 分钟。

没有「Cloudflare 定时」一栏也可以继续。这个可选功能需要额外的 Cloudflare 权限，先完成一次定时验收，需要时再[开启规则显示](#在状态页显示定时规则)。

## 设置或修改自己的触发时间

**建议选你通常已经退出游戏、还没有开始第二天游玩的时刻。** 例如你一般凌晨 2 点睡、早上 8 点起，可以选 05:20。每天首次采样把新分钟记给昨天。尽量避开午夜，也给检查和可能的补跑留出时间。下文时间均可换。

**添加前先[确认只有一个定时来源](#确认只有一个定时来源)**，尤其是用过旧版工作流或 GitHub 备用定时的用户。

1. 打开 **设置（Settings）**，向下查找 **触发器（Triggers）→ Cron 触发器（Cron Triggers）**。如果页面显示 **触发事件（Trigger Events）**，点击该栏的 **添加（Add）**，再选 **Cron 触发器（Cron Trigger）**。
2. 如果已有规则，点 **编辑（Edit）**。只看到垃圾桶时，先抄下旧规则，确认没有任务在运行，删除这条再添加新规则。首次添加时选择 **自定义（Custom）** 或切换到 **Cron 表达式（Cron expression）**。
3. Cloudflare 使用 **UTC**。每天运行一次的格式为 `分钟 UTC小时 * * *`。北京时间的小时数减 8，结果小于 0 时加 24，分钟照填。下面只列换算示例。

| 希望触发的北京时间 | 对应的 UTC 时间 | Cloudflare Cron 示例 |
| --- | --- | --- |
| 每天 02:15 | 前一天 18:15 | `15 18 * * *` |
| 每天 05:20 | 前一天 21:20 | `20 21 * * *` |
| 每天 09:10 | 当天 01:10 | `10 1 * * *` |

复制一个符合自己作息的表达式，保留五段和空格，不要加引号。点 **保存（Save）** 或 **添加（Add）**，再查看规则列表，确认只保留一个每日触发时间。这里的星号代表不限制日期、月份和星期。若规则为 `20 21 * * *`，控制台按 UTC 显示的 `At 09:20 PM` 即北京时间次日 05:20。核对「下次」先看时区标注。规则更新可能需要最多约 15 分钟生效。[Cloudflare Cron 文档](https://developers.cloudflare.com/workers/configuration/cron-triggers/)

### 确认只有一个定时来源

在自己仓库 **Code → .github → workflows** 中检查 `main` 上的文件。默认只有 `steam-to-notion.yml`，其中 `on:` 下只有 `workflow_dispatch:`。保持 **Steam to Notion Sync** 启用。已经启用过备用方案的用户，请先按[切回 Cloudflare](../github-schedule/README.md#切回-cloudflare)移除 GitHub 定时。历史 **Scheduled · Skipped（定时 · 已跳过）** 记录可以保留。

## 确认第一次自动同步

**最省事的验收方法是等下一次自然触发。** 例如设在北京时间 05:20，默认等 10 分钟，约 05:30 看微信。允许有少量排队或网络延迟。手动运行 GitHub 和刷新 Worker 首页都无法测试整条通知流程。

如果今天已完成 `Initial` 或 `Daily`，又想在离开前看到微信，可以在同一北京时间日期内临时把**唯一一条**规则改为至少 30 分钟以后。先确认没有运行中的任务，给检查和恢复原时间都留出余量。这会真实运行一次 `SameDayRepeat`，日报仍引用今天的首次记录。收到后记得改回日常时间并复查只剩一条。今天还没采过样且已经玩过游戏时，不要为了测试抢先运行。

在 **设置（Settings）→ 可观察性（Observability）** 中确认 **Workers 日志（Workers Logs）** 已开启，勾选「包括调用日志」和「将日志保留到 Workers 仪表板」。查看记录时，打开顶部的 **Observability（可观察性）** 标签。即使使用中文界面，顶部标签也可能显示英文。**Workers 跟踪（Workers Traces）** 可保持关闭。

| 检查位置 | 预期结果 |
| --- | --- |
| Cloudflare → **设置（Settings）→ 触发事件（Trigger Events）→ 查看事件（View events）** | 目标时刻有一次成功的 Cron 事件。新建或改名后的事件列表可能延迟约 30 分钟显示。 |
| Cloudflare → **Observability（可观察性）→ Logs（日志）** | 搜索 `GitHub dispatch request`。后面依次是 Cron 规则、北京时间日期和 UTC 请求时间。看到 `GitHub accepted dispatch` 后可在 GitHub 按运行 ID 核对。 |
| GitHub → **Actions（工作流）→ Steam to Notion Sync** | 点进运行详情，浏览器地址中 `/actions/runs/` 后的数字即运行 ID。Worker 触发的事件为 `workflow_dispatch`，界面可能显示 **Manually run（手动运行）**。新版默认配置不再产生每日 `schedule` 记录。 |
| Notion → **更新记录** | 找当天的 `Daily`（每日同步）或 `Initial`（初始化）。确认 `DateTime` 符合预期，`Status` 为 `Success`（成功）且 `ErrorNum` 为 0。同日验收时还会看到 `SameDayRepeat`。 |
| 微信 | 检查触发后约 10 分钟的消息（自定义间隔以实际配置为准）。若提示已受理补跑，请点消息里的链接查看最终结果，Worker 不再发送第二条消息。 |

### 读懂微信消息

例如「同步成功 05:20，新增 2 条」表示当日首次每日快照的记录时间为 05:20，新增两条时长明细。它和微信送达时间、入库游戏数都可能不同。微信卡片可能只显示标题，点「查看详情」可找到 GitHub 链接。若今天初始化后又刷新一次，日报显示「初始化完成」也符合预期。

**收到「GitHub 已受理补跑」时**，点进微信详情查看 GitHub，等补跑结束后再查 Notion 的状态。不要立刻手动再跑一次。其他异常请看[如何安全恢复](../RECOVERY.md#出错后怎么处理)。

<details>
<summary>查看 Worker 如何判断结果、何时补跑和怎样看耗时</summary>

在 Cloudflare 的 **Observability（可观察性）→ Logs（日志）** 找到本次 **Scheduled（定时）** 调用，查看 **CPU time（CPU 时间）** 和 **Wall time（总耗时）**。前者才是 CPU 预算，后者包含等待。首次使用建议比对 GitHub 日期、Notion 的 `Daily` 记录和手机上的通知。日志里的 `GitHub accepted dispatch` 表示受理，后面为北京时间日期和运行 ID 或 HTTP 状态码。[查看日志](https://developers.cloudflare.com/workers/observability/logs/workers-logs/) · [同步恢复规则](../RECOVERY.md)

| 检查时的情况 | Worker 操作 |
| --- | --- |
| 当天 Daily 成功且 ErrorNum 为 0 | 报告每日成功和新增条数，0 条也可以是正常同步 |
| 当天 Initial 成功且 ErrorNum 为 0 | 报告初始化完成 |
| `Success` 且 `ErrorNum > 0` | 已完成核心记账，提示检查更新记录、统计或近期数据。无需再次记账 |
| `Running` 且 `ErrorNum > 0` | 提醒人工核查，保留计划，不补跑 |
| 往日仍有未完成计划、同日刷新未完成或有异常 | 提醒检查，不追加任务 |
| 本次任务仍在排队、等待或运行 | 报告仍在运行，不追加任务 |
| GitHub 确认首次尝试失败或超时。Notion 查询完整且无记录，或只有未结束的 `Daily / Running` 且 `ErrorNum` 为 0 | 按下方规则核对最近运行，符合条件时最多追加一次补跑。消息写明是否受理，取得运行 ID 后会附上补跑链接 |
| 当天仅有 SameDayRepeat、记录冲突、查询失败、任务被取消、初始化未完成、已跨日或无法确认首次请求是否受理 | 报告异常或未知，保留现场 |
| 当天已成功，但当前触发或任务异常 | 提示当日已记账并报告本次异常 |

**如何区分同日和跨日**　一次查询同时检查北京时间当天的更新记录，以及所有日期的 `Running`。只看属性，不下载计划正文。结果超过一页（10 条）、查询不完整或多份计划未结束时不自动补跑。工作流还在排队或运行时优先报告待完成。若脚本在创建计划前失败，Notion 可能没有可用的错误标记，此时仍可能申请一次补跑，脚本会重新核对配置与数据。

**补跑前如何排除重复任务**　只有北京时间仍是触发当天，GitHub 已返回本次运行 ID，且 `run_attempt = 1`，才考虑补跑。Worker 查看该工作流在 `main` 上的最近 5 条记录，要求全部已结束。判断哪次运行最新时，只略过同时满足 `event=schedule`、`status=completed`、`conclusion=skipped` 的记录。剩下的第一条记录必须与本次失败的运行 ID 和尝试次数一致。如果找不到本次运行、尝试次数有变化，或有更新的实际定时任务，Worker 会发消息提示检查，不会补跑。

GitHub 和 Notion 的判断以同一北京时间自然日为准。拿到运行 ID 时会查询对应的 GitHub 运行状态。旧运行和当天的重复刷新都不能替代当天的 `Daily` 记录。微信消息包含简要结论和 GitHub 链接，不包含游戏清单。若 GitHub 配置正常，即使日报设置有误，Worker 仍会尝试触发 GitHub，但不会自动补跑。

</details>

每次定时调用最多尝试推送一次。Server酱返回受理后仍需确认微信实际收到。若当天没有消息，先看 Cloudflare 是否触发或超限，再查 GitHub 和 Notion，最后查推送通道。单个 Worker 中断时也可能完全没有通知。

## 同步上游更新

**升级前**　旧版只靠 GitHub 定时的用户，请先选好迁移时段并备好 Cloudflare 和日报配置，或准备[启用 GitHub 备用定时](../github-schedule/README.md)。等当前同步和消息检查结束再合并。若有未完成的 `Running` 计划，先按[恢复说明](../RECOVERY.md)核对，保留更新记录和计划正文。已有用户无需重新初始化。

1. 在自己 Fork 的 **Code（代码）** 页面切换到 `main`，点击 **Sync fork（同步 fork）**，查看上游变更后点击 **Update branch（更新分支）**。若页面提示已是最新版本，可直接检查下表。
2. 保活产生的空提交可能让自己的分支显示领先上游。空提交不改文件，通常可正常合并。若 GitHub 提示文件冲突，请先停下，保存冲突文件名。不要为解决冲突直接点 **Discard changes（丢弃修改）**。有经验的用户可以按提示创建拉取请求处理冲突，保留自己的修改。[GitHub 同步 fork 说明](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/syncing-a-fork)
3. 根据更新内容完成对应操作。同步仓库代码会保留仓库设置里的 Secrets。Cloudflare 中已部署的 Worker 和 Cron 规则由自己的账号单独管理。

**使用 Cloudflare 的用户**　打开 `.github/workflows/`，确认同步工作流只剩 `workflow_dispatch`，且该目录下没有保活工作流。**本次可靠性更新同时修改了同步程序和 Worker。** 同步 Fork 后打开自己仓库的 `cloudflare/worker.js`，按[替换示例代码并发布](#替换示例代码并发布)覆盖原生产 Worker 的代码，保留变量、密钥和唯一的 Cron。无需改表、增加凭据或重跑初始化。不会自动覆盖你在 Cloudflare 的部署。下一次定时后，按[验收步骤](#确认第一次自动同步)核对微信消息和 Notion 的状态及异常数。

请在新版工作流成功运行后再添加[手工游戏](../README.md#在游戏总表添加手工游戏)。若看到 `GAME_IDENTITY` 或 `page_end`，按[原页核对步骤](../RECOVERY.md#核对游戏总表身份)处理，不要批量删除手工页。

此前用过 `DISABLE_GITHUB_SCHEDULE` 时，确认更新生效后可在 **Settings（设置）→ Secrets and variables（密钥和变量）→ Actions → Variables（变量）** 删除这个旧变量。保留它也不会影响新版。只删除旧变量无法切换定时方案。

| 上游改动 | 更新 Fork 后要做什么 |
| --- | --- |
| 仅修改 Python 同步逻辑或依赖 | 下次 GitHub Actions 运行会读取更新后的 `main`。若版本说明新增了必填项，在自己的仓库补齐。 |
| 修改了 `.github/workflows/` | 在自己的 **Actions** 页面确认 **Steam to Notion Sync** 已启用，复查选用的定时方式。 |
| 更新了 `cloudflare/worker.js` | 仅使用 GitHub 定时的用户无需操作。使用 Cloudflare 的用户[复制新版代码](#替换示例代码并发布)，覆盖并部署到原来的生产 Worker，保留已有变量、密钥和唯一的 Cron。 |
| 只修改了文档 | 直接阅读新版说明即可。 |

**从旧版首次接入 Cloudflare**　先确认自己的 `main` 分支有 `sync_plan.py`，且 `.github/workflows/steam-to-notion.yml` 中有 `sync_date` 输入项。旧版工作流无法接收新版 Worker 传入的日期。确认后[从登录 Cloudflare 继续](#登录-cloudflare)。

**替别人远程配置时**　请让对方在自己的设备上登录并扫码，自己粘贴密钥。核对 GitHub 仓库所有者、GitHub 令牌选中的仓库、Cloudflare 账号、Notion 工作区和微信收件人都属于对方。不要把自己的变量值复制过去。

**部署 Worker 后**　点 **访问（Visit）**，确认「仓库 · main」打开的是自己的 Fork，核对日报设置和 Cron。状态页不会触发同步，下一次自然触发后[核对实际结果](#确认第一次自动同步)。

## 常见问题与维护

| 现象 | 处理方法 |
| --- | --- |
| 找不到 Run workflow | 查看仓库名是否属于自己，进入 **Actions → Steam to Notion Sync**，启用该工作流。核对默认分支 `main` 的 `workflow_dispatch`。 |
| 初次运行报 `Missing synchronization configuration` | 检查[仓库密钥清单](#核对-github-的密钥清单)，尤其是漏填、错别字、填到了 Variables 或填到了另一个仓库。 |
| GitHub 的 Run sync 提示 Notion 401 / 404 或找不到数据库 | 核实写入令牌、[数据源 ID](../NOTION.md#复制数据源-id) 和连接授权范围。表能在浏览器中打开，不代表连接已获授权。 |
| Notion 报 `validation_error`、列名或属性类型错误 | 对照[手动建表指南](../NOTION.md)检查报错中的表名、列名和类型，特别是 `Status` 单选和三种时长列。若有 `Running`，保留页面。 |
| 微信提示「无法核实 Notion 更新记录」 | 先查 GitHub 与更新记录，再核对 Worker 的**只读**连接和更新记录数据源。当天记录加上往日未完成计划超过 10 行，或有多条首次记录，也会触发保护。 |
| 有触发记录却没收到微信 | 核实五项生产配置。若 Worker 日志提示 Server酱未确认受理，检查 Turbo SendKey、消息通道和额度。再到微信查看服务号和消息免打扰。 |
| 提示「请将 GITHUB_REPOSITORY 设为…」 | 检查「生产」环境中的文本（Text）变量，值应为 `所有者/仓库名`。 |
| 提示「缺少 GITHUB_TOKEN」或 GitHub HTTP 401 | 检查「生产」环境中的密钥（Secret）名称和令牌有效期，确认值只含令牌本身。 |
| GitHub HTTP 403 | 检查令牌的 Actions 写权限、组织审批、仓库 Actions 使用策略及 API 限额。 |
| GitHub HTTP 404 | 核对仓库名、令牌选中的仓库、工作流文件名及访问权限。仓库改名后更新变量。 |
| 状态页提示「GitHub 请求超时、连接失败或返回数据异常」 | 在生产环境点 **访问（Visit）**，等一分钟再刷新。若持续出现，去 **Observability → Logs** 查看本次 GET 的错误，另查定时调用和 GitHub 运行记录，避免盲目补跑。 |
| GitHub HTTP 422 | 检查 `main` 分支是否存在、默认分支上的工作流是否声明 `workflow_dispatch`、Actions 是否已启用。 |
| GitHub HTTP 429 | 先停止反复刷新和手动触发，等 GitHub 的限流解除后再核对已有运行。 |
| 微信提示「已记账」并要求核查 | 找到 `Success` 且 `ErrorNum > 0` 的记录，在 Actions 搜索 `PERIOD_CHECK`、`SUMMARY_CHECK`、`PERIOD_READBACK` 或 `Recent games unavailable`，按[恢复指南](../RECOVERY.md#统计异常怎么处理)核对。 |
| 微信提示「请人工核查」 | 保留原计划，先核对[创建结果和冲突](../RECOVERY.md#需要人工核对的情况)。不要直接删除运行记录。 |
| Worker 成功，但看不到同步结果 | 按日志中的运行 ID 进入 GitHub，检查是否仍在排队、运行失败或脚本提前退出。 |
| 计划时间到了却没有运行 | 核对生产版本、UTC 表达式和触发事件历史，再检查 GitHub 工作流是否处于启用状态。 |

**更换令牌**时，先生成新令牌，在 **设置（Settings）→ 运行时变量和密钥（Variables and Secrets）→ 生产（Production）** 找到 `GITHUB_TOKEN`，点击 **编辑（Edit）** 更新密钥并部署。确认新令牌可用后撤销旧令牌。已泄露的令牌应立即撤销。

**暂停自动同步**时，打开该 Worker 的 **设置（Settings）**，找到对应的 Cron 触发器，记下规则后点击旁边的垃圾桶或 **… → 删除（Delete）**。默认配置下，定时同步、检查和微信通知会一起暂停。仍可在 GitHub 手动运行。需要改由 GitHub 定时，请按[备用指南](../github-schedule/README.md)操作。永久停用外部触发时，请撤销不再使用的专用令牌和 SendKey。

## 在状态页显示定时规则

**可选。** 不启用也能按时触发。启用此项后，每次打开或刷新页面都会[查询该 Worker 的当前 Cron 规则](https://developers.cloudflare.com/api/workers/scripts/schedules/methods/get/)。公开网址的访客也能看到仓库、运行记录摘要和定时规则。页面不显示密钥。

1. 在 [Workers 和 Pages（Workers & Pages）](https://dash.cloudflare.com/) 的 **账户详细信息（Account Details）** 复制 **账户 ID（Account ID）**，再记下生产 Worker 的名称。[查找账户 ID](https://developers.cloudflare.com/fundamentals/account/find-account-and-zone-ids/)
2. 打开 **管理账户（Manage account）→ 账户 API 令牌（Account API tokens）→ 创建令牌（Create token）**。新版界面可从 **管理账户 → 设置（Settings）→ 账户设置（Account settings）** 进入「账户 API 令牌」。
3. 在 **权限策略（Permission policies）** 选择 **从头开始（Start from scratch）**。范围选 **指定 Workers（Specified Workers）**，只选此 Worker。权限选 **Individual Workers → Metadata Read-only（仅读取元数据）**。该权限也能读取此 Worker 的日志和指标，请妥善保管。点 **检查令牌（Review token）→ 创建令牌（Create token）**，复制令牌。[创建账户令牌](https://developers.cloudflare.com/fundamentals/api/get-started/account-owned-tokens/) · [Worker 权限范围](https://developers.cloudflare.com/workers/authorization/workers/)
4. 在[生产环境](#配置生产环境变量)的 **运行时变量和密钥** 添加下表三项，保留原有的 GitHub 和日报配置，点 **部署（Deploy）**。

| 类型 | 名称 | 填写内容 |
| --- | --- | --- |
| 文本（Text） | `CF_ACCOUNT_ID` | Cloudflare 账户 ID，32 位十六进制字符 |
| 文本（Text） | `CF_WORKER_NAME` | 实际的 Worker 名称，例如 `steam-to-notion-scheduler`，无需域名 |
| 密钥（Secret） | `CF_SCHEDULES_TOKEN` | 刚创建的 Cloudflare 只读令牌，省略 `Bearer ` 前缀 |

**Cloudflare 定时** 一栏会把每日单一时刻换算为北京时间，鼠标悬停可看 UTC 原式。复杂规则直接显示 UTC 原式，多条规则分行展示。未添加这三项时整行隐藏。显示「未设置」表示查到的规则列表为空，请[添加一条 Cron](#设置或修改自己的触发时间)。显示「读取失败」时检查令牌权限、有效期和 Worker 名称。读取失败只影响展示，定时触发不使用这三项配置。
