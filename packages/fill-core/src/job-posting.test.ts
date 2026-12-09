import { describe, expect, it } from "vitest";
import { jobFromJsonLd, safeHttpUrl } from "./index";

const posting = {
  "@context": "https://schema.org",
  "@type": "JobPosting",
  title: "Data Engineer (Contract) <script>",
  hiringOrganization: { "@type": "Organization", name: "Example Bank & Co" },
  jobLocation: [
    { address: { addressLocality: "Austin", addressRegion: "TX", addressCountry: { name: "US" } } },
  ],
  jobLocationType: "TELECOMMUTE",
  employmentType: ["CONTRACTOR", "FULL_TIME"],
  baseSalary: {
    currency: "USD",
    value: { "@type": "QuantitativeValue", minValue: 70, maxValue: 80, unitText: "HOUR" },
  },
  datePosted: "2026-12-01",
  url: "https://jobs.example.com/example-bank/4242",
  description: "<p>Build data pipelines for Example Bank.</p>",
};

describe("job page from JSON-LD (CO-SRC-06)", () => {
  it("reads the posting fields as plain text", () => {
    expect(jobFromJsonLd([JSON.stringify(posting)])).toEqual({
      title: "Data Engineer (Contract) <script>",
      company: "Example Bank & Co",
      location: "Remote; Austin, TX, US",
      employmentType: "CONTRACTOR, FULL_TIME",
      pay: "USD 70–80 per hour",
      datePosted: "2026-12-01",
      applyUrl: "https://jobs.example.com/example-bank/4242",
      description: "<p>Build data pipelines for Example Bank.</p>",
    });
  });

  it("keeps the description as the page gave it, up to 100,000 characters", () => {
    const long = JSON.stringify({ ...posting, description: ` ${"x".repeat(150_000)} ` });
    expect(jobFromJsonLd([long])?.description).toBe("x".repeat(100_000));
    const none = JSON.stringify({ ...posting, description: { text: "not a string" } });
    expect(jobFromJsonLd([none])?.description).toBe("");
  });

  it("finds the posting inside @graph and skips broken blocks", () => {
    const graph = { "@graph": [{ "@type": "WebPage" }, { ...posting, "@type": ["JobPosting"] }] };
    expect(jobFromJsonLd(["{bad json", JSON.stringify(graph)])?.company).toBe("Example Bank & Co");
  });

  it("returns null when the page has no posting", () => {
    expect(jobFromJsonLd([JSON.stringify({ "@type": "Organization" })])).toBeNull();
    expect(jobFromJsonLd([])).toBeNull();
  });

  it("drops an apply link that is not http or https", () => {
    const bad = { ...posting, url: "javascript:alert(1)" };
    expect(jobFromJsonLd([JSON.stringify(bad)])?.applyUrl).toBeNull();
  });

  it("reads a plain number salary and a text company", () => {
    const simple = { ...posting, hiringOrganization: "Example Bank", baseSalary: 120000 };
    expect(jobFromJsonLd([JSON.stringify(simple)])).toMatchObject({
      company: "Example Bank",
      pay: "120000",
    });
  });
});

describe("safeHttpUrl", () => {
  it("keeps only http and https links", () => {
    expect(safeHttpUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeHttpUrl("http://example.com/")).toBe("http://example.com/");
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("data:text/html,hi")).toBeNull();
    expect(safeHttpUrl("/relative")).toBeNull();
    expect(safeHttpUrl(42)).toBeNull();
  });
});
