import { expect, test } from "@jest/globals";

import { resultFrom } from "../backend/request.ts";
import { CanEnter, canEnterFrom } from "./can-enter.ts";

const read = (status: number, text: string) => canEnterFrom(resultFrom(status, text, CanEnter));

test("only operator: true shows the link (T3-89)", () => {
  expect(read(200, '{"operator":true}')).toBe(true);
  expect(read(200, '{"operator":false}')).toBe(false);
});

test("anything else hides it: another shape, an older operator app, HTML, an outage, no answer", () => {
  for (const body of ['{"operator":"true"}', '{"operator":1}', "{}", "", "null", "<html></html>"]) expect(read(200, body)).toBe(false);
  expect(read(404, '{"detail":"Not Found"}')).toBe(false);
  expect(read(404, "<html></html>")).toBe(false);
  for (const status of [302, 401, 500, 503]) expect(read(status, '{"operator":true}')).toBe(false);
  expect(canEnterFrom({ ok: false, status: null, code: "network", message: "x" })).toBe(false);
});
