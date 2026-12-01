import { expect, test } from "@jest/globals";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";

// Route segment rule (AGENTS.md "라우트 세그먼트"): every folder with a page.tsx has its own loading.tsx and
// error.tsx, and no <Suspense> is left without a fallback (an empty screen while loading).
const ROOT = join(__dirname, "..", "..");

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const path = join(dir, e.name);
    if (e.isDirectory()) return e.name === "node_modules" ? [] : walk(path);
    return [path];
  });
}

const files = [...walk(join(ROOT, "app")), ...walk(join(ROOT, "components"))].map((f) => relative(ROOT, f));
const BARE_SUSPENSE = /<Suspense\s*>/;

test("every page segment has loading.tsx and error.tsx", () => {
  const pages = files.filter((f) => f.startsWith("app/") && f.endsWith("/page.tsx"));
  const missing = pages.flatMap((p) => {
    const dir = p.slice(0, -"page.tsx".length);
    return ["loading.tsx", "error.tsx"].filter((n) => !files.includes(dir + n)).map((n) => dir + n);
  });
  expect(pages.length).toBeGreaterThan(0);
  expect(missing).toEqual([]);
});

test("no <Suspense> without a fallback", () => {
  const bare = files.filter((f) => f.endsWith(".tsx") && BARE_SUSPENSE.test(readFileSync(join(ROOT, f), "utf8")));
  expect(bare).toEqual([]);
});

test("the bare-Suspense rule", () => {
  expect(BARE_SUSPENSE.test("<Suspense>")).toBe(true);
  expect(BARE_SUSPENSE.test("<Suspense fallback={<RouteLoading />}>")).toBe(false);
});
