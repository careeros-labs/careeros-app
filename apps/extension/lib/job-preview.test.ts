// @vitest-environment happy-dom
import { beforeEach, describe, expect, it } from "vitest";
import { captureFromBlocks, previewFromBlocks, readJsonLdBlocks, showPreview } from "./job-preview";

const posting = {
  "@type": "JobPosting",
  title: "Data Engineer <img src=x onerror=alert(1)>",
  hiringOrganization: { name: "Example Bank" },
  jobLocation: { address: { addressLocality: "Austin", addressRegion: "TX" } },
  employmentType: "CONTRACTOR",
  baseSalary: { currency: "USD", value: { minValue: 70, maxValue: 80, unitText: "HOUR" } },
  datePosted: "2026-12-01",
  url: "https://jobs.example.com/example-bank/4242",
  description: "<p>Build data pipelines.</p>",
};

describe("readJsonLdBlocks (runs inside the page)", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <script type="application/ld+json">${JSON.stringify(posting)}</script>
      <script type="application/ld+json">{"@type":"Organization"}</script>
      <script>window.secret = "not this"</script>
      <input name="email" value="ravi@example.com">`;
  });

  it("returns only the text of the JSON-LD blocks, as strings", () => {
    const blocks = readJsonLdBlocks();
    expect(blocks).toHaveLength(2);
    expect(blocks.every((block) => typeof block === "string")).toBe(true);
    expect(blocks.join("")).not.toMatch(/not this|ravi@example.com/);
  });

  it("stops reading after about a million characters", () => {
    const big = `<script type="application/ld+json">"${"x".repeat(600_000)}"</script>`;
    document.body.innerHTML = big + big + big;
    expect(readJsonLdBlocks()).toHaveLength(1);
  });
});

describe("previewFromBlocks", () => {
  it("turns the posting into a preview with only the apply link's host", () => {
    expect(previewFromBlocks([JSON.stringify(posting)])).toEqual({
      title: "Data Engineer <img src=x onerror=alert(1)>",
      company: "Example Bank",
      location: "Austin, TX",
      employmentType: "CONTRACTOR",
      pay: "USD 70–80 per hour",
      datePosted: "2026-12-01",
      applyHost: "jobs.example.com",
    });
  });

  it("drops an apply link that is not http or https", () => {
    const bad = JSON.stringify({ ...posting, url: "javascript:alert(1)" });
    expect(previewFromBlocks([bad])?.applyHost).toBe("");
  });

  it("treats anything but a list of strings from the page as no job", () => {
    expect(previewFromBlocks(undefined)).toBeNull();
    expect(previewFromBlocks([42, { "@type": "JobPosting" }])).toBeNull();
    expect(previewFromBlocks([JSON.stringify({ "@type": "Organization" })])).toBeNull();
  });
});

describe("captureFromBlocks", () => {
  it("names the posting fields the way the capture endpoint does, with the full apply link", () => {
    expect(captureFromBlocks([JSON.stringify(posting)])).toEqual({
      title: "Data Engineer <img src=x onerror=alert(1)>",
      company: "Example Bank",
      location: "Austin, TX",
      employment_type: "CONTRACTOR",
      pay_text: "USD 70–80 per hour",
      date_posted: "2026-12-01",
      apply_url: "https://jobs.example.com/example-bank/4242",
      description: "<p>Build data pipelines.</p>",
    });
  });

  it("treats anything but a list of strings from the page as no job", () => {
    expect(captureFromBlocks("nope")).toBeNull();
    expect(captureFromBlocks([JSON.stringify({ "@type": "Organization" })])).toBeNull();
  });
});

describe("showPreview", () => {
  it("shows the job as text, with the company as the page names it", () => {
    const box = document.createElement("div");
    showPreview(box, previewFromBlocks([JSON.stringify(posting)]));
    expect(box.textContent).toMatch(/Company \(as the page says\)Example Bank/);
    expect(box.textContent).toMatch(/jobs\.example\.com/);
    expect(box.textContent).not.toMatch(/Build data pipelines/);
    expect(box.querySelector("img")).toBeNull();
  });

  it("says so when the page has no job it can read", () => {
    const box = document.createElement("div");
    showPreview(box, null);
    expect(box.textContent).toBe("This page doesn't describe a job in a way we can read.");
  });
});
