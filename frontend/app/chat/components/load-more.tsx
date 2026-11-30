import { Button } from "@/components/ui/button";
import type { ChatList } from "@/lib/chat/use-chat-list";
import { COPY } from "@/lib/copy";

// "이전 대화 더 보기" under a member list that has more pages on the server
export function LoadMore({ list }: { list: ChatList }) {
  return (
    <div className="flex flex-col items-center gap-2 pt-1">
      {list.moreFailed && <p role="alert" className="text-[13px] text-danger">{COPY.list.moreFailed}</p>}
      <Button variant="secondary" disabled={list.loadingMore} onClick={list.loadMore}>
        {list.loadingMore ? COPY.list.loadingMore : COPY.list.loadMore}
      </Button>
    </div>
  );
}
