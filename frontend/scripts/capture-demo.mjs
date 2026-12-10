// Record the backend's real `result` event for every turn of the home-screen scenarios into fixtures/demo.json
// (demo branch). Turns of one scenario share a thread, so follow-ups carry the context.
// Run while the backend is up:  cd frontend && BACKEND_URL=http://localhost:8000 node scripts/capture-demo.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";

const backend = process.env.BACKEND_URL ?? "http://localhost:8000";
const scenarios = JSON.parse(readFileSync(new URL("../fixtures/demo-scenarios.json", import.meta.url), "utf8"));

// One turn: the data of the named SSE events
async function ask(question, threadId, sessionId) {
  const res = await fetch(`${backend}/chat/stream`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-session-id": sessionId },
    body: JSON.stringify({ question, thread_id: threadId }),
  });
  if (!res.ok) throw new Error(`${question}: HTTP ${res.status} ${await res.text()}`);
  const text = (await res.text()).replace(/\r\n?/g, "\n");
  const dataOf = (event) => {
    const block = text.split("\n\n").find((b) => b.split("\n").includes(`event: ${event}`));
    if (!block) throw new Error(`${question}: no ${event} event\n${text.slice(-500)}`);
    return JSON.parse(block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).replace(/^ /, "")).join("\n"));
  };
  return { threadId: dataOf("meta").thread_id, result: dataOf("result") };
}

const out = {};
for (const turns of scenarios) {
  const sessionId = randomUUID(); // a fresh guest thread per scenario
  let threadId = null;
  for (const question of turns) {
    const turn = await ask(question, threadId, sessionId);
    threadId = turn.threadId;
    out[question] = turn.result;
    console.log(`${question}\n  -> [${turn.result.outcome}] ${turn.result.answer}`);
  }
}
writeFileSync(new URL("../fixtures/demo.json", import.meta.url), JSON.stringify(out, null, 2) + "\n");
