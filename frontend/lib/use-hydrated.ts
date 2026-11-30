import { useSyncExternalStore } from "react";

const noSubscribe = () => () => {};

// false on the server and during hydration, true after: for parts whose code loads only once the page is live
// (T3-64 / T3-71), so the server HTML and the first client render stay the same.
export const useHydrated = () => useSyncExternalStore(noSubscribe, () => true, () => false);
