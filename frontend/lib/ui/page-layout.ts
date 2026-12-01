// The one page layout of every customer screen (AppShell applies it; screens never place themselves).
// Left edge on the 2nd fine grid line (80px into main at md) and top on the 1st (40px):
// main's padding p-4/md:p-8 + pl/pt below = 40/80px left and 40px top.
// Screens pick a width, never `mx-auto`: page-layout.test.ts fails on a centered page column.
export const PAGE_COLUMN = "pt-6 pl-6 md:pt-2 md:pl-12";

export const PageWidth = {
  TEXT: "max-w-[760px]", // home, a conversation, settings
  LIST: "max-w-4xl", // the conversation list
  WIDE: "max-w-5xl", // search results
} as const;
export type PageWidth = (typeof PageWidth)[keyof typeof PageWidth];
