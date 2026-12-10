import {
  type EvidenceOut,
  getListEvidenceQueryKey,
  useCreateEvidence,
  useDeleteEvidence,
  useListCaseStudies,
  useImportEvidenceFromResume,
  useListEvidence,
  useUpdateEvidence,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { focusAfterRemove, focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";
import { serverReason } from "../../lib/server-reason";
import { Briefs } from "./briefs";
import { CaseStudies } from "./case-studies";
import { Interview } from "./interview";

const box = "rounded-2xl border border-line-strong bg-surface p-2";

function useReload() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: getListEvidenceQueryKey() });
}

function Story({ item, headingId }: { item: EvidenceOut; headingId: string }) {
  const reload = useReload();
  const ask = useAskFirst();
  const self = useRef<HTMLLIElement>(null);
  const confirm = useUpdateEvidence({
    request: { headers: { "If-Match": `"${item.version}"` } },
    mutation: { onSettled: reload },
  });
  const remove = useDeleteEvidence({ mutation: { onSettled: reload } });
  // CO-UX-11: say what the delete touches. The case studies stay; they say a source is gone.
  const studies = useListCaseStudies();
  const using = (studies.data?.items ?? []).filter((s) => s.evidence_ids.includes(item.id)).length;
  return (
    <li ref={self} className="flex flex-col gap-1 rounded-2xl border border-line p-3">
      <p dir="auto">{item.action ?? item.built}</p>
      {item.result && (
        <p dir="auto" className="text-small">
          What changed: {item.result}
        </p>
      )}
      <p className="text-small text-muted">
        {[
          item.where,
          item.skills?.length ? item.skills.join(", ") : null,
          item.source_line ? `resume line ${item.source_line}` : null,
          item.from_interview ? "from the interview" : null,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <div className="flex flex-wrap gap-2">
        {!item.verified && (
          <SecondaryButton
            busy={confirm.isPending}
            onClick={() => confirm.mutate({ evidenceId: item.id, data: { verified: true } })}
          >
            Confirm
          </SecondaryButton>
        )}
        {ask.asking ? (
          <>
            {using > 0 && (
              <p className="basis-full text-small">
                {using === 1 ? "1 case study uses" : `${using} case studies use`} this story; it
                will say a source is gone.
              </p>
            )}
            <SecondaryButton
              busy={remove.isPending}
              onClick={() =>
                remove.mutate(
                  { evidenceId: item.id },
                  {
                    onSuccess: () =>
                      focusAfterRemove(self.current, document.getElementById(headingId)),
                  },
                )
              }
              onKeyDown={ask.keepOnEscape}
            >
              Yes, delete
            </SecondaryButton>
            <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
              Keep it
            </SecondaryButton>
          </>
        ) : (
          <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
            Delete
          </SecondaryButton>
        )}
      </div>
      {(confirm.isError || remove.isError) && (
        <p role="alert" className="text-small text-danger">
          {serverReason(confirm.error ?? remove.error, "That did not work. Try again.")}
        </p>
      )}
    </li>
  );
}

function AddStory() {
  const reload = useReload();
  const create = useCreateEvidence({ mutation: { onSettled: reload } });
  const [action, setAction] = useState("");
  const [where, setWhere] = useState("");
  const [result, setResult] = useState("");
  const [skills, setSkills] = useState("");
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!action.trim()) return setProblem("Say what you did.");
    setProblem("");
    const list = skills
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    create.mutate(
      {
        data: {
          action: action.trim(),
          ...(where.trim() ? { where: where.trim() } : {}),
          ...(result.trim() ? { result: result.trim() } : {}),
          ...(list.length ? { skills: list } : {}),
        },
      },
      {
        onSuccess: () => {
          setAction("");
          setWhere("");
          setResult("");
          setSkills("");
        },
      },
    );
  }

  return (
    <form
      aria-label="Add a story"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        What you did
        <textarea
          value={action}
          rows={2}
          maxLength={2000}
          onChange={(e) => setAction(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Where (employer or project)
        <input
          value={where}
          maxLength={200}
          onChange={(e) => setWhere(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        What changed (only numbers you can stand behind)
        <input
          value={result}
          maxLength={2000}
          onChange={(e) => setResult(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Skills used (comma between)
        <input value={skills} onChange={(e) => setSkills(e.target.value)} className={box} />
      </label>
      <div>
        <PrimaryButton type="submit" busy={create.isPending}>
          Save story
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ||
          (create.isError
            ? serverReason(create.error, "The story could not be saved. Try again.")
            : "")}
      </p>
    </form>
  );
}

/** S27: the person's own true stories, the proof each gives a skill, and drafts to confirm. */
export function EvidencePage() {
  const draftsId = useId();
  const storiesId = useId();
  const reload = useReload();
  const evidence = useListEvidence();
  const importer = useImportEvidenceFromResume({ mutation: { onSettled: reload } });

  let body;
  if (evidence.isPending) {
    body = <div aria-hidden="true" className="h-40 rounded-card bg-soft" />;
  } else if (evidence.isError) {
    body = (
      <LoadError
        what="Your stories"
        error={evidence.error}
        onRetry={() => void evidence.refetch()}
      />
    );
  } else {
    const data = evidence.data;
    const drafts = data.items.filter((i) => !i.verified);
    const stories = data.items.filter((i) => i.verified);
    const proven = data.proof.filter((p) => p.level === "proven").length;
    const mentioned = data.proof.filter((p) => p.level === "mentioned").length;
    const draftsTitle = `${drafts.length} ${drafts.length === 1 ? "draft waits" : "drafts wait"} for your OK`;
    body = (
      <>
        <p>
          {proven} {proven === 1 ? "skill" : "skills"} proven, {mentioned} mentioned.
        </p>
        {data.proof.length > 0 && (
          <ul aria-label="Proof per skill" className="flex flex-wrap gap-2 text-small">
            {data.proof.map((p) => (
              <li key={p.skill} className="rounded-full bg-soft px-3 py-1">
                <bdi>{p.skill}</bdi>: {p.level}
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <SecondaryButton busy={importer.isPending} onClick={() => importer.mutate()}>
            Bring in lines from my resume
          </SecondaryButton>
          <output className="text-small">
            {importer.data?.message ?? (importer.isError ? "That did not work. Try again." : "")}
          </output>
        </div>
        {drafts.length > 0 && (
          <section aria-labelledby={draftsId} className="flex flex-col gap-2">
            <h2 id={draftsId} className="text-h2 font-semibold">
              {draftsTitle}
            </h2>
            <ul className="flex flex-col gap-2">
              {/* The drafts heading goes with the last draft, so Your stories is the fallback. */}
              {drafts.map((d) => (
                <Story key={d.id} item={d} headingId={storiesId} />
              ))}
            </ul>
          </section>
        )}
        <section aria-labelledby={storiesId} className="flex flex-col gap-2">
          <h2 id={storiesId} tabIndex={-1} className="text-h2 font-semibold">
            Your stories
          </h2>
          {stories.length === 0 ? (
            <p>No confirmed stories yet.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {stories.map((s) => (
                <Story key={s.id} item={s} headingId={storiesId} />
              ))}
            </ul>
          )}
        </section>
        <Interview />
        <Briefs />
        <AddStory />
        <CaseStudies stories={stories} />
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="Evidence bank"
        purpose="True stories about your work. A skill is proven only by a story you confirmed."
      />
      <div className="flex max-w-3xl flex-col gap-5">{body}</div>
    </>
  );
}
