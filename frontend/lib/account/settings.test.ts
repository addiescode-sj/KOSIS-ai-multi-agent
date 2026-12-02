import { expect, test } from "@jest/globals";

import { nameOf, validName } from "./settings.ts";

test("the shown name is the display name, else the Kakao nickname; names are 1..20 characters", () => {
  expect(nameOf({ display_name: null, nickname: "김통계" })).toBe("김통계");
  expect(nameOf({ display_name: "  ", nickname: "김통계" })).toBe("김통계");
  expect(nameOf({ display_name: "통계왕", nickname: "김통계" })).toBe("통계왕");
  expect([validName(" "), validName("가"), validName("가".repeat(21))]).toEqual([false, true, false]);
});
