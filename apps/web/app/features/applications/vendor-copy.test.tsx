import type { VendorResumeCheckOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { VendorCopy } from "./vendor-copy";

const APP = "0193b0a0-0000-7000-8000-0000000000f1";
const URL = `/api/v1/applications/${APP}/vendor-resume-check`;

// A fictional answer for the tests only.
const found: VendorResumeCheckOut = {
  version_id: "0193b0a0-0000-7000-8000-0000000000a1",
  added: [{ text: "Kubernetes, 5 years", skills: ["Kubernetes"], evidence: "none" }],
  dates_changed: [{ employer: "Example Bank", yours: "2022 to 2024", theirs: "2021 to 2024" }],
  roles_changed: ["Example Shop is in your resume but not in the vendor's copy."],
  draft: "Hi [please fill: name],\n\nThanks for sharing the resume you will submit.",
  partial: false,
};

function upload(answer: Response) {
  const sent: string[] = [];
  server.use(
    http.post(URL, async ({ request }) => {
      sent.push(((await request.formData()).get("file") as File).name);
      return answer;
    }),
  );
  renderScreens({ "/": () => <VendorCopy applicationId={APP} /> }, "/");
  const docx = new File([new Uint8Array([80, 75, 3, 4])], "vendor.docx");
  fireEvent.change(screen.getByLabelText("Upload the vendor's copy"), {
    target: { files: [docx] },
  });
  return sent;
}

describe("Vendor's copy of the resume", () => {
  it("offers the ask-for-the-copy draft before any upload", async () => {
    renderScreens({ "/": () => <VendorCopy applicationId={APP} /> }, "/");
    expect(screen.getByText(/Please share the exact resume you will submit/)).toBeTruthy();
  });

  it("shows what the vendor added or changed, calmly, with a draft to copy", async () => {
    const write = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: write },
      configurable: true,
    });
    const sent = upload(HttpResponse.json(found));

    const result = await screen.findByRole("region", { name: "What the vendor changed" });
    expect(sent).toEqual(["vendor.docx"]);
    const text = result.textContent ?? "";
    expect(text).toContain("Added by the vendor:");
    expect(text).toContain("Kubernetes, 5 years (not in your evidence)");
    expect(text).toContain("Dates changed: Example Bank: 2022 to 2024 → 2021 to 2024");
    expect(text).toContain("Example Shop is in your resume but not in the vendor's copy.");
    expect(within(result).getByText("Kubernetes, 5 years").tagName).toBe("BDI");
    for (const word of ["fraud", "lie", "fake"]) expect(text.toLowerCase()).not.toContain(word);

    fireEvent.click(within(result).getByRole("button", { name: "Copy draft" }));
    expect(write).toHaveBeenCalledWith(found.draft);
    expect(await screen.findByText(/Copied/)).toBeTruthy();
  });

  it("says so when nothing that matters changed", async () => {
    upload(
      HttpResponse.json({ ...found, added: [], dates_changed: [], roles_changed: [], draft: null }),
    );
    expect(await screen.findByText(/No added skills, changed dates or changed jobs/)).toBeTruthy();
  });

  it("says when a file was too long to check fully", async () => {
    upload(HttpResponse.json({ ...found, partial: true }));
    expect(await screen.findByText(/too long to check fully/)).toBeTruthy();
  });

  it("asks for the version when none is linked", async () => {
    upload(
      HttpResponse.json(
        { error: { code: "validation_failed", message: "No resume version is linked." } },
        { status: 422 },
      ),
    );
    expect((await screen.findByRole("alert")).textContent).toContain("No resume version is linked");
  });
});
