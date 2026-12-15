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

function row(status = "Success", mode = "Daily") {
    return { properties: {
        Mode: { select: { name: mode } }, Status: { select: { name: status } },
        DateTime: { date: { start: "2027-01-01T05:20:01+08:00" } },
        ErrorNum: { number: 0 }, CreatedPlaytimeRecordNum: { number: 2 }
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
            return Response.json({ workflow_run_id: 41 + posts.length });
        }
        if (url.endsWith("/actions/runs/42")) return Response.json(run);
        if (url.includes("/runs?")) {
            const recent = [{ ...run, id: opts.newer ? 43 : 42 }];
            if (opts.olderRunning) recent.push({ ...run, id: 41, status: "in_progress" });
            return Response.json({ workflow_runs: recent });
        }
        if (url.includes("api.notion.com")) {
            const filter = JSON.parse(init.body).filter.and;
            if (filter[0].date.on_or_after !== "2027-01-01T00:00:00+08:00" ||
                filter[1].date.before !== "2027-01-02T00:00:00+08:00") errors.push("date");
            if (opts.notAvailable) return Response.json({}, { status: 401 });
            return Response.json({ results: opts.rows ?? [row()], has_more: opts.more || false });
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

const failure = { conclusion: "failure" };
const cases = [
    ["daily", {}, 1, /同步成功/],
    ["daily and later repeat", { rows: [row("Success", "SameDayRepeat"), row()] }, 1, /同步成功/],
    ["failed before plan", { rows: [], run: failure }, 2, /受理补跑/],
    ["interrupted", { rows: [row("Running")], run: failure }, 2, /受理补跑/],
    ["retry in progress", { rows: [row("Running")], run: failure, newer: true }, 1, /其他运行/],
    ["older active run", { rows: [], run: failure, olderRunning: true }, 1, /其他运行/],
    ["queued", { rows: [], run: { status: "queued" } }, 1, /排队/],
    ["in progress", { rows: [], run: { status: "in_progress" } }, 1, /运行/],
    ["success without log", { rows: [] }, 1, /未确认/],
    ["old error", { rows: [row("CompletedWithErrors")], run: failure }, 1, /有错误/],
    ["only repeat", { rows: [row("Success", "SameDayRepeat")], run: failure }, 1, /无法核实/],
    ["ambiguous daily", { rows: [row(), row()], run: failure }, 1, /无法核实/],
    ["Notion failure", { notAvailable: true, run: failure }, 1, /无法核实/],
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
        if (count === 2) assert.match(ctx.details[0], /actions\/runs\/43/);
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
