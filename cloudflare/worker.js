const workflow = "steam-to-notion.yml";
const branch = "main";

// Reuse only the read-only check result for the same Worker environment.
const recentChecks = new WeakMap();

function readConfig(env) {
    const repository = typeof env.GITHUB_REPOSITORY === "string" ? env.GITHUB_REPOSITORY.trim() : "";
    const token = typeof env.GITHUB_TOKEN === "string" ? env.GITHUB_TOKEN.trim() : "";
    const errors = [];
    const validRepository = /^[a-zA-Z0-9-]+\/[a-zA-Z0-9_.-]+$/.test(repository)
        && !repository.endsWith(".git") && !repository.endsWith("/.") && !repository.endsWith("/..");
    if (!validRepository) {
        errors.push("请将 GITHUB_REPOSITORY 设为“用户名/仓库名”，无需网址前缀或 .git。");
    }
    if (!token) {
        errors.push("缺少 GITHUB_TOKEN，请在「运行时变量和密钥」中添加密钥。");
    } else if (!/^[\x21-\x7e]+$/.test(token) || /["']/.test(token)) {
        errors.push("GITHUB_TOKEN 格式有误，请去掉引号、Bearer 前缀和空格。");
    }
    return { repository: validRepository ? repository : "", token, errors };
}

function githubRequest(config, path, options, byRunId = false) {
    const base = byRunId ? "" : `/workflows/${workflow}`;
    const url = `https://api.github.com/repos/${config.repository}/actions${base}${path}`;
    return fetch(url, {
        ...options,
        redirect: "manual",
        headers: {
            "Authorization": `Bearer ${config.token}`,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "steam-to-notion-scheduler",
            "X-GitHub-Api-Version": "2026-03-10"
        }
    });
}

function githubError(status) {
    const hints = {
        401: "令牌无效或已过期，请检查 GITHUB_TOKEN。",
        403: "访问被拒绝，请检查 Actions 权限、组织策略和 API 限额。",
        404: "找不到工作流，请核对仓库名、令牌授权范围和工作流文件名。",
        429: "GitHub 请求过于频繁，请稍后再试。"
    };
    return `GitHub HTTP ${status} · ${hints[status] ?? "暂时无法读取工作流，请稍后重试。"}`;
}

function beijingTime(date) {
    return new Date(date.getTime() + 8 * 3600000).toISOString().slice(0, 19).replace("T", " ");
}

function describeRun(run) {
    const time = beijingTime(new Date(run.created_at));
    const state = run.conclusion || run.status;
    const labels = {
        success: "成功", failure: "失败", timed_out: "超时", cancelled: "已取消",
        skipped: "已跳过", action_required: "需要处理", in_progress: "运行中",
        queued: "排队中", pending: "等待中", requested: "已请求", waiting: "等待中"
    };
    const failed = run.status === "completed" && state !== "success";
    return { text: `${time} · ${labels[state] ?? "状态未知"}`, failed };
}

async function checkWorkflow(config) {
    const result = { checkedAt: new Date(), run: "未检查", errors: [] };
    try {
        const options = { method: "GET", signal: AbortSignal.timeout(6000) };
        const response = await githubRequest(config, "", options);
        if (!response.ok) {
            result.errors.push(githubError(response.status));
            return result;
        }
        const { state } = await response.json();
        if (state !== "active") {
            result.errors.push("请在 GitHub 的 Actions 页面检查并启用 Steam to Notion Sync。");
            return result;
        }

        const runs = await githubRequest(config, `/runs?branch=${branch}&event=workflow_dispatch&per_page=1`, options);
        if (!runs.ok) {
            result.errors.push(githubError(runs.status));
            return result;
        }
        const { workflow_runs } = await runs.json();
        if (!workflow_runs.length) {
            result.run = "暂无记录";
            return result;
        }
        const latest = describeRun(workflow_runs[0]);
        result.run = latest.text;
        if (latest.failed) {
            result.errors.push("上次工作流未成功完成，请在 GitHub Actions 中查看运行日志。");
        }
    } catch {
        result.errors.push("GitHub 请求超时、连接失败或返回数据异常，请稍后刷新。");
    }
    return result;
}

function describeSchedule({ cron }) {
    // Only render Cloudflare's five cron fields. Complex rules stay in UTC.
    if (typeof cron !== "string" || !/^[a-z0-9*#,/ -]+$/i.test(cron)) {
        return "规则异常";
    }
    const rule = cron.trim().replace(/ +/g, " ");
    const daily = /^([0-5]?\d) ([01]?\d|2[0-3]) \* \* \*$/.exec(rule);
    if (!daily) {
        return `${rule} (UTC)`;
    }
    const hour = String((Number(daily[2]) + 8) % 24).padStart(2, "0");
    return `<span title="${rule} (UTC)">每天 ${hour}:${daily[1].padStart(2, "0")}</span>`;
}

// Only the status page uses this optional read-only token.
async function readSchedules(env) {
    const account = String(env.CF_ACCOUNT_ID || "").trim();
    const name = String(env.CF_WORKER_NAME || "").trim();
    const token = String(env.CF_SCHEDULES_TOKEN || "").trim();
    if (!account && !name && !token) {
        return "";
    }
    if (!/^[a-f0-9]{32}$/i.test(account) || !/^[a-z0-9_][a-z0-9_-]*$/.test(name) || !token) {
        return "请检查查询配置";
    }
    try {
        const url = `https://api.cloudflare.com/client/v4/accounts/${account}/workers/scripts/${name}/schedules`;
        const response = await fetch(url, {
            headers: { Authorization: `Bearer ${token}` },
            redirect: "manual",
            signal: AbortSignal.timeout(3000)
        });
        if (!response.ok) {
            return `读取失败 · HTTP ${response.status}`;
        }
        const { success, result } = await response.json();
        if (!success || !Array.isArray(result?.schedules)) {
            return "读取失败";
        }
        return result.schedules.map(describeSchedule).join("<br>") || "未设置";
    } catch {
        return "读取失败";
    }
}

function reportConfig(env) {
    const token = String(env.NOTION_MONITOR_TOKEN || "").trim();
    const source = String(env.NOTION_SYNC_LOG_DATA_SOURCE_ID || "").trim().replaceAll("-", "");
    const key = String(env.SERVERCHAN_SENDKEY || "").trim();
    const minutes = Number(env.CHECK_DELAY_MINUTES || "10");
    const errors = [];
    if (token || source || key) {
        if (!token || !/^[0-9a-f]{32}$/i.test(source)) errors.push("请检查 Notion 只读令牌和更新记录数据源。");
        if (!/^SCT[A-Za-z0-9_-]+$/.test(key)) errors.push("请检查 Server酱 Turbo SendKey。");
        if (!Number.isInteger(minutes) || minutes < 1 || minutes > 12) errors.push("检查间隔应为 1～12 的整数分钟。");
    }
    return { token, source, key, minutes, errors, enabled: Boolean(token && source && key && !errors.length) };
}

async function dispatch(config, day) {
    const response = await githubRequest(config, "/dispatches", {
        method: "POST", signal: AbortSignal.timeout(10000),
        body: JSON.stringify({ ref: branch, inputs: { sync_date: day } })
    });
    if (!response.ok) return { error: githubError(response.status) };
    const result = response.status === 200 ? await response.json() : null;
    const id = result?.workflow_run_id;
    console.log("GitHub accepted dispatch", day, id ?? response.status);
    return { id: Number.isSafeInteger(id) ? id : null };
}

async function githubRun(config, id) {
    const response = await githubRequest(config, `/runs/${id}`, {
        method: "GET", signal: AbortSignal.timeout(8000)
    }, true);
    if (!response.ok) throw new Error(githubError(response.status));
    const run = await response.json();
    if (run.id !== id || run.head_branch !== branch || run.event !== "workflow_dispatch" || !run.status) {
        throw new Error("GitHub 运行信息异常");
    }
    return run;
}

async function readDaily(report, day) {
    const tomorrow = new Date(Date.parse(day + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);
    const response = await fetch(`https://api.notion.com/v1/data_sources/${report.source}/query`, {
        method: "POST", redirect: "manual", signal: AbortSignal.timeout(8000),
        headers: {
            "Authorization": `Bearer ${report.token}`,
            "Content-Type": "application/json",
            "Notion-Version": "2025-09-03"
        },
        body: JSON.stringify({
            filter: { or: [
                { and: [
                    { property: "DateTime", date: { on_or_after: day + "T00:00:00+08:00" } },
                    { property: "DateTime", date: { before: tomorrow + "T00:00:00+08:00" } }
                ] },
                { property: "Status", select: { equals: "Running" } }
            ] },
            page_size: 10
        })
    });
    if (!response.ok) throw new Error("Notion HTTP " + response.status);
    const data = await response.json();
    if (!Array.isArray(data.results) || data.has_more !== false || data.next_cursor != null ||
        ("request_status" in data && data.request_status?.type !== "complete")) {
        throw new Error("Notion 查询不完整");
    }
    let daily = null;
    let pending = null;
    let repeatWarning = false;
    for (const row of data.results) {
        const p = row.properties;
        const mode = p.Mode.select.name;
        const start = p.DateTime.date.start;
        if (typeof start !== "string" || !start.includes("T")) throw new Error("Notion 日期异常");
        const time = beijingTime(new Date(start));
        const status = p.Status.select.name;
        const errors = p.ErrorNum.number;
        if (!["Initial", "Daily", "SameDayRepeat"].includes(mode) ||
            !["Running", "Success", "CompletedWithErrors"].includes(status) || !Number.isInteger(errors) || errors < 0) {
            throw new Error("Notion 更新记录异常");
        }
        if (status !== "Running" && time.slice(0, 10) !== day) throw new Error("Notion 日期异常");
        if (status === "Running") {
            if (pending) throw new Error("存在多个未完成计划");
            pending = { status, mode, errors, prior: time.slice(0, 10) !== day };
            if (pending.prior) continue;
        }
        if (mode === "SameDayRepeat") {
            if (errors || status === "CompletedWithErrors") repeatWarning = true;
            continue;
        }
        if (daily) {
            throw new Error("Notion 更新记录冲突");
        }
        daily = { time: time.slice(11, 16), status, mode, errors, count: p.CreatedPlaytimeRecordNum?.number };
    }
    if (pending && (pending.prior || pending.mode === "SameDayRepeat")) return pending;
    if (daily && repeatWarning) daily.repeatWarning = true;
    if (!daily && data.results.length) throw new Error("只有同日重复记录");
    return daily;
}

async function inspect(config, report, day, first) {
    let daily;
    try {
        daily = await readDaily(report, day);
    } catch {
        return "⚠️ 无法核实 Notion 更新记录，未补跑";
    }
    let run;
    if (first.id) {
        try {
            run = await githubRun(config, first.id);
        } catch {
            return "⚠️ GitHub 运行状态未知，未补跑";
        }
        if (run.status !== "completed") return "⏳ GitHub 仍在排队或运行，未补跑";
    }
    if (daily?.status === "Running" && daily.errors > 0) return "🔴 同步中断，计划已保留，请人工核查";
    if (daily?.prior) return "⚠️ 往日计划未完成，未补跑";
    if (daily?.mode === "SameDayRepeat") return "⚠️ 同日刷新未完成，未补跑";
    if (daily?.repeatWarning) return "⚠️ 同日刷新有异常，请核查更新记录";
    if (daily?.status === "Success" && daily.errors > 0) {
        const count = Number.isInteger(daily.count) ? `，新增 ${daily.count} 条` : "";
        return `⚠️ 已记账${count}，请核查更新记录和统计`;
    }
    if (daily?.status === "Success") {
        if (first.error || (run && run.conclusion !== "success")) return "⚠️ 当日已记账，本次触发或运行异常";
        if (daily.mode === "Initial") return "✅ 初始化完成";
        const count = Number.isInteger(daily.count) ? `，新增 ${daily.count} 条` : "";
        return `✅ 同步成功 ${daily.time}${count}`;
    }
    if (daily && (daily.mode === "Initial" || daily.status !== "Running" || daily.errors)) {
        return "⚠️ 初始化未完成或同步有错误，请检查更新记录";
    }
    // Only a known failed attempt can be retried. A lost dispatch response is ambiguous.
    if (!run || !["failure", "timed_out", "startup_failure"].includes(run.conclusion)) {
        return first.error || "⚠️ 未确认每日同步，未补跑";
    }
    if (run.run_attempt !== 1) return "⚠️ 运行次数异常或已有重试，未补跑";
    if (beijingTime(new Date()).slice(0, 10) !== day) return "⚠️ 已跨日，未补跑";
    try {
        const response = await githubRequest(config, `/runs?branch=${branch}&per_page=5&exclude_pull_requests=true`, {
            method: "GET", signal: AbortSignal.timeout(8000)
        });
        if (!response.ok) return "⚠️ 无法排除其他任务，未补跑";
        const recent = (await response.json()).workflow_runs;
        // Older forks may still have skipped schedules that never ran the sync job.
        const latest = recent.find(item =>
            !(item.event === "schedule" && item.status === "completed" && item.conclusion === "skipped"));
        if (!latest) return "⚠️ 最近记录中未找到本次运行，未补跑";
        if (latest.id !== run.id || latest.run_attempt !== run.run_attempt ||
            recent.some(item => item.status !== "completed")) {
            return "⚠️ 已有其他运行，请检查 GitHub";
        }
    } catch {
        return "⚠️ 无法核实其他运行，未补跑";
    }
    try {
        if (beijingTime(new Date()).slice(0, 10) !== day) return "⚠️ 已跨日，未补跑";
        const retry = await dispatch(config, day);
        if (retry.error) return "🔴 补跑请求失败，" + retry.error;
        first.retryId = retry.id;
        return "🟡 GitHub 已受理补跑，请稍后确认结果";
    } catch {
        return "⚠️ 补跑请求结果未知，请检查 GitHub";
    }
}

async function sendReport(key, title, detail) {
    // Server酱 places the secret in its URL. Never print a fetch exception or follow redirects.
    try {
        const res = await fetch(`https://sctapi.ftqq.com/${key}.send`, {
            method: "POST", body: new URLSearchParams({ title: "Steam " + title, desp: detail }),
            redirect: "manual", signal: AbortSignal.timeout(10000)
        });
        if (res.ok && (await res.json()).code === 0) return;
    } catch {
        // Report a fixed message without disclosing the URL.
    }
    throw new Error("Server酱未确认受理，请检查推送配置。");
}

async function scheduleSync(controller, env) {
    const config = readConfig(env);
    const report = reportConfig(env);
    const day = beijingTime(new Date(controller.scheduledTime)).slice(0, 10);
    const sameDay = beijingTime(new Date()).slice(0, 10) === day;
    let title;
    let first;
    if (config.errors.length || !sameDay) {
        title = sameDay ? config.errors[0] : "⚠️ 定时事件已跨日，未触发";
    } else {
        console.log("GitHub dispatch request", controller.cron, day, new Date().toISOString());
        try {
            first = await dispatch(config, day);
        } catch {
            first = { error: "⚠️ GitHub 未确认触发请求，请检查运行记录" };
        }
        if (report.enabled) {
            try {
                await scheduler.wait(report.minutes * 60000);
                title = await inspect(config, report, day, first);
            } catch {
                title = "⚠️ 检查中断，请核对同步结果";
            }
        } else if (first.error || report.errors.length) {
            title = first.error || report.errors[0];
        } else {
            return; // Existing two-variable installations remain dispatch-only.
        }
    }
    console.log(title);
    if (/^SCT[A-Za-z0-9_-]+$/.test(report.key)) {
        const id = first?.retryId ?? first?.id;
        const path = id ? `runs/${id}` : `workflows/${workflow}`;
        const link = config.repository ? `\n\n[查看 GitHub](https://github.com/${config.repository}/actions/${path})` : "";
        await sendReport(report.key, title, `北京时间 ${beijingTime(new Date())}\n\n${title}${link}`);
    }
    if (!first || first.error || report.errors.length) throw new Error(title);
}

function statusPage(config, result, schedules, report) {
    const checkedAt = beijingTime(result.checkedAt);
    // Start the dial at Beijing time even when the GitHub check is cached.
    const clockSeconds = (Date.now() / 1000 + 8 * 3600) % 43200;
    const issues = [...result.errors, ...report.errors];
    const repository = config.repository;
    const link = repository
        ? `<a href="https://github.com/${repository}/actions/workflows/${workflow}" target="_blank" rel="noopener noreferrer">${repository} ↗</a>`
        : "待配置";

    return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Steam → Notion · 同步状态</title>
<style>
* { box-sizing: border-box }
body { margin: 0; background: #f2f5f8; color: #142d40; font: 14px/1.65 "Inter", "Microsoft YaHei", system-ui, sans-serif }
main { margin: clamp(18px, 8vh, 80px) auto; width: min(540px, 94%); background: white; border: 1px solid #dee6ed; border-radius: 20px; overflow: hidden; box-shadow: 0 12px 40px #1234500a }
header { display: flex; gap: 12px; align-items: center; justify-content: space-between; padding: 16px 24px; color: white; background: linear-gradient(115deg,#122c47,#155567) }
h1, p, dl, dd { margin: 0 }
h1 { font-size: 23px; letter-spacing: -.6px }
.clock { flex: none; width: 60px; height: 60px; color: #91e4d2 }
.clock line { transform-origin: 32px 32px; stroke-linecap: round; animation: turn 43200s linear -${clockSeconds}s infinite }
.clock .minute { animation-duration: 3600s }
.clock .second { animation-duration: 60s }
@keyframes turn { to { transform: rotate(360deg) } }
@media (prefers-reduced-motion: reduce) { .clock .second { display: none } }
section { padding: 6px 24px 14px }
strong { color: #a3f0da; font-size: 13px }
strong::before { content: ""; display: inline-block; width: 8px; height: 8px; margin: 0 8px 2px 0; background: currentColor; border-radius: 50% }
.warning { color: #ffd6a3 }
.issue { padding: 10px 12px; margin-top: 10px; border-radius: 8px; color: #953916; background: #fff2e9; overflow-wrap: anywhere }
dl div { display: flex; flex-wrap: wrap; gap: 2px 16px; padding: 12px 0; border-bottom: 1px solid #edf0f4 }
dt, footer { color: #566a7a }
dd { margin-left: auto; text-align: right; overflow-wrap: anywhere; font-variant-numeric: tabular-nums }
a { color: #09677c; text-decoration: underline; text-underline-offset: 3px }
footer { margin-top: 12px; font-size: 12px }
@media (max-width: 440px) {
    header { padding: 16px }
    h1 { font-size: 19px }
    .clock { width: 52px; height: 52px }
    section { padding: 4px 16px 12px }
    dl div { display: block; padding: 9px 0 }
    dt { font-size: 12px }
    dd { text-align: left }
}
</style>
</head>
<body>
<main>
<header>
  <div>
    <h1>Steam → Notion</h1>
    <strong class="${issues.length ? "warning" : ""}">${issues.length ? "需要检查" : "已连接 GitHub"}</strong>
  </div>
  <svg class="clock" viewBox="0 0 64 64" aria-hidden="true">
    <circle cx="32" cy="32" r="30" fill="#ffffff0a" stroke="currentColor" stroke-width="1.8"/>
    <circle cx="32" cy="32" r="25" fill="none" stroke="currentColor" stroke-width="3" pathLength="60" stroke-dasharray=".5 4.5" stroke-dashoffset=".25"/>
    <line x1="32" y1="32" x2="32" y2="19" stroke="white" stroke-width="4"/>
    <line class="minute" x1="32" y1="32" x2="32" y2="12" stroke="currentColor" stroke-width="3"/>
    <line class="second" x1="32" y1="37" x2="32" y2="10" stroke="#ffcf91" stroke-width="1.2"/>
    <circle cx="32" cy="32" r="2.5" fill="white"/>
  </svg>
</header>
<section>
  ${issues.map(message => `<p class="issue">${message}</p>`).join("")}
  <dl>
    <div><dt>仓库 · ${branch}</dt><dd>${link}</dd></div>
    ${schedules ? `<div><dt>Cloudflare 定时</dt><dd>${schedules}</dd></div>` : ""}
    <div><dt>微信日报</dt><dd>${report.enabled ? `触发后 ${report.minutes} 分钟检查` : report.errors.length ? "配置未完成" : "未启用"}</dd></div>
    <div><dt>最近运行（手动 / API）</dt><dd>${result.run}</dd></div>
  </dl>
  <footer>北京时间 · GitHub 检查于 ${checkedAt}</footer>
</section>
</main>
</body>
</html>`;
}

export default {
    async fetch(request, env) {
        if (new URL(request.url).pathname !== "/") {
            return new Response(null, { status: 404 });
        }
        if (request.method !== "GET" && request.method !== "HEAD") {
            return new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } });
        }
        const headers = {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
        };
        if (request.method === "HEAD") {
            return new Response(null, { headers });
        }
        const config = readConfig(env);
        const schedules = readSchedules(env);
        let result = recentChecks.get(env);
        if (config.errors.length) {
            result = { checkedAt: new Date(), run: "未检查", errors: config.errors };
        } else if (!result || Date.now() - result.checkedAt.getTime() >= 60000) {
            result = await checkWorkflow(config);
            recentChecks.set(env, result);
        }
        return new Response(statusPage(config, result, await schedules, reportConfig(env)), { headers });
    },

    scheduled: scheduleSync
};
