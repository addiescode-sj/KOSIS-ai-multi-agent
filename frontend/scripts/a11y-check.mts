// Accessibility check of the customer screens (T3-78): axe-core (WCAG 2.1 A/AA + best practice) at 1280 and 375px,
// plus sideways overflow at 320px (WCAG 1.4.10). The answer screen is a guest conversation built from
// lib/chat/fixtures.ts (every outcome and chart kind), put in sessionStorage, so no backend is needed.
//
//   cd frontend && npm run dev            # in another shell
//   node scripts/a11y-check.mts [http://localhost:3000]
//
// Playwright is not a dependency of this app: point PLAYWRIGHT_CORE at an installed playwright-core
// (e.g. the one under `npm root -g`/@playwright/cli/node_modules) if `playwright-core` does not resolve.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { ANSWERED, CHARTS, CLARIFY, PARTIAL, REFUSED } from "../lib/chat/fixtures.ts";
import { ChatResult } from "../lib/chat/schemas.ts";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_CORE ?? "playwright-core");
const axe = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");

const base = process.argv[2] ?? "http://localhost:3000";
const FIXTURE = "a11y-fixture";
const PAGES = ["/", "/main", "/chat", "/search?q=%EC%9D%B8%EA%B5%AC", "/login", "/settings", "/logged-out", "/withdrawn", "/nope", `/chat/${FIXTURE}`];

const results = [ANSWERED, REFUSED, CLARIFY, PARTIAL, ...Object.values(CHARTS).map((chart) => ({ ...ANSWERED, chart }))]
  .map((r) => ChatResult.parse(r));
const conversation = JSON.stringify([{
  id: FIXTURE, title: "접근성 점검", threadId: "t", updatedAt: Date.now(),
  messages: results.flatMap((r, i) => [
    { id: `u${i}`, role: "user", parts: [{ type: "text", text: `질문 ${i}` }] },
    { id: `a${i}`, role: "assistant", parts: [{ type: "data-meta", data: { threadId: "t", requestId: `r${i}` } }, { type: "data-result", data: r }] },
  ]),
}]);

// the installed Chrome when there is one, else Playwright's own browser
const browser = await chromium.launch({ channel: "chrome" }).catch(() => chromium.launch());
let failed = 0;
for (const width of [1280, 375, 320]) {
  const page = await browser.newPage({ viewport: { width, height: 900 } });
  await page.addInitScript((c: string) => sessionStorage.setItem("kosis.conversations.v1", c), conversation);
  for (const path of PAGES) {
    await page.goto(base + path, { waitUntil: "networkidle" }).catch(() => {});
    await page.waitForTimeout(1500);
    if (width === 320) {
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (over > 0) failed++;
      console.log(`320 ${path}: overflow ${over}px`);
      continue;
    }
    await page.addScriptTag({ content: axe });
    const violations: { id: string; impact: string; nodes: number }[] = await page.evaluate(async () => {
      const run = await (window as unknown as { axe: { run: (d: Document, o: object) => Promise<{ violations: { id: string; impact: string; nodes: unknown[] }[]; }> } })
        .axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] });
      return run.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length }));
    });
    failed += violations.length;
    console.log(`${width} ${path}: ${violations.length ? violations.map((v) => `${v.id}(${v.impact},${v.nodes})`).join(" ") : "ok"}`);
  }
  await page.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
