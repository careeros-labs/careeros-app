import { jobFromJsonLd } from "@careeros/fill-core";

export type JobPreview = {
  title: string;
  company: string;
  location: string;
  employmentType: string;
  pay: string;
  datePosted: string;
  applyHost: string;
};

/**
 * Injected into the page on the user's click, so it must use nothing from outside its own body.
 * It reads only the JSON-LD script text: no form values, cookies or other page text.
 */
export function readJsonLdBlocks(): string[] {
  const blocks: string[] = [];
  let size = 0;
  for (const node of document.querySelectorAll('script[type="application/ld+json"]')) {
    const text = node.textContent ?? "";
    size += text.length;
    if (size > 1_000_000) break;
    blocks.push(text);
  }
  return blocks;
}

/** The page's answer is untrusted: anything but a list of strings counts as no job. */
export function previewFromBlocks(blocks: unknown): JobPreview | null {
  if (!Array.isArray(blocks) || !blocks.every((b): b is string => typeof b === "string"))
    return null;
  const job = jobFromJsonLd(blocks);
  if (!job) return null;
  const { applyUrl, ...rest } = job;
  // applyUrl already passed safeHttpUrl, so it parses.
  return { ...rest, applyHost: applyUrl ? new URL(applyUrl).host : "" };
}

const ROWS: [keyof JobPreview, string][] = [
  ["title", "Role"],
  ["company", "Company"],
  ["location", "Location"],
  ["employmentType", "Type"],
  ["pay", "Pay"],
  ["datePosted", "Posted"],
  ["applyHost", "Apply at"],
];

/** Page text is only ever set with textContent. */
export function showPreview(box: HTMLElement, preview: JobPreview | null): void {
  const doc = box.ownerDocument;
  if (!preview) {
    box.textContent = "This page doesn't describe a job in a way we can read.";
    return;
  }
  const list = doc.createElement("dl");
  for (const [key, name] of ROWS) {
    const term = doc.createElement("dt");
    term.textContent = name;
    const value = doc.createElement("dd");
    value.textContent = preview[key] || "Not given";
    list.append(term, value);
  }
  const note = doc.createElement("p");
  note.textContent = "Saving to CareerOS comes with sign-in. Nothing was sent or kept.";
  box.replaceChildren(list, note);
}
