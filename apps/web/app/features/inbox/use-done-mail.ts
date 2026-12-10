import {
  getListMailMessagesQueryKey,
  useMarkMailDone,
  useUndoMailDone,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

/** "Done" hides a mail in CareerOS on every device (the API keeps it); it stays in Gmail, which
 * is never changed. The mail is hidden at once and shown again if the API refuses. */
export function useDoneMail() {
  const queryClient = useQueryClient();
  const [hidden, setHidden] = useState<string[]>([]);
  const [last, setLast] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListMailMessagesQueryKey() });
  const mark = useMarkMailDone({ mutation: { onSettled: refresh } });
  const unmark = useUndoMailDone({ mutation: { onSettled: refresh } });
  const show = (id: string) => setHidden((ids) => ids.filter((x) => x !== id));
  return {
    done: new Set(hidden),
    last,
    markDone: (id: string) => {
      if (hidden.includes(id)) return;
      setHidden((ids) => [...ids, id]);
      setLast(id);
      mark.mutate({ mailId: id }, { onError: () => show(id) });
    },
    undo: () => {
      if (!last) return;
      show(last);
      unmark.mutate({ mailId: last });
      setLast(null);
    },
    clearLast: () => setLast(null),
  };
}
