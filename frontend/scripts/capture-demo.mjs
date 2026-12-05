// Record the backend's real `result` event for each home-screen example into fixtures/demo.json (demo branch).
// Run while the backend is up:  cd frontend && BACKEND_URL=http://localhost:8000 node scripts/capture-demo.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";

const backend = process.env.BACKEND_URL ?? "http://localhost:8000";
// EXAMPLES is COPY.home.examples in a TS module; read the array literal instead of compiling it
const src = readFileSync(new URL("../lib/copy.ts", import.meta.url), "utf8");
const examples = [...src.match(/examples: \[([\s\S]*?)\]/)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);

const out = {};
for (const question of examples) {
  const res = await fetch(`${backend}/chat/stream`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-session-id": randomUUID() }, // a fresh guest thread per question
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error(`${question}: HTTP ${res.status} ${await res.text()}`);
  const text = (await res.text()).replace(/\r\n?/g, "\n");
  const block = text.split("\n\n").find((b) => b.split("\n").includes("event: result"));
  if (!block) throw new Error(`${question}: no result event\n${text.slice(-500)}`);
  const data = block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).replace(/^ /, "")).join("\n");
  out[question] = JSON.parse(data);
  console.log(`${question} -> ${out[question].outcome}`);
}
writeFileSync(new URL("../fixtures/demo.json", import.meta.url), JSON.stringify(out, null, 2) + "\n");
