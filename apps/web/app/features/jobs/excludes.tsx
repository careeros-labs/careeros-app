import {
  type ExcludeInKind,
  getListSearchExcludesQueryKey,
  getSearchJobsQueryKey,
  useAddSearchExclude,
  useDeleteSearchExclude,
  useListSearchExcludes,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { serverReason } from "../../lib/server-reason";

const KIND_WORDS: Record<ExcludeInKind, string> = { company: "Company", keyword: "Word" };

/** CO-SRCH-05: companies (agencies too) and words this person never wants to see in search. */
export function Excludes() {
  const queryClient = useQueryClient();
  const reload = () => {
    void queryClient.invalidateQueries({ queryKey: getListSearchExcludesQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() });
  };
  const list = useListSearchExcludes();
  const add = useAddSearchExclude({ mutation: { onSettled: reload } });
  const remove = useDeleteSearchExclude({ mutation: { onSettled: reload } });
  const [kind, setKind] = useState<ExcludeInKind>("company");
  const [value, setValue] = useState("");
  const items = list.data?.items ?? [];

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!value.trim()) return;
    add.mutate({ data: { kind, value: value.trim() } }, { onSuccess: () => setValue("") });
  }

  return (
    <details className="text-small">
      <summary className="cursor-pointer">Hidden from your search ({items.length})</summary>
      <div className="flex flex-col gap-2 pt-2">
        {items.length > 0 && (
          <ul aria-label="Hidden companies and words" className="flex flex-wrap gap-2">
            {items.map((item) => (
              <li key={item.id} className="flex items-center gap-1 rounded-full bg-soft px-3 py-1">
                <span>
                  {KIND_WORDS[item.kind]}: <bdi>{item.value}</bdi>
                </span>
                <button
                  type="button"
                  aria-label={`Show ${item.value} again`}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate({ excludeId: item.id })}
                  className="px-1 font-medium"
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
        <form
          aria-label="Hide a company or word"
          onSubmit={submit}
          className="flex flex-wrap items-end gap-2"
        >
          <label className="flex flex-col gap-1">
            Hide a
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as ExcludeInKind)}
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
            >
              <option value="company">Company or agency</option>
              <option value="keyword">Word</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            Name or word
            <input
              value={value}
              maxLength={200}
              onChange={(e) => setValue(e.target.value)}
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          <SecondaryButton type="submit" disabled={add.isPending || !value.trim()}>
            Hide
          </SecondaryButton>
        </form>
        {(add.isError || remove.isError) && (
          <p role="alert" className="text-danger">
            {serverReason(add.error ?? remove.error, "That did not work. Try again.")}
          </p>
        )}
      </div>
    </details>
  );
}
