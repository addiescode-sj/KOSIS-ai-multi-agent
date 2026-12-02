import { afterAll, beforeAll, beforeEach, expect, test } from "@jest/globals";

import { backStore, rememberBack, safeBack, takeBack } from "./back.ts";

const ORIGIN = "https://kosis.test";
const MIN = 60_000;

// jest runs in node: without a window the store keeps nothing (the server render), so give it a tab's sessionStorage
const data = new Map<string, string>();
const sessionStorage = {
  getItem: (k: string) => data.get(k) ?? null,
  setItem: (k: string, v: string) => void data.set(k, v),
  removeItem: (k: string) => void data.delete(k),
};

beforeAll(() => void Object.defineProperty(globalThis, "window", { value: { sessionStorage }, configurable: true }));
afterAll(() => void Reflect.deleteProperty(globalThis, "window"));
beforeEach(() => backStore.reset());

test("a screen of this site comes back as it was", () => {
  expect(safeBack("/chat/abc?q=1#a", ORIGIN)).toBe("/chat/abc?q=1#a");
  expect(safeBack("/settings", ORIGIN)).toBe("/settings");
});

test("another site, an operator screen or nothing becomes the start page", () => {
  const bad = ["", "https://evil", "//evil.com", "/\\evil.com", "/\t/evil.com", "/.//evil.com", "javascript:alert(1)", "http://[", "/admin", "/admin/x", "/x/../admin"];
  for (const value of bad) expect(safeBack(value, ORIGIN)).toBe("/main");
});

test("an encoded slash stays a path of this site", () => {
  expect(new URL(safeBack("/%2F/evil", ORIGIN), ORIGIN).origin).toBe(ORIGIN);
});

test("the way back is used once, and not after 30 minutes", () => {
  rememberBack("/chat/abc", 0);
  expect(takeBack(ORIGIN, 30 * MIN)).toBe("/chat/abc");
  expect(takeBack(ORIGIN, 30 * MIN)).toBe("/main");
  rememberBack("/chat/abc", 0);
  expect(takeBack(ORIGIN, 30 * MIN + 1)).toBe("/main");
  rememberBack("/chat/abc", 10); // a clock set back is not trusted
  expect(takeBack(ORIGIN, 5)).toBe("/main");
});
