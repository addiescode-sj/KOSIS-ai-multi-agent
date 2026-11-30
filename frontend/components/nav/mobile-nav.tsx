"use client";

import { Drawer } from "./drawer";
import { SearchForm } from "./search-form";
import { SidebarContent } from "./sidebar-content";

// Below 768px the sidebar is hidden (app-shell), so the header gets a ☰ button that slides the same SidebarContent
// in from the left (T3-64), with the search box on top. The drawer itself is the shared Drawer (T3-71).
export function MobileNav({ query }: { query?: string }) {
  return (
    <Drawer title="메뉴">
      {(close) => <SidebarContent search={<SearchForm query={query} className="flex" onSearch={close} />} />}
    </Drawer>
  );
}
