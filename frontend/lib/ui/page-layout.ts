// The one page layout of every customer screen (AppShell applies it; screens never place themselves).
// Left edge 10px inside main's padding (p-4/md:p-8), top on the 1st fine grid line (40px).
// From md up (sidebar shown) every column fills 85% of main so wide screens keep little empty space; below md
// the PageWidth max applies. Screens pick a width, never `mx-auto`: page-layout.test.ts fails on a centered column.
export const PAGE_COLUMN = "pt-6 pl-[10px] md:pt-2 md:w-[85%] md:max-w-none";

export const PageWidth = {
  TEXT: "max-w-[760px]", // home, a conversation, settings
  LIST: "max-w-4xl", // the conversation list
  WIDE: "max-w-5xl", // search results
} as const;
export type PageWidth = (typeof PageWidth)[keyof typeof PageWidth];
