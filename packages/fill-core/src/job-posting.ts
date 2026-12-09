// Adapted from the earlier CareerOS extension/extract.js: JSON-LD JobPosting reading with size caps.

export type JobPosting = {
  title: string;
  company: string;
  location: string;
  employmentType: string;
  pay: string;
  datePosted: string;
  applyUrl: string | null;
  /** HTML or text, exactly as the page gave it: untrusted, never shown as HTML here. */
  description: string;
};

type Json = Record<string, unknown>;
const MAX_JSON = 1_000_000;
const MAX_DEPTH = 6;
const MAX_DESCRIPTION = 100_000;

const isObject = (value: unknown): value is Json => typeof value === "object" && value !== null;
const list = (value: unknown): unknown[] =>
  Array.isArray(value) ? value : value == null ? [] : [value];
const words = (value: unknown): string =>
  typeof value === "string" || typeof value === "number" ? String(value).trim().slice(0, 300) : "";

/** The link only if it is an absolute http or https URL; anything else (javascript:, data:) is dropped. */
export function safeHttpUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

/** The first schema.org JobPosting in the page's JSON-LD blocks, as plain text fields. */
export function jobFromJsonLd(blocks: string[]): JobPosting | null {
  let size = 0;
  for (const block of blocks) {
    size += block.length;
    if (size > MAX_JSON) break;
    let parsed: unknown;
    try {
      parsed = JSON.parse(block);
    } catch {
      continue;
    }
    const posting = findPosting(parsed, 0);
    if (posting) return toJob(posting);
  }
  return null;
}

function findPosting(value: unknown, depth: number): Json | null {
  if (depth > MAX_DEPTH) return null;
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = findPosting(item, depth + 1);
      if (found) return found;
    }
    return null;
  }
  if (!isObject(value)) return null;
  if (list(value["@type"]).includes("JobPosting")) return value;
  return findPosting(value["@graph"], depth + 1);
}

function toJob(p: Json): JobPosting {
  const org = p.hiringOrganization;
  return {
    title: words(p.title),
    company: words(isObject(org) ? org.name : org),
    location: place(p),
    employmentType: list(p.employmentType).map(words).filter(Boolean).join(", "),
    pay: pay(p.baseSalary),
    datePosted: words(p.datePosted),
    applyUrl: safeHttpUrl(p.url),
    description:
      typeof p.description === "string" ? p.description.trim().slice(0, MAX_DESCRIPTION) : "",
  };
}

function place(p: Json): string {
  const where = list(p.jobLocation).map((loc) => {
    const a = isObject(loc) && loc.address !== undefined ? loc.address : loc;
    if (!isObject(a)) return words(a);
    const country = isObject(a.addressCountry) ? a.addressCountry.name : a.addressCountry;
    return [a.addressLocality, a.addressRegion, country].map(words).filter(Boolean).join(", ");
  });
  if (p.jobLocationType === "TELECOMMUTE") where.unshift("Remote");
  return where.filter(Boolean).join("; ").slice(0, 180);
}

function pay(salary: unknown): string {
  if (!isObject(salary)) return words(salary);
  const v = salary.value;
  let amount = words(v);
  if (isObject(v)) {
    amount =
      v.minValue != null && v.maxValue != null
        ? `${words(v.minValue)}–${words(v.maxValue)}`
        : words(v.value ?? v.minValue ?? v.maxValue);
    if (amount && v.unitText) amount += ` per ${words(v.unitText).toLowerCase()}`;
  }
  return amount && salary.currency ? `${words(salary.currency)} ${amount}` : amount;
}
