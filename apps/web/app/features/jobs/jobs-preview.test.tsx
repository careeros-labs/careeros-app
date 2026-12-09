import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it } from "vitest";

import { JobsPreview } from "./jobs-preview";
import { PREVIEW_JOBS } from "./preview-jobs";

afterEach(cleanup);

function cardTitles() {
  return screen.getAllByRole("article").map((card) => card.querySelector("h2")?.textContent);
}

it("shows every preview job, then only C2C jobs after the C2C chip is pressed", () => {
  render(
    <MemoryRouter initialEntries={["/jobs"]}>
      <JobsPreview />
    </MemoryRouter>,
  );
  expect(cardTitles()).toHaveLength(PREVIEW_JOBS.length);

  fireEvent.click(screen.getByRole("button", { name: "C2C" }));

  const c2c = PREVIEW_JOBS.filter((job) => job.workType === "C2C").map((job) => job.title);
  expect(cardTitles()).toEqual(c2c);
  expect(screen.getByRole("button", { name: "C2C" }).getAttribute("aria-pressed")).toBe("true");
});

it("reads the contract type from the tax_terms URL parameter", () => {
  render(
    <MemoryRouter initialEntries={["/jobs?tax_terms=w2"]}>
      <JobsPreview />
    </MemoryRouter>,
  );
  const w2 = PREVIEW_JOBS.filter((job) => job.workType === "W2").map((job) => job.title);
  expect(cardTitles()).toEqual(w2);
  expect(screen.getByRole("button", { name: "W2" }).getAttribute("aria-pressed")).toBe("true");
});
