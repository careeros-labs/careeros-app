import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractPage } from "./contract-page";

const bank = makeContract();

function api() {
  const fake = moneyApi([], [bank]);
  server.use(...fake.handlers);
  renderScreens({ "/money/contracts/:contractId": ContractPage }, `/money/contracts/${bank.id}`);
  return fake;
}

async function upload(name: string, kind: string, label = "") {
  const section = await screen.findByRole("region", { name: "Files" });
  const form = within(section).getByRole("form", { name: "Add a file" });
  fireEvent.change(within(form).getByLabelText("File (PDF or Word, up to 10 MB)"), {
    target: { files: [new File(["%PDF-1.7"], name, { type: "application/pdf" })] },
  });
  fireEvent.change(within(form).getByLabelText("What it is"), { target: { value: kind } });
  fireEvent.change(within(form).getByLabelText("Short label (optional)"), {
    target: { value: label },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Add file" }));
  return section;
}

describe("Contract files", () => {
  it("adds a file with its kind and label, lists it with a download link", async () => {
    const fake = api();
    const section = await upload("wo-7.pdf", "work_order", "Signed WO");
    const item = await within(section).findByRole("listitem");
    expect(item.textContent).toContain("wo-7.pdf");
    expect(item.textContent).toContain("Work order · Signed WO");
    expect(within(item).getByRole("link", { name: "Download wo-7.pdf" })).toHaveProperty(
      "pathname",
      `/api/v1/contracts/${bank.id}/files/${fake.files[0]?.id}`,
    );
    expect(fake.files[0]).toMatchObject({ kind: "work_order", label: "Signed WO" });
  });

  it("offers every kind in plain words", async () => {
    const fake = api();
    const section = await screen.findByRole("region", { name: "Files" });
    const picker = within(section).getByLabelText("What it is");
    expect(
      within(picker)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual([
      "MSA (master agreement)",
      "Work order",
      "Extension",
      "Certificate of insurance",
      "Invoice",
      "Timesheet",
      "RTR",
      "Contract",
      "Other",
    ]);
    await upload("coi.pdf", "coi");
    const item = await within(section).findByRole("listitem");
    expect(item.textContent).toContain("Certificate of insurance");
    expect(fake.files[0]?.kind).toBe("coi");
  });

  it("deletes a file only after asking", async () => {
    const fake = api();
    const section = await upload("msa.pdf", "contract");
    const item = await within(section).findByRole("listitem");
    fireEvent.click(within(item).getByRole("button", { name: "Delete msa.pdf" }));
    expect(fake.files).toHaveLength(1);
    fireEvent.click(within(item).getByRole("button", { name: "Yes, delete msa.pdf" }));
    expect(await within(section).findByText("No files yet.")).toBeTruthy();
    expect(fake.files).toHaveLength(0);
  });

  it("says why a file is refused", async () => {
    api();
    const section = await upload("notes.txt", "other");
    expect(await within(section).findByText("Only PDF and Word (.docx) files.")).toBeTruthy();
  });
});
