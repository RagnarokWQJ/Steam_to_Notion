# 定时同步与微信日报维护

[返回安装指南](cloudflare/README.md) · [微信没来](#微信没有收到) · [状态页](#读取状态页) · [改时间或暂停](#调整时间暂停和更换令牌) · [更新代码](#同步上游更新) · [按报错查找](#常见问题与维护)

**先看 C「更新记录」里今天的首次同步。** 如果已经有 `Success`，先核对 `ErrorNum`。只缺一条通知时，无需为了补消息重新记账。有 `Running` 或重复记录时，请[先判断能否安全补跑](RECOVERY.md#出错后怎么处理)。

## 微信没有收到

手动点击 GitHub 的 Run workflow 和打开状态页都不发微信。确认是 Cloudflare 定时触发后，从下表第一行往下查，找到最早缺少记录的环节。[不用微信](cloudflare/README.md#不用微信)时，查到 Notion 即可。

| 检查位置 | 预期结果 |
| --- | --- |
| Cloudflare → **设置（Settings）→ 触发事件（Trigger Events）→ 查看事件（View events）** | 目标时刻有一次成功的 Cron 事件。新建或改名后，事件列表可能会延迟显示。 |
| Cloudflare → **Observability（可观察性）→ Logs（日志）** | 搜索 `GitHub dispatch request`。后面依次是 Cron 规则、北京时间日期和 UTC 请求时间。看到 `GitHub accepted dispatch` 后可在 GitHub 按运行 ID 核对。 |
| GitHub → **Actions（工作流）→ Steam to Notion Sync** | 点进运行详情，浏览器地址中 `/actions/runs/` 后的数字即运行 ID。Worker 触发的事件为 `workflow_dispatch`，界面可能显示 **Manually run（手动运行）**。默认配置不会产生每日 `schedule` 记录。 |
| Notion → **更新记录** | 找当天的 `Daily`（每日同步）或 `Initial`（初始化）。确认 `DateTime` 符合预期，`Status` 为 `Success`（成功）且 `ErrorNum` 为 0。同日验收时还会看到 `SameDayRepeat`。 |
| 微信 | 检查触发后约 10 分钟的消息（自定义间隔以实际配置为准）。若提示已受理补跑，请点消息里的链接查看最终结果，Worker 不再发送第二条消息。 |

在 **设置（Settings）→ 可观察性（Observability）** 中确认 **Workers 日志（Workers Logs）** 已开启，勾选「包括调用日志」和「将日志保留到 Workers 仪表板」。查看记录时，打开顶部的 **Observability（可观察性）** 标签。即使使用中文界面，顶部标签也可能显示英文。**Workers 跟踪（Workers Traces）** 可保持关闭。

每次定时调用最多尝试推送一次。Server酱返回受理后仍需确认微信实际收到。若当天没有消息，先看 Cloudflare 是否触发或超限，再查 GitHub 和 Notion，最后查推送通道。单个 Worker 中断时也可能完全没有通知。 [Worker 检查和补跑条件](DESIGN.md#日报和自动补跑) · [Worker 运行限制](DESIGN.md#worker-运行限制)

<details>
<summary>已经完成今天的同步，想提前验收一次微信</summary>

如果今天已完成 `Initial` 或 `Daily`，又想在离开前看到微信，可以在同一北京时间日期内临时把**唯一一条**规则改为至少 30 分钟以后。先确认没有运行中的任务，给检查和恢复原时间都留出余量。这会真实运行一次 `SameDayRepeat`，日报仍引用今天的首次记录。收到后记得改回日常时间并复查只剩一条。今天还没采过样且已经玩过游戏时，不要为了测试抢先运行。

</details>

## 读取状态页

生产网址默认可被知道地址的人打开。页面可见仓库名、最近运行摘要、日报设置情况和可选的定时信息，不会显示令牌。**请勿把这个网址当作私人后台。**

点击 **仓库 · main** 旁的链接，确认打开的是自己 Fork 的 **Actions → Steam to Notion Sync**。若跳到了上游仓库，请检查 `GITHUB_REPOSITORY` 和令牌授权范围。

- **微信日报** 显示「未启用」时只触发同步。「配置未完成」时请核对日报三项配置。显示等待分钟数时已开启检查。状态页不访问 Notion 或 Server酱，也不会主动试发消息。配置完整只能说明变量格式通过检查。
- **右上角时钟** 显示当前北京时间。刷新页面会重新校时。
- **已连接 GitHub** 表示能读取已启用的工作流。等到[首次定时运行](cloudflare/README.md#确认第一次自动同步)，再核对触发权限和 Notion 写入结果。[GitHub 工作流读取与触发权限](https://docs.github.com/en/rest/actions/workflows#get-a-workflow)
- **最近运行（手动 / API）** 显示 GitHub 创建最近一次 `workflow_dispatch` 的北京时间和运行结果。手动点击和 Cloudflare 调用都计入，GitHub 自带的 `schedule` 不计入。没有相应记录时显示「暂无记录」。
- **需要检查** 时按页面提示排查。若只在预览里提示缺少变量，先点「访问」检查生产环境。底部时间是 GitHub 状态的检查时间，结果最多缓存 1 分钟。

没有「Cloudflare 定时」一栏也可以继续。这个可选功能需要额外的 Cloudflare 权限，先完成一次定时验收，需要时再[开启规则显示](cloudflare/README.md#在状态页显示定时规则)。

## 调整时间、暂停和更换令牌

**改时间**　按[北京时间示例和截图](cloudflare/README.md#设置或修改自己的触发时间)或[其他时区换算表](cloudflare/README.md#在其他时区设置触发时间)编辑现有规则。改完核对生产环境中每天只触发一次。

**保留定时，关闭微信日报**　等本轮检查结束，在 Worker 生产环境中一起移除[第 3～5 项](cloudflare/README.md#配置生产环境变量)，保留前两项和 Cron，重新部署。状态页应显示「微信日报 · 未启用」。结果检查和自动补跑也会关闭，GitHub 的仓库密钥不用动。

**暂停自动同步**时，打开该 Worker 的 **设置（Settings）**，找到对应的 Cron 触发器，记下规则后点击旁边的垃圾桶或 **… → 删除（Delete）**。后续定时同步及已启用的日报检查和通知都会暂停。仍可在 GitHub 手动运行。需要改由 GitHub 定时，请按[备用指南](github-schedule/README.md)操作。永久停用外部触发时，请撤销不再使用的专用令牌和 SendKey。

**更换 GitHub 触发令牌**时，先[生成新令牌](cloudflare/README.md#为自己的仓库创建令牌)，在 **设置（Settings）→ 运行时变量和密钥（Variables and Secrets）→ 生产（Production）** 找到 `GITHUB_TOKEN`，点击 **编辑（Edit）** 更新密钥并部署。确认新令牌可用后撤销旧令牌。已泄露的令牌应立即撤销。

**其他凭据更新**　按各自的存放位置替换。[GitHub 仓库密钥](cloudflare/README.md#核对-github-的密钥清单)存同步用的读写连接，[Worker 生产配置](cloudflare/README.md#配置生产环境变量)存只读连接和推送密钥。重新授权时核对原工作区和原表。[更换账号或数据源](RECOVERY.md#更换账号或数据源)会影响计划校验。

## 同步上游更新

等正在运行的同步完成，再更新自己的仓库。更新后保留空白模板的副本、数据源 ID 和所有记录，不需要重新复制或重新初始化。

1. 在自己 Fork 的 **Code（代码）** 页面切换到 `main`，点击 **Sync fork（同步 fork）**，查看上游变更后点击 **Update branch（更新分支）**。若页面提示已是最新版本，可直接检查下表。
2. 若 GitHub 提示文件冲突，请先停下，保存冲突文件名。不要为解决冲突直接点 **Discard changes（丢弃修改）**。有经验的用户可以按提示创建拉取请求处理冲突，保留自己的修改。[GitHub 同步 fork 说明](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/syncing-a-fork)
3. 根据更新内容完成对应操作。同步仓库代码会保留仓库设置里的 Secrets。Cloudflare 中已部署的 Worker 和 Cron 规则由自己的账号单独管理。

| 上游改动 | 更新 Fork 后要做什么 |
| --- | --- |
| 仅修改 Python 同步逻辑或依赖 | 下次 GitHub Actions 运行会读取更新后的 `main`。若版本说明新增了必填项，在自己的仓库补齐。 |
| 修改了 `.github/workflows/` | 在自己的 **Actions** 页面确认 **Steam to Notion Sync** 已启用，复查选用的定时方式。 |
| 更新了 `cloudflare/worker.js` | 仅使用 GitHub 定时的用户无需操作。使用 Cloudflare 的用户[复制新版代码](cloudflare/README.md#替换示例代码并发布)，覆盖并部署到原来的生产 Worker，保留已有变量、密钥和唯一的 Cron。 |
| 只修改了文档 | 直接阅读新版说明即可。 |

**部署 Worker 后**　点 **访问（Visit）**，确认「仓库 · main」打开的是自己的 Fork，核对日报设置和 Cron。状态页不会触发同步，下一次自然触发后[核对实际结果](cloudflare/README.md#确认第一次自动同步)。

## 常见问题与维护

| 现象 | 处理方法 |
| --- | --- |
| 找不到 Run workflow | 查看仓库名是否属于自己，进入 **Actions → Steam to Notion Sync**，启用该工作流。核对默认分支 `main` 的 `workflow_dispatch`。 |
| 初次运行报 `Missing synchronization configuration` | 检查[仓库密钥清单](cloudflare/README.md#核对-github-的密钥清单)，尤其是漏填、错别字、填到了 Variables 或填到了另一个仓库。 |
| GitHub 的 Run sync 提示 Notion 401 / 404 或找不到数据库 | 核实写入令牌、[数据源 ID](NOTION.md#复制数据源-id) 和连接授权范围。表能在浏览器中打开，不代表连接已获授权。 |
| Notion 报 `validation_error`、列名或属性类型错误 | 对照[六表字段字典](dashboard/MANUAL.md#3-六表字段字典)检查报错中的表名、列名和类型，特别是 `Status` 单选和三种时长列。若有 `Running`，保留页面。 |
| 微信提示「无法核实 Notion 更新记录」 | 先查 GitHub 与更新记录，再核对 Worker 的**只读**连接和更新记录数据源。当天记录加上往日未完成计划超过 10 行，或有多条首次记录，也会触发保护。 |
| 有触发记录却没收到微信 | 若已选择微信日报，核实[生产配置总表](cloudflare/README.md#配置生产环境变量)的前五项。若 Worker 日志提示 Server酱未确认受理，检查 Turbo SendKey、消息通道和额度。再到微信查看服务号和消息免打扰。 |
| 提示「请将 GITHUB_REPOSITORY 设为…」 | 检查「生产」环境中的文本（Text）变量，值应为 `所有者/仓库名`。 |
| 提示「缺少 GITHUB_TOKEN」或 GitHub HTTP 401 | 检查「生产」环境中的密钥（Secret）名称和令牌有效期，确认值只含令牌本身。 |
| GitHub HTTP 403 | 检查令牌的 Actions 写权限、组织审批、仓库 Actions 使用策略及 API 限额。 |
| GitHub HTTP 404 | 核对仓库名、令牌选中的仓库、工作流文件名及访问权限。仓库改名后更新变量。 |
| 状态页提示「GitHub 请求超时、连接失败或返回数据异常」 | 在生产环境点 **访问（Visit）**，等一分钟再刷新。若持续出现，去 **Observability → Logs** 查看本次 GET 的错误，另查定时调用和 GitHub 运行记录，避免盲目补跑。 |
| GitHub HTTP 422 | 检查 `main` 分支是否存在、默认分支上的工作流是否声明 `workflow_dispatch`、Actions 是否已启用。 |
| GitHub HTTP 429 | 先停止反复刷新和手动触发，等 GitHub 的限流解除后再核对已有运行。 |
| 微信提示「已记账」并要求核查 | 找到 `Success` 且 `ErrorNum > 0` 的记录，在 Actions 搜索 `PERIOD_CHECK`、`SUMMARY_CHECK`、`PERIOD_READBACK` 或 `Recent games unavailable`，按[恢复指南](RECOVERY.md#统计异常怎么处理)核对。 |
| 微信提示「请人工核查」 | 保留原计划，先核对[创建结果和冲突](RECOVERY.md#需要人工核对的情况)。不要直接删除运行记录。 |
| Worker 成功，但看不到同步结果 | 按日志中的运行 ID 进入 GitHub，检查是否仍在排队、运行失败或脚本提前退出。 |
| 计划时间到了却没有运行 | 核对生产版本、UTC 表达式和触发事件历史，再检查 GitHub 工作流是否处于启用状态。 |
