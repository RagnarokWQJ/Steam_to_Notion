# 用 Cloudflare Workers 定时触发 Steam 到 Notion 同步

**Cloudflare 按你设置的时间触发自己仓库里的 GitHub Actions。** 到点后，Worker 发送一次 `workflow_dispatch` 请求，GitHub 在 `main` 分支运行 `steam-to-notion.yml`。实际采样时间取决于 GitHub 分配运行环境和脚本开始读取 Steam 的时间。可选微信日报使用同一个 Worker、同一个 Cron。触发后默认等待 10 分钟，核对 GitHub 和 Notion，必要时提交一次补跑，随后发一条消息。

**已有部署升级**　先把整个上游仓库合并到自己的 `main`，再按第 4 步替换 Worker。保留现有的 GitHub 变量和唯一的 Cron。需要微信通知时增加[日报配置](#启用微信日报与自动补跑)。只用原来的两个 GitHub 变量仍可定时触发。

- **第一次使用项目**，先[创建并配置自己的 fork](#创建并配置自己的-fork)，再按第 2～5 步部署 Worker。首次定时触发后按第 6 步验收。
- **自己的 fork 已能同步到 Notion**，直接从[登录 Cloudflare](#登录-cloudflare)继续。
- **已经部署，想获取上游更新**，请看[同步上游更新](#同步上游更新)。

**已经看到 Worker 的「概述」或「设置」页？** 如果已准备好 GitHub 令牌，直接从[配置生产环境变量](#配置生产环境变量)继续。打开 **设置 → 运行时变量和密钥 → 生产 → ＋ 添加变量**，填好两项后再核对代码和定时规则。

## Fork 用户配置速查

假设你的 GitHub 用户名是 `LinExample`，fork 后的地址是 `https://github.com/LinExample/Steam_to_Notion`。取网址中 `github.com/` 后面的两段作为仓库标识。若你把仓库改名为 `my-games`，则填写 `LinExample/my-games`。下文中的 `LinExample` 均为示例，请换成自己的用户名或组织名。

| 项目 | 你的配置 |
| --- | --- |
| Worker 名称 | `steam-to-notion-scheduler` |
| GitHub → Resource owner（资源所有者） | fork 所有者，示例为 `LinExample` |
| GitHub → Selected repositories（已选仓库） | 仅选该所有者名下的 fork，示例为 `Steam_to_Notion` |
| Cloudflare → 文本 `GITHUB_REPOSITORY` | 自己的 `所有者/仓库名`，示例为 `LinExample/Steam_to_Notion` |
| Cloudflare → 密钥 `GITHUB_TOKEN` | 第 2 步为这个 fork 创建的细粒度个人访问令牌 |
| 分支与工作流 | `main` · [steam-to-notion.yml](../.github/workflows/steam-to-notion.yml) |
| Cloudflare Cron（UTC） | 按自己的作息设置，换算方法见第 5 步 |
| 状态页显示定时规则（可选） | [配置 Cloudflare 只读查询](#在状态页显示定时规则)，不配置也能定时同步 |
| 微信日报与补跑（可选） | `NOTION_MONITOR_TOKEN`、`NOTION_SYNC_LOG_DATA_SOURCE_ID`、`SERVERCHAN_SENDKEY` |
| 等待时间（可选） | `CHECK_DELAY_MINUTES`，默认 `10` |
| 控制台部署代码 | [worker.js](worker.js) |

保留默认分支 `main` 和工作流文件名 `steam-to-notion.yml` 即可直接复用代码。个人配置分别保存在自己仓库的 Actions Secrets 和自己的 Cloudflare Worker 中，便于以后直接合并上游更新。

## 1. 确认 GitHub 已准备好，注册 Cloudflare

### 创建并配置自己的 fork

1. 打开[上游仓库 RagnarokWQJ/Steam_to_Notion](https://github.com/RagnarokWQJ/Steam_to_Notion)，点击右上角 **Fork（创建分支仓库）**。在 **Owner（所有者）** 选择自己的账号，保留 **Copy the main branch only（仅复制 main 分支）**，点击 **Create fork（创建 fork）**。
2. 进入新仓库，核对页面左上角的 **所有者 / 仓库名**。记下这两段，后续配置密钥、启用工作流和查看运行记录都在这个仓库操作。已有旧 fork 但找不到 `cloudflare/worker.js` 时，先[同步上游更新](#同步上游更新)。
3. 按[Notion 字段要求](../README.md#notion字段要求)准备自己的数据库，并给自己的 Notion 集成授予相应访问权限。fork 后需要自行配置 Steam 和 Notion 的凭据及数据源 ID。
4. 打开自己仓库的 **Settings（设置）→ Secrets and variables（密钥和变量）→ Actions → Secrets（密钥）**。每项点击 **New repository secret（新建仓库密钥）**，分别填写 **Name（名称）** 和 **Secret（值）**，点击 **Add secret（添加密钥）**。

| 用途 | 在 fork 的 GitHub Actions Secrets 中逐个添加 |
| --- | --- |
| Steam 账号和密钥，必填 | `STEAM_ID64`、`STEAM_API_KEY` |
| Notion 集成密钥，必填 | `NOTION_API_KEY` |
| 游戏总表、每日时长、更新记录，必填 | `NOTION_GAME_DATA_SOURCE_ID`、`NOTION_PLAYTIME_DATA_SOURCE_ID`、`NOTION_SYNC_LOG_DATA_SOURCE_ID` |
| 月度和年度统计、总结，按需填写 | `NOTION_PERIOD_DATA_SOURCE_ID`、`NOTION_SUMMARY_DATA_SOURCE_ID` |

完整字段说明见[项目环境变量](../README.md#环境变量)。下文的 `GITHUB_TOKEN` 只在 Cloudflare 中填写。仓库保活工作流使用 GitHub 自动提供的同名令牌。

### 启用并检查 fork 的工作流

1. 打开自己仓库的 **Actions（工作流）**，首次进入时按提示启用 Actions。在左侧选择 **Steam to Notion Sync**，若看到 **Enable workflow（启用工作流）** 则点击启用。确认 **Run workflow（运行工作流）** 按钮可见。
2. 若使用项目自带的保活功能，同样启用 **Repository Keepalive**，按[定时保活说明](../README.md#定时保活)在 `main` 上手动运行一次。保活只维护工作流状态和仓库活动，游戏数据由 **Steam to Notion Sync** 同步。
3. 全新数据库可先在 **Steam to Notion Sync → Run workflow** 选择 `main`，点击 **Run workflow** 验证配置。该操作会写入自己的 Notion。更新记录表为空时，首次运行通常写入 `Initial`，建立累计时长基准，下一统计日才开始记录增量。已在使用的数据库可等第 6 步定时验收，避免白天提前记账。

参考 [GitHub 创建 fork](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/fork-a-repo)、[配置仓库密钥](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)和[启用工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)。

### 登录 Cloudflare

1. 打开 [Cloudflare 注册页](https://dash.cloudflare.com/sign-up)，输入邮箱和密码，点 **Create Account（创建账户）**，再打开验证邮件中的链接。已有账号直接登录。
2. 在 [Cloudflare 控制台](https://dash.cloudflare.com/) 选择自己的账号，找到 **Workers 和 Pages（Workers & Pages）**。可使用左侧搜索框查找。这个任务只需要免费档的一个定时触发器，无需购买域名。

## 2. 创建仅用于这个仓库的 GitHub 令牌

登录有权运行该工作流的 GitHub 账号，打开[新建细粒度个人访问令牌](https://github.com/settings/personal-access-tokens/new)。也可以从右上角头像进入 **Settings（设置）→ Developer settings（开发者设置）→ Personal access tokens（个人访问令牌）→ Fine-grained tokens（细粒度令牌）→ Generate new token（生成新令牌）**。

| 界面字段 | 怎么填 |
| --- | --- |
| Token name（令牌名称） | `cloudflare-steam-to-notion` |
| Expiration（有效期） | 选择有效期并在到期前替换。个人仓库想连续运行超过一年且页面允许时，可选 **No expiration（永不过期）**，此时令牌泄露后需要主动撤销。组织仓库以组织策略为准。 |
| Resource owner（资源所有者） | 选择自己 fork 的所有者，例如 `LinExample` |
| Repository access（仓库访问范围） | **Only select repositories（仅选定的仓库）** |
| Selected repositories（已选仓库） | 仅选自己 fork 后的仓库，改过名时选新的仓库名 |
| Permissions（权限） | 点击 **Add permissions（添加权限）**，在 **Repository permissions（仓库权限）** 中搜索 **Actions**，设为 **Read and write（读写）** |
| Metadata（元数据） | 保留 GitHub 自动附加的 **Read-only（只读）** |
| 其余权限 | Contents（仓库内容）、Workflows（工作流文件）、Secrets（密钥）和账号权限均保留默认值 |

确认权限摘要，点击 **Generate token（生成令牌）**，复制一次性显示的令牌。把它当作密码保管。令牌只填到下文的密钥输入框，代码、配置文件和 Git 提交中都不放令牌。GitHub 的 Actions 写权限还可管理该仓库的其他工作流，因此务必核对仓库选择范围。[令牌说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) · [有效期说明](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/github-credential-types) · [接口所需权限](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)

## 3. 创建 Worker 并配置生产环境

1. 在 Cloudflare 打开 **Workers 和 Pages（Workers & Pages）→ 创建应用程序（Create application）**，选择 **Start with Hello World!（从 Hello World 示例开始）**，如有 **Get started（开始使用）** 则继续。
2. 名称填 `steam-to-notion-scheduler`。首次使用若提示选择 `workers.dev` 子域名，选一个可用名称。
3. 点 **部署（Deploy）**。如果出现 **Continue to project（继续前往项目）**，点击进入。若已自动进入 **概述（Overview）**，直接继续。已有同名同步 Worker 时，打开现有项目即可。

### 配置生产环境变量

1. 在页面顶部确认项目名为 `steam-to-notion-scheduler`，环境为 **生产（Production）**。点击顶部标签栏的 **设置（Settings）**。
2. 找到 **运行时变量和密钥（Runtime Variables and Secrets，部分界面为 Variables and Secrets）**，确认该栏选中 **生产（Production）**。旁边的 **预览基础（Preview base）** 用于预览环境。
3. 点这一栏右侧的 **＋ 添加变量（Add variable / Add）**。下方 **绑定（Bindings）** 区域的 **＋ 添加绑定（Add binding）** 用于连接其他资源，这里可以留空。
4. 按下表先添加仓库名，再点一次 **添加变量（Add variable）** 添加令牌。若面板一次只允许保存一项，先保存第一项，再回到同一栏添加第二项。

| 类型（Type） | 名称（Name / Variable name） | 值（Value） |
| --- | --- | --- |
| **文本（Text）** | `GITHUB_REPOSITORY` | 第 1 步记下的 `所有者/仓库名`，例如 `LinExample/Steam_to_Notion`，省略网址前缀和 `.git` |
| **密钥（Secret）** | `GITHUB_TOKEN` | 第 2 步复制的完整令牌，省略引号和 `Bearer ` 前缀 |

点击 **部署（Deploy）** 使设置生效。回到「生产」列表，检查两个名称和类型，仓库名应可读，令牌值应隐藏。若点击 **保存（Save）** 后还有待部署的更改，继续点 **部署（Deploy）**。[创建 Worker](https://developers.cloudflare.com/workers/get-started/dashboard/) · [变量配置](https://developers.cloudflare.com/workers/configuration/environment-variables/) · [密钥配置](https://developers.cloudflare.com/workers/configuration/secrets/)

### 启用微信日报与自动补跑

忽略这节即可只用原来的两个 GitHub 变量执行触发。以下配置全部在同一 Worker 的 **设置 → 运行时变量和密钥 → 生产** 中添加。

1. 到 [Notion 集成管理](https://www.notion.so/my-integrations) 创建属于自己工作区的内部集成（Internal integration）。在 **Capabilities（权限）** 中只选 **Read content（读取内容）**。复制密钥，在 Notion「更新记录」数据库的 **… → Connections（连接）** 中添加这个集成。只授权更新记录表，不要直接复制 GitHub 中用来写游戏数据的令牌。
2. 从自己 GitHub Secrets 的原始配置中找出更新记录表的 **data source ID（数据源 ID）**，或在 Notion 中重新复制同一数据源 ID。不要填工作区、视图或数据库页面的网址。
3. 按 [Server酱 Turbo 官方指南](https://sct.ftqq.com/docs/getting-started/sendkey/) 登录并绑定微信，确认接收通道，复制以 `SCT` 开头的 SendKey。使用 Turbo 通道，Server酱³ 的 `sctp` 密钥不通用。
4. 填写下表并部署。三项一起配置才会启用检查和补跑。密钥不要放入代码、公开截图、仓库或者浏览器地址栏。

| 类型 | 名称 | 值 |
| --- | --- | --- |
| 密钥（Secret） | `NOTION_MONITOR_TOKEN` | 上面创建的 Notion 只读密钥 |
| 文本（Text） | `NOTION_SYNC_LOG_DATA_SOURCE_ID` | 自己的更新记录数据源 ID，可含连字符 |
| 密钥（Secret） | `SERVERCHAN_SENDKEY` | Server酱 Turbo SendKey |
| 文本（Text），选填 | `CHECK_DELAY_MINUTES` | 等待 1～12 整数分钟，省略时为 10。保留时间给网络请求和推送 |

触发时间由 Cron 决定。假设在北京时间 05:20 触发，等待 10 分钟，则约在 05:30 检查。修改等待时间只需要改变量，不增加定时器。[Cloudflare 异步等待](https://developers.cloudflare.com/workers/runtime-apis/scheduler/)计入 Cron 的 15 分钟总运行时间。免费版 CPU 预算为每次 10 ms，网络等待不算 CPU。见 [Workers 限制](https://developers.cloudflare.com/workers/platform/limits/)。

## 4. 替换示例代码并发布

1. 回到 **概述（Overview）**，点击右上角 **编辑代码（Edit code）**，打开 JavaScript 入口文件。
2. 复制本目录 [worker.js](worker.js) 的完整内容，替换 Hello World 示例或只包含定时入口的旧版代码。通过 GitHub 阅读时，可打开文件后点 **Copy raw file（复制原始文件内容）**。新版同时包含 `async fetch`（只读状态页）和 `async scheduled`（定时触发）。
3. 修改代码后点 **部署（Deploy）**，确认发布到生产环境。可在顶部 **部署（Deployments）** 标签查看最新版本。
4. 在编辑器右侧打开 **预览（Preview）**，路径用 `/`。部署后也可从概述页点击 **访问（Visit）** 查看生产环境。打开和刷新状态页只会读取状态，不会启动同步。

### 如何看状态页

点击 **仓库 · main** 旁的链接，确认打开的是自己 fork 的 **Actions → Steam to Notion Sync**。若跳到了上游仓库，请检查 `GITHUB_REPOSITORY` 和令牌授权范围。

- **微信日报** 显示是否已配置和等待分钟数。状态页不访问 Notion 或 Server酱，也不会主动试发消息。配置完整只能说明变量格式通过检查。
- **右上角时钟** 显示当前北京时间。刷新页面会重新校时。
- **已连接 GitHub** 表示能读取已启用的工作流。触发权限和 Notion 写入结果按第 6 步核对。[GitHub 工作流读取与触发权限](https://docs.github.com/en/rest/actions/workflows#get-a-workflow)
- **最近运行（手动 / API）** 显示 GitHub 创建最近一次 `workflow_dispatch` 的北京时间和运行结果。手动点击和 Cloudflare 调用都计入，GitHub 自带的 `schedule` 不计入。没有相应记录时显示「暂无记录」。
- **需要检查** 时按页面提示排查。若只在预览里提示缺少变量，先点「访问」检查生产环境。底部时间是 GitHub 状态的检查时间，结果最多缓存 1 分钟。

### 在状态页显示定时规则

**可选。** 只想正常同步可直接继续第 5 步。启用此项后，每次打开或刷新页面都会[查询该 Worker 的当前 Cron 规则](https://developers.cloudflare.com/api/workers/scripts/schedules/methods/get/)。公开网址的访客也能看到仓库、运行记录摘要和定时规则。页面不显示密钥。

1. 在 [Workers 和 Pages（Workers & Pages）](https://dash.cloudflare.com/) 的 **账户详细信息（Account Details）** 复制 **账户 ID（Account ID）**，再记下生产 Worker 的名称。[查找账户 ID](https://developers.cloudflare.com/fundamentals/account/find-account-and-zone-ids/)
2. 打开 **管理账户（Manage account）→ 账户 API 令牌（Account API tokens）→ 创建令牌（Create token）**。新版界面可从 **管理账户 → 设置（Settings）→ 账户设置（Account settings）** 进入「账户 API 令牌」。
3. 在 **权限策略（Permission policies）** 选择 **从头开始（Start from scratch）**。范围选 **指定 Workers（Specified Workers）**，只选此 Worker。权限选 **Individual Workers → Metadata Read-only（仅读取元数据）**。该权限也能读取此 Worker 的日志和指标，请妥善保管。点 **检查令牌（Review token）→ 创建令牌（Create token）**，复制令牌。[创建账户令牌](https://developers.cloudflare.com/fundamentals/api/get-started/account-owned-tokens/) · [Worker 权限范围](https://developers.cloudflare.com/workers/authorization/workers/)
4. 按第 3 步在生产环境的 **运行时变量和密钥** 添加下表三项，保留原有两项 GitHub 配置，点 **部署（Deploy）**。

| 类型 | 名称 | 填写内容 |
| --- | --- | --- |
| 文本（Text） | `CF_ACCOUNT_ID` | Cloudflare 账户 ID，32 位十六进制字符 |
| 文本（Text） | `CF_WORKER_NAME` | 实际的 Worker 名称，例如 `steam-to-notion-scheduler`，无需域名 |
| 密钥（Secret） | `CF_SCHEDULES_TOKEN` | 刚创建的 Cloudflare 只读令牌，省略 `Bearer ` 前缀 |

**Cloudflare 定时** 一栏会把每日单一时刻换算为北京时间，鼠标悬停可看 UTC 原式。复杂规则直接显示 UTC 原式，多条规则分行展示。未添加这三项时整行隐藏。显示「未设置」表示查到的规则列表为空，请按第 5 步添加。显示「读取失败」时检查令牌权限、有效期和 Worker 名称。读取失败只影响展示，定时触发不使用这三项配置。

## 5. 设置或修改自己的触发时间

1. 打开 **设置（Settings）**，向下查找 **触发器（Triggers）→ Cron 触发器（Cron Triggers）**。如果页面显示 **触发事件（Trigger Events）**，点击该栏的 **添加（Add）**，再选 **Cron 触发器（Cron Trigger）**。
2. 如果已有规则，点击该规则旁的 **编辑（Edit）** 修改时间。首次添加时，选择 **自定义（Custom）**，在 **Cron 表达式（Cron expression）** 中填写自己的规则，然后点 **保存（Save）** 或 **添加（Add）**。
3. Cloudflare 使用 **UTC**。每天运行一次的格式为 `分钟 UTC小时 * * *`。北京时间的小时数减 8，结果小于 0 时加 24，分钟照填。下面只列换算示例。

| 希望触发的北京时间 | 对应的 UTC 时间 | Cloudflare Cron 示例 |
| --- | --- | --- |
| 每天 02:15 | 前一天 18:15 | `15 18 * * *` |
| 每天 05:30 | 前一天 21:30 | `30 21 * * *` |
| 每天 09:10 | 当天 01:10 | `10 1 * * *` |

保存后查看规则列表，确认只保留一个每日触发时间。控制台可能用本地时间展示下一次执行，核对时先看时区标注。规则更新可能需要最多约 15 分钟生效。[Cloudflare Cron 文档](https://developers.cloudflare.com/workers/configuration/cron-triggers/)

### 只由 Cloudflare 触发每日同步

已验证 Cloudflare 可以触发后，在自己的 GitHub 仓库打开 **Settings（设置）→ Secrets and variables（密钥和变量）→ Actions → Variables（变量）→ New repository variable（新建仓库变量）**。名称填 `DISABLE_GITHUB_SCHEDULE`，值填 `true`，点击 **Add variable（添加变量）**。请放在仓库变量中。

这样只有 GitHub 原生 `schedule` 的同步任务被跳过，手动按钮、Worker 请求和保活照常工作。不要点击 Disable workflow。删除该变量就能恢复 GitHub 原生定时任务。默认不设置，保证原有 Fork 仍按原方式自动同步。

## 6. 确认第一次自动同步

建议等所选时间自然触发。若当天首次同步前已经玩过游戏，当前脚本可能把这部分新增时长算到前一天。

在 **设置（Settings）→ 可观察性（Observability）** 中确认 **Workers 日志（Workers Logs）** 已开启，勾选「包括调用日志」和「将日志保留到 Workers 仪表板」。查看记录时，打开顶部的 **Observability（可观察性）** 标签。即使使用中文界面，顶部标签也可能显示英文。**Workers 跟踪（Workers Traces）** 可保持关闭。

| 检查位置 | 预期结果 |
| --- | --- |
| Cloudflare → **设置（Settings）→ 触发事件（Trigger Events）→ 查看事件（View events）** | 目标时刻有一次成功的 Cron 事件。新建或改名后的事件列表可能延迟约 30 分钟显示。 |
| Cloudflare → **Observability（可观察性）→ Logs（日志）** | 搜索 `GitHub dispatch request`。后面依次是 Cron 规则、北京时间日期和 UTC 请求时间。看到 `GitHub accepted dispatch` 后可在 GitHub 按运行 ID 核对。 |
| GitHub → **Actions（工作流）→ Steam to Notion Sync** | 查找所选时刻附近的运行，注意页面时区。API 触发的事件为 `workflow_dispatch`，界面可能显示 **Manually run（手动运行）**。原定时任务的事件为 `schedule`（定时运行）。 |
| Notion → **更新记录** | 已初始化的账号，查看当天第一条 `Daily`（每日同步）的 `DateTime`（时间）、`Status`（状态）和错误计数。确认时间符合预期，状态为 `Success`（成功）且错误数为 0。首次初始化时可能是 `Initial`。 |

### 确认结果和推送

在 Cloudflare 的 **Observability（可观察性）→ Logs（日志）** 找到本次 **Scheduled（定时）** 调用，查看 **CPU time（CPU 时间）** 和 **Wall time（总耗时）**。前者才是 CPU 预算，后者包含等待。首次使用建议比对 GitHub 日期、Notion 的 `Daily` 记录和手机上的通知。日志里的 `GitHub accepted dispatch` 表示受理，后面为北京时间日期和运行 ID 或 HTTP 状态码。[查看日志](https://developers.cloudflare.com/workers/observability/logs/workers-logs/) · [同步恢复规则](../RECOVERY.md)

| 检查时的情况 | Worker 操作 |
| --- | --- |
| 当天 Daily 成功且 ErrorNum 为 0 | 报告每日成功和新增条数，0 条也可以是正常同步 |
| 当天 Initial 成功 | 报告初始化完成 |
| 本次任务仍在排队、等待或运行 | 报告仍在运行，不追加任务 |
| 本次运行明确失败或超时，当天无记录或仅有未完成的 Daily | 核对该工作流在 main 上的最近 5 次运行。本次仍为最新且这几次均已结束时，最多追加一次补跑。消息写明是否受理，取得运行 ID 后会附上补跑链接 |
| 当天仅有 SameDayRepeat、记录冲突、查询失败、任务被取消、初始化未完成、已跨日或无法确认首次请求是否受理 | 报告异常或未知，保留现场 |
| 当天已成功，但当前触发或任务异常 | 提示当日已记账并报告本次异常 |

GitHub 和 Notion 的判断以同一北京时间自然日为准。查询时使用本次 GitHub 运行 ID，旧运行和当天的重复刷新都不能替代当天的 `Daily` 记录。微信消息包含简要结论和 GitHub 链接，不包含游戏清单。即使日报设置有误，Worker 仍会尝试触发 GitHub。

每次定时调用只尝试推送一次。Server酱返回受理后仍需确认微信实际收到。若当天没有消息，先看 Cloudflare 是否触发或超限，再查 GitHub 和 Notion，最后查推送通道。单个 Worker 中断时也可能完全没有通知。

## 同步上游更新

1. 在自己 fork 的 **Code（代码）** 页面切换到 `main`，点击 **Sync fork（同步 fork）**，查看上游变更后点击 **Update branch（更新分支）**。若页面提示已是最新版本，可直接检查下表。
2. 保活产生的空提交可能让自己的分支显示领先上游。空提交不改文件，通常可正常合并。若 GitHub 提示文件冲突，按提示创建拉取请求处理冲突，保留自己的修改。[GitHub 同步 fork 说明](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/syncing-a-fork)
3. 根据更新内容完成对应操作。同步仓库代码会保留仓库设置里的 Secrets。Cloudflare 中已部署的 Worker 和 Cron 规则由自己的账号单独管理。

| 上游改动 | 更新 fork 后要做什么 |
| --- | --- |
| 仅修改 Python 同步逻辑或依赖 | 下次 GitHub Actions 运行会读取更新后的 `main`。若版本说明新增了必填项，在自己的仓库补齐。 |
| 修改了 `.github/workflows/` | 在自己的 **Actions** 页面确认相关工作流已启用，核对新版本需要的权限和密钥。 |
| 更新了 `cloudflare/worker.js` | 按第 4 步从已同步的 fork 复制新版代码，覆盖并部署到原来的 Worker，再核对仓库链接。 |
| 只修改了文档 | 直接阅读新版说明即可。 |

## 7. 常见问题与维护

| 现象 | 处理方法 |
| --- | --- |
| 日志出现 `Set GITHUB_REPOSITORY` | 检查「生产」环境中的文本（Text）变量，值应为 `所有者/仓库名`。 |
| 日志出现 `Missing GITHUB_TOKEN` 或 HTTP 401 | 检查「生产」环境中的密钥（Secret）名称和令牌有效期，确认值只含令牌本身。 |
| HTTP 403 | 检查令牌的 Actions 写权限、组织审批、仓库 Actions 使用策略及 API 限额。 |
| HTTP 404 | 核对仓库名、令牌选中的仓库、工作流文件名及访问权限。仓库改名后更新变量。 |
| HTTP 422 | 检查 `main` 分支是否存在、默认分支上的工作流是否声明 `workflow_dispatch`、Actions 是否已启用。 |
| Worker 成功，但看不到同步结果 | 按日志中的运行 ID 进入 GitHub，检查是否仍在排队、运行失败或脚本提前退出。 |
| 计划时间到了却没有运行 | 核对生产版本、UTC 表达式和触发事件历史，再检查 GitHub 工作流是否处于启用状态。 |

**更换令牌**时，先生成新令牌，在 **设置（Settings）→ 运行时变量和密钥（Variables and Secrets）→ 生产（Production）** 找到 `GITHUB_TOKEN`，点击 **编辑（Edit）** 更新密钥并部署。确认新令牌可用后撤销旧令牌。已泄露的令牌应立即撤销。

**暂停外部触发**时，打开该 Worker 的 **设置（Settings）**，找到对应的 Cron 触发器，点击规则旁的 **… → 删除（Delete）**。GitHub 自带的定时任务独立运行。若已关闭 GitHub 原生定时，请先删除 `DISABLE_GITHUB_SCHEDULE` 变量。永久停止外部触发时一并撤销专用令牌和 SendKey。
