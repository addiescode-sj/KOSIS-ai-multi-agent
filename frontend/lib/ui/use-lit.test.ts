import { afterEach, beforeEach, describe, expect, it, jest } from "@jest/globals";

import { typingPulse } from "./use-lit";

function fakeElement() {
  const attrs = new Set<string>();
  return {
    attrs,
    setAttribute: (name: string) => void attrs.add(name),
    removeAttribute: (name: string) => void attrs.delete(name),
  };
}

describe("typingPulse", () => {
  beforeEach(() => { jest.useFakeTimers(); });
  afterEach(() => { jest.useRealTimers(); });

  it("holds data-typing until the hold passes after the last key", () => {
    const el = fakeElement();
    const t = typingPulse(900);
    t.pulse(el);
    jest.advanceTimersByTime(600);
    t.pulse(el); // a second key restarts the hold
    jest.advanceTimersByTime(600);
    expect(el.attrs.has("data-typing")).toBe(true);
    jest.advanceTimersByTime(300);
    expect(el.attrs.has("data-typing")).toBe(false);
  });

  it("does nothing without an element and clears nothing after cancel", () => {
    expect(() => typingPulse().pulse(null)).not.toThrow();
    const el = fakeElement();
    const t = typingPulse(900);
    t.pulse(el);
    t.cancel();
    jest.advanceTimersByTime(2000);
    expect(el.attrs.has("data-typing")).toBe(true); // unmounted: the node is gone anyway
  });
});
