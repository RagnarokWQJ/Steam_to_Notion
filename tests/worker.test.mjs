import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const code = await readFile(new URL("../cloudflare/worker.js", import.meta.url), "utf8");
const { default: worker } = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"));
const scheduledTime = Date.parse("2026-12-31T21:20:00Z");
const trigger = { scheduledTime, cron: "20 21 * * *" };
const github = { GITHUB_TOKEN: "fakeGH", GITHUB_REPOSITORY: "my/fork" };
const env = { ...github, NOTION_MONITOR_TOKEN: "fakeNotion", NOTION_SYNC_LOG_DATA_SOURCE_ID: "a".repeat(32),
    SERVERCHAN_SENDKEY: "SCTfake" };
const RealDate = Date;
const realFetch = globalThis.fetch;

function row(status = "Success", mode = "Daily", errors = 0, date = "2027-01-01") {
    return { properties: {
        Mode: { select: { name: mode } }, Status: { select: { name: status } },
        DateTime: { date: { start: date + "T05:20:01+08:00" } },
        ErrorNum: { number: errors }, CreatedPlaytimeRecordNum: { number: 2 }
    } };
}

function fixture(t, opts = {}) {
    const posts = [], messages = [], waits = [], calls = [], errors = [], details = [];
    const run = { head_branch: "main", id: 42, event: "workflow_dispatch", status: "completed",
        conclusion: "success", run_attempt: 1, ...opts.run };
    let now = scheduledTime;
    globalThis.Date = class extends RealDate {
        constructor(...args) { super(...(args.length ? args : [now])); }
        static now() { return now; }
    };
    globalThis.scheduler = { async wait(ms) { waits.push(ms); now += opts.crossDay ? 86400000 : ms; } };
    globalThis.fetch = async (url, init) => {
        calls.push(url);
        if (url.endsWith("/dispatches")) {
            posts.push(JSON.parse(init.body));
            if (opts.lost) throw new Error("lost");
            if (opts.rejected) return Response.json({}, { status: 403 });
            return Response.json({ workflow_run_id: posts.length === 1 ? 42 : 50 });
        }
        if (url.endsWith("/actions/runs/42")) return Response.json(run);
        if (url.includes("/runs?")) {
            return Response.json({ workflow_runs: opts.recent ?? [run] });
        }
        if (url.includes("api.notion.com")) {
            const [date, pending] = JSON.parse(init.body).filter.or;
            const filter = date.and;
            if (pending.property !== "Status" || pending.select.equals !== "Running") errors.push("pending");
            if (filter[0].date.on_or_after !== "2027-01-01T00:00:00+08:00" ||
                filter[1].date.before !== "2027-01-02T00:00:00+08:00") errors.push("date");
            if (opts.notAvailable) return Response.json({}, { status: 401 });
            return Response.json({ results: opts.rows ?? [row()], has_more: opts.more || false, ...opts.page });
        }
        if (url.endsWith("SCTfake.send")) {
            messages.push(init.body.get("title"));
            details.push(init.body.get("desp"));
            if (opts.pushError) throw new Error("secret URL " + url);
            return Response.json({ code: 0 });
        }
        if (url.endsWith("steam-to-notion.yml")) return Response.json({ state: "active" });
        errors.push(url);
        throw new Error("network disabled");
    };
    const log = console.log;
    console.log = () => {};
    t.after(() => {
        console.log = log;
        globalThis.Date = RealDate;
        globalThis.fetch = realFetch;
        delete globalThis.scheduler;
        assert.deepEqual(errors, []);
        for (const post of posts) assert.deepEqual(post, { ref: "main", inputs: { sync_date: "2027-01-01" } });
    });
    return { messages, posts, waits, calls, details };
}

const failure = { id: 42, event: "workflow_dispatch", status: "completed", conclusion: "failure", run_attempt: 1 };
const skippedSchedule = { ...failure, id: 43, event: "schedule", conclusion: "skipped" };
const active = { ...failure, id: 41, status: "in_progress", conclusion: null };
const cases = [
    ["daily", {}, 1, /同步成功/],
    ["daily and later repeat", { rows: [row("Success", "SameDayRepeat"), row()] }, 1, /同步成功/],
    ["prior pending", { rows: [row("Running", "Daily", 0, "2026-12-31")], run: failure }, 1, /往日/],
    ["manual review", { rows: [row("Running", "Daily", 1)], run: failure }, 1, /人工/],
    ["statistics deferred", { rows: [row("Success", "Daily", 1)] }, 1, /已记账.*统计/],
    ["repeat blocked", { rows: [row(), row("Running", "SameDayRepeat")], run: failure }, 1, /刷新未完成/],
    ["repeat warning", { rows: [row(), row("Success", "SameDayRepeat", 1)] }, 1, /刷新有异常/],
    ["two unfinished plans", { rows: [row("Running"), row("Running", "SameDayRepeat")], run: failure }, 1, /无法核实/],
    ["rerun of first job", { rows: [], run: { ...failure, run_attempt: 2 } }, 1, /未补跑/],
    ["failed before plan", { rows: [], run: failure }, 2, /受理补跑/],
    ["interrupted", { rows: [row("Running")], run: failure }, 2, /受理补跑/],
    ["newer dispatch", { rows: [row("Running")], run: failure, recent: [{ ...failure, id: 43 }, failure] }, 1, /其他运行/],
    ["older active run", { rows: [], run: failure, recent: [failure, active] }, 1, /其他运行/],
    ["skipped schedule after failure", { rows: [], run: failure, recent: [skippedSchedule, failure] }, 2, /受理补跑/],
    ["multiple skipped schedules after interruption", { rows: [row("Running")], run: failure,
        recent: [{ ...skippedSchedule, id: 44 }, skippedSchedule, failure] }, 2, /受理补跑/],
    ["older active run behind skip", { rows: [], run: failure, recent: [skippedSchedule, failure, active] }, 1, /其他运行/],
    ["successful schedule behind skip", { rows: [], run: failure,
        recent: [{ ...skippedSchedule, id: 44 }, { ...skippedSchedule, conclusion: "success" }, failure] }, 1, /其他运行/],
    ["queued schedule", { rows: [], run: failure,
        recent: [{ ...skippedSchedule, status: "queued", conclusion: null }, failure] }, 1, /其他运行/],
    ["cancelled schedule", { rows: [], run: failure,
        recent: [{ ...skippedSchedule, conclusion: "cancelled" }, failure] }, 1, /其他运行/],
    ["skipped manual dispatch", { rows: [], run: failure,
        recent: [{ ...skippedSchedule, event: "workflow_dispatch" }, failure] }, 1, /其他运行/],
    ["newer attempt behind skip", { rows: [], run: failure,
        recent: [skippedSchedule, { ...failure, run_attempt: 2 }] }, 1, /其他运行/],
    ["only skipped schedules in recent runs", { rows: [], run: failure,
        recent: Array.from({ length: 5 }, (_, i) => ({ ...skippedSchedule, id: 47 - i })) }, 1, /未补跑/],
    ["queued", { rows: [], run: { status: "queued" } }, 1, /排队/],
    ["in progress", { rows: [], run: { status: "in_progress" } }, 1, /运行/],
    ["success without log", { rows: [] }, 1, /未确认/],
    ["old error", { rows: [row("CompletedWithErrors")], run: failure }, 1, /有错误/],
    ["only repeat", { rows: [row("Success", "SameDayRepeat")], run: failure }, 1, /无法核实/],
    ["ambiguous daily", { rows: [row(), row()], run: failure }, 1, /无法核实/],
    ["Notion failure", { notAvailable: true, run: failure }, 1, /无法核实/],
    ["incomplete result", { rows: [], page: { request_status: { type: "incomplete" } }, run: failure }, 1, /无法核实/],
    ["dangling cursor", { rows: [], page: { next_cursor: "lost" }, run: failure }, 1, /无法核实/],
    ["invalid query status", { rows: [], page: { request_status: null }, run: failure }, 1, /无法核实/],
    ["prior repeat", { rows: [row(), row("Success", "SameDayRepeat", 0, "2026-12-31")] }, 1, /无法核实/],
    ["partial query", { more: true, run: failure }, 1, /无法核实/],
    ["day changed", { rows: [], crossDay: true, run: failure }, 1, /跨日/],
    ["initialization", { rows: [row("Running", "Initial")], run: failure }, 1, /初始化未完成/],
    ["lost dispatch response", { lost: true, rows: [] }, 1, /未确认触发/],
    ["denied", { rejected: true, rows: [] }, 1, /403/],
];
for (const [name, opts, count, pattern] of cases) {
    test(name, async t => {
        const ctx = fixture(t, opts);
        const call = worker.scheduled(trigger, env);
        if (opts.lost || opts.rejected) await assert.rejects(call);
        else await call;
        assert.equal(ctx.posts.length, count);
        assert.equal(ctx.messages.length, 1);
        assert.match(ctx.messages[0], pattern);
        if (count === 2) assert.match(ctx.details[0], /actions\/runs\/50/);
        assert.deepEqual(ctx.waits, [600000]);
    });
}

test("old Worker variables still dispatch", async t => {
    const ctx = fixture(t);
    await worker.scheduled(trigger, github);
    assert.equal(ctx.calls.length, 1);
    assert.equal(ctx.posts.length, 1);
    assert.equal(ctx.waits.length, 0);
});

test("notification errors do not leak the SendKey", async t => {
    const ctx = fixture(t, { pushError: true });
    await assert.rejects(worker.scheduled(trigger, { ...env, CHECK_DELAY_MINUTES: "8" }),
        e => e.message.includes("未确认受理") && !e.message.includes(env.SERVERCHAN_SENDKEY));
    assert.equal(ctx.messages.length, 1);
    assert.deepEqual(ctx.waits, [480000]);
});

test("public status page never calls Notion or ServerChan", async t => {
    const ctx = fixture(t);
    const text = await (await worker.fetch(new Request("https://worker.example/"), env)).text();
    assert.match(text, /10 分钟/);
    assert.doesNotMatch(text, /fake/);
    assert.equal(ctx.calls.length, 2);
    assert.equal(ctx.messages.length + ctx.posts.length, 0);
});
