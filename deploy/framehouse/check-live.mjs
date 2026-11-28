// Run from any machine with Git and Node 22+. All requests are anonymous reads.
import { execFileSync } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";

const origin = "https://studio.psycioxyxs.my";
const repository = "https://github.com/ypyik0669/open-ai-canvas.git";
const target = process.argv[2] || execFileSync("git", ["ls-remote", repository, "refs/heads/main"], {
    encoding: "utf8", timeout: 30000,
}).trim().split(/\s+/)[0];
const wait = Number(process.argv[3] || 0);
if (!/^[0-9a-f]{40}$/.test(target) || !Number.isFinite(wait) || wait < 0) {
    throw new Error("Usage: node check-live.mjs [full-commit] [wait-seconds]");
}
function read(path, accept) {
    return fetch(new URL(path, origin), {
        headers: { Accept: accept, "Cache-Control": "no-cache" },
        redirect: "manual",
        signal: AbortSignal.timeout(12000),
    });
}
async function verify() {
    const version = await read("/studio-version.json", "application/json");
    if (!version.ok || !version.headers.get("content-type")?.includes("application/json")) {
        throw new Error("Release marker is unavailable.");
    }
    const { commit } = await version.json();
    if (commit !== target) throw new Error("Live commit " + commit + ", expected " + target);
    const page = await read("/join", "text/html");
    const entry = (await page.text()).match(/src="(\/assets\/studioEntry-[^"/]+\.js)"/)?.[1];
    if (!page.ok || !entry || !(await read(entry, "*/*")).ok) throw new Error("Invitation entry failed.");
    const gate = await read("/api/studio/director", "application/json");
    if (gate.status !== 401) throw new Error("Unexpected unauthenticated director status " + gate.status);
    console.log("Live commit:", commit, "| Invitation page, JS and workspace access control OK");
}
const deadline = Date.now() + wait * 1000;
while (true) {
    try {
        await verify();
        break;
    } catch (error) {
        if (Date.now() >= deadline) {
            console.error(error.message);
            process.exitCode = 1;
            break;
        }
        await delay(Math.min(10000, deadline - Date.now()));
    }
}
