# 备用方案 · 用 GitHub 自带的定时器

[返回项目首页](../README.md) · [默认方案与微信日报](../cloudflare/README.md) · [手动补跑一次](../RECOVERY.md#手动补跑一次)

**仅适用于决定改由 GitHub 定时的用户。** 默认用 Cloudflare 的用户可以跳过整页。两种方式都由 GitHub Actions 执行同一个同步程序，保留 Notion 的中断恢复机制。备用方案需要自己开启，不会在 Cloudflare 故障时自动接管。单独使用 GitHub 定时没有 Worker 的结果检查、自动补跑和微信日报。

**只想临时补跑一次**，直接在自己仓库 **Actions → Steam to Notion Sync → Run workflow** 选择 `main`，日期框留空。操作前确认当前任务和自动检查已结束。详情见[补跑前的检查](../RECOVERY.md#出错后怎么处理)，无需编辑文件。

## 启用每日同步

### 切换前检查

1. 按[首次安装](../cloudflare/README.md#第一次部署)复制完整模板，创建自己的 Fork，完成 Notion 连接授权和五张表的数据源配置。手动同步后，在 C「更新记录」核对 `Initial / Success` 和游戏数。如果已经有 Steam 密钥或自己的关联域名，可跳过创建 Worker 的步骤。此方案无需配置微信或 GitHub 个人访问令牌。
2. 已经完成首次同步就保留仓库密钥和 Notion 记录。要更新代码，见[同步上游更新](../MAINTENANCE.md#同步上游更新)。若已有 `schedule:`，检查原有规则即可。
3. 已配置 Cloudflare 的用户，等本轮同步和微信检查结束后，在 **Workers 和 Pages → 自己的 Worker → 设置 → 触发事件 → Cron 触发器** 记下并删除生产环境的这条定时规则。保留 Worker、代码和密钥，以后可再切回。规则变更[可能需要约 15 分钟生效](https://developers.cloudflare.com/workers/configuration/cron-triggers/)，请避开触发时段。

### 用网页修改三行配置

1. 在**自己副本**的 **Code（代码）** 页选 `main`，依次打开 **.github → workflows → [steam-to-notion.yml](../.github/workflows/steam-to-notion.yml)**。确认上方仓库名属于你，再点右上角铅笔 **Edit this file（编辑文件）**。
2. 找到开头单独一行的 `on:`。将光标移到这行末尾，换行，在原有的 `  workflow_dispatch:` **上面**插入以下三行。复制左侧空格，若编辑器已自动缩进，先清除新行自带的空格。不要按 Tab 键。

```yaml
  schedule:
    - cron: "20 5 * * *"
      timezone: "Asia/Shanghai"
```

3. 这个示例是**每天北京时间 05:20**。这里已指定 `Asia/Shanghai`，直接填北京时间，第一项是分钟、第二项是小时。例如每天 04:35 就改为 `35 4 * * *`。其他地区请在提交前按[当地时区](#在其他时区运行)替换 `Asia/Shanghai`。Cloudflare 使用 UTC，切换时需要重新换算，不能原样搬用它的时间。
4. 对照下面的文件开头，`schedule:` 和 `workflow_dispatch:` 应上下对齐。保留原有日期输入框和后面的 `permissions:`、`concurrency:`、`jobs:` 等所有内容。**下面只供对照，不要用它覆盖整个文件。**

```yaml
name: Steam to Notion Sync

on:
  schedule:
    - cron: "20 5 * * *"
      timezone: "Asia/Shanghai"
  workflow_dispatch:
    inputs:
      sync_date:
        description: "Expected sync date in Beijing (YYYY-MM-DD). Leave blank for manual runs."
        required: false
        type: string
```

5. 点 **Commit changes…（提交更改）**，填一行说明，例如「启用 GitHub 每日定时」。选择直接提交到 `main`，再点 **Commit changes**。如果仓库要求通过拉取请求，合并进默认分支后才生效。
6. 回到 **Actions → Steam to Notion Sync**，若有 **Enable workflow（启用工作流）** 则点击。左侧若显示黄色或红色警告，打开看有无 `Invalid workflow file`，优先检查缩进。确认 **Run workflow** 仍可见。

### 在其他时区运行

如果希望按所在地每天 05:20 运行，保留 `cron: "20 5 * * *"`，仅把 `timezone` 改成当地的 [IANA 时区名称](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)，例如 `America/New_York`、`Europe/London` 或 `Asia/Tokyo`。以纽约为例，用下面三行**替换**原来的定时设置，只留一条规则。

```yaml
  schedule:
    - cron: "20 5 * * *"
      timezone: "America/New_York"
```

GitHub 按指定城市的当地时间处理夏令时，省略 `timezone` 时默认按 UTC。建议避开换季时会跳过或重复的凌晨时段。只想跟北京时间同时运行就保留 `Asia/Shanghai`。修改触发时区后，程序依然[按北京时间划分记账日](../cloudflare/README.md#在其他时区设置触发时间)。手动触发的日期框仍留空。

### 如何确认已经生效

等下一次定时到来后打开 **Actions → Steam to Notion Sync**。应看到事件 **Scheduled（定时）**，点进去检查任务结果，再按北京时间查 Notion 当天的 `Daily / Success` 和 `ErrorNum = 0`。如果当天已经完成过初始化或每日记账，新任务会显示 `SameDayRepeat`。网页手动运行仅能验证脚本可用，不能验证定时已生效。

GitHub 只在默认分支上运行定时任务。高负载时任务可能延迟或被丢弃。公开仓库的 Fork 默认不启用定时工作流，连续 60 天没有仓库活动时，定时工作流也会被停用。参见 [GitHub 定时规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)和[启用工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)。

**每次 Sync fork 更新后**，请回到自己的 `main` 检查新增的三行是否保留。

## 可选的每周保活

[keepalive.yml](keepalive.yml) 放在 `github-schedule/` 下，默认不会运行。只有希望使用 GitHub 原生定时且接受机器人定期向自己仓库写入空提交时才需要考虑这一步。它无法保证准时运行。

1. 在自己的仓库 **Code → github-schedule → keepalive.yml** 点 **Copy raw file（复制原始文件内容）**。回到该仓库首页的文件列表，确认在 `main` 分支和根目录。
2. 点 **Add file（添加文件）→ Create new file（新建文件）**，在文件名栏输入 `.github/workflows/keepalive.yml`（前面有一个点）。粘贴刚才的全部内容，点 **Commit changes** 提交到 `main`。若该目录已有同名文件，先核对旧版内容，避免再建一份。
3. 到 **Actions → Repository Keepalive**，如有提示先启用。可点 **Run workflow** 选择 `main` 验证一次。检查 `enable_workflows` 和 `keepalive_commit` 两个任务。保活成功不会写入游戏数据，也不会发微信。

保活在每周一北京时间 04:17 运行。一个任务用 GitHub 自动提供的令牌检查并尝试启用工作流，保留手动停用的选择。另一个任务在默认分支最近一次提交满 30 天后推送空提交。两者分别需要 `actions: write` 和 `contents: write`。分支保护可能阻止推送，GitHub 也未保证每次启用请求都重置计时。保活无法保证定时任务准点运行。

## 切回 Cloudflare

1. 按[创建空白 Worker](../cloudflare/README.md#登录-cloudflare)和[配置生产环境](../cloudflare/README.md#准备-cloudflare-和触发权限)的步骤准备 Worker，可按需开启微信日报，暂不添加 Cron。等 GitHub 现有同步结束，确认没有未完成的计划。
2. 在自己 `main` 的 `.github/workflows/steam-to-notion.yml` 中只删除上面插入的三行（`schedule`、`cron` 和 `timezone`），保留 `on:`、`workflow_dispatch:` 及所有后续内容，提交更改。**不要停用 Steam to Notion Sync。**
3. 如启用了保活，进入 **Actions → Repository Keepalive → … → Disable workflow（停用工作流）**。也可以移除自己复制到 `.github/workflows/` 中的保活文件。原有 `github-schedule/` 目录里的示例文件可以保留。
4. 回到 Cloudflare [设置一条每日 Cron](../cloudflare/README.md#设置或修改自己的触发时间)，核对[第一次自动同步](../cloudflare/README.md#确认第一次自动同步)。
