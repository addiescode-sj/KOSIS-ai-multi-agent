import { expect, test } from "@jest/globals";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// Customer screens start on the grid line AppShell places them on (page-layout.ts). A box that centers itself
// (`mx-auto` with a width) leaves that line, so it fails here. Landing and admin have their own layouts.
const ROOT = join(__dirname, "..", "..");
const SKIP = ["components/landing", "components/admin", "app/admin", "node_modules"];
const CENTERED = /className=["'`{][^"'`]*\bmx-auto\b[^"'`]*\b(max-w-|w-\[)|className=["'`{][^"'`]*\b(max-w-|w-\[)[^"'`]*\bmx-auto\b/;

function tsxFiles(dir: string): string[] {
  return readdirSync(join(ROOT, dir), { withFileTypes: true }).flatMap((e) => {
    const rel = `${dir}/${e.name}`;
    if (SKIP.some((s) => rel.startsWith(s))) return [];
    if (e.isDirectory()) return tsxFiles(rel);
    return rel.endsWith(".tsx") ? [rel] : [];
  });
}

test("no customer screen centers its own column (AppShell owns the left edge)", () => {
  const offenders = [...tsxFiles("components"), ...tsxFiles("app")].filter((f) => CENTERED.test(readFileSync(join(ROOT, f), "utf8")));
  expect(offenders).toEqual([]);
});

test("the rule catches a centered column", () => {
  expect(CENTERED.test(`<div className="mx-auto max-w-4xl space-y-4">`)).toBe(true);
  expect(CENTERED.test(`<span className="mx-auto flex size-12">`)).toBe(false); // centering an icon is fine
});
