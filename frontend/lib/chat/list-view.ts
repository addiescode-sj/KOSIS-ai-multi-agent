import type { ChatList } from "./use-chat-list.ts";
import { COPY } from "../copy.ts";

// What the /chat list body shows, decided once from the list state (one branch per value, app/chat/components).
export const ListBody = {
  ERROR: "error", // nothing could be read
  LOADING: "loading", // the first page is on its way
  ITEMS: "items", // rows to show
  EMPTY: "empty", // nothing to show: see EmptyReason
} as const;
export type ListBody = (typeof ListBody)[keyof typeof ListBody];

// Why an empty list is empty, each with its sentence
export const EmptyReason = {
  NO_CHATS: "no_chats",
  NO_MATCH_SO_FAR: "no_match_so_far", // the pages read so far have no match, more pages on the server
  NO_MATCH: "no_match",
} as const;
export type EmptyReason = (typeof EmptyReason)[keyof typeof EmptyReason];

export const EMPTY_MESSAGE: Record<EmptyReason, string> = {
  [EmptyReason.NO_CHATS]: COPY.list.empty.none,
  [EmptyReason.NO_MATCH_SO_FAR]: COPY.list.empty.noMatchSoFar,
  [EmptyReason.NO_MATCH]: COPY.list.empty.noMatch,
};

type ListState = Pick<ChatList, "error" | "loading" | "items" | "more" | "member">;

export function listBodyOf(list: ListState, shown: number): ListBody {
  if (list.error) return ListBody.ERROR;
  if (list.loading) return ListBody.LOADING;
  return shown > 0 ? ListBody.ITEMS : ListBody.EMPTY;
}

export function emptyReasonOf(list: ListState): EmptyReason {
  if (list.items.length === 0) return EmptyReason.NO_CHATS;
  return list.more ? EmptyReason.NO_MATCH_SO_FAR : EmptyReason.NO_MATCH;
}

// A guest sees the login prompt under the list once it is there (a member is already logged in)
export function showsLoginPrompt(list: ListState): boolean {
  return !list.member && !list.loading;
}

export const LIST_SUB = COPY.list.sub;
// a guest's search reads every question and answer; the server list has titles only
export const SEARCH_PLACEHOLDER = COPY.list.search;
