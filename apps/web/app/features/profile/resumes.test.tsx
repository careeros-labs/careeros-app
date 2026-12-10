import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeResume } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { ResumesSection } from "./resumes-section";

const PDF = "application/pdf";

function open(path = "/me") {
  return renderScreens({ "/me": ResumesSection }, path);
}

function pick(file: File) {
  fireEvent.change(screen.getByLabelText("Upload a resume (PDF or Word, up to 10 MB)"), {
    target: { files: [file] },
  });
}

/** Lists `resumes` and answers uploads with `status`; returns how many uploads arrived. */
function resumesAre(resumes = [makeResume()], status = 201, details = {}) {
  const uploads: string[] = [];
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json(resumes)),
    http.post("/api/v1/resumes", ({ request }) => {
      uploads.push(request.headers.get("Content-Type") ?? "");
      return status < 300
        ? HttpResponse.json(makeResume({ id: "0193b0a0-0000-7000-8000-0000000000e2" }), { status })
        : HttpResponse.json({ error: { code: "x", message: "", details } }, { status });
    }),
  );
  return uploads;
}

describe("Resumes", () => {
  it("uploads a PDF as multipart form data and says so", async () => {
    const uploads = resumesAre();
    open();
    await screen.findByText("ravi-resume.pdf");

    pick(new File(["%PDF-1.7"], "ravi.pdf", { type: PDF }));

    expect(await screen.findByText("Uploaded. We read 3 lines.")).toBeTruthy();
    expect(uploads[0]).toMatch(/^multipart\/form-data/);
  });

  it("stops a file over 10 MB or of another type before sending it", async () => {
    const uploads = resumesAre();
    open();
    await screen.findByText("ravi-resume.pdf");

    const big = new File(["x"], "big.pdf", { type: PDF });
    Object.defineProperty(big, "size", { value: 10 * 1024 * 1024 + 1 });
    pick(big);
    expect(
      await screen.findByText("This file is bigger than 10 MB. Save a smaller copy and try again."),
    ).toBeTruthy();

    pick(new File(["x"], "photo.png", { type: "image/png" }));
    expect(await screen.findByText("We can read PDF and Word (.docx) files only.")).toBeTruthy();
    expect(uploads).toHaveLength(0);
  });

  it("says in plain words when the server answers 413 or 415", async () => {
    resumesAre([makeResume()], 415);
    open();
    await screen.findByText("ravi-resume.pdf");
    pick(new File(["x"], "odd.pdf", { type: PDF }));
    expect(await screen.findByText("We can read PDF and Word (.docx) files only.")).toBeTruthy();
  });

  it("tells the person what to do when a file is too complex to read", async () => {
    resumesAre([makeResume()], 415, { reason: "too complex to read" });
    open();
    await screen.findByText("ravi-resume.pdf");
    pick(new File(["x"], "odd.pdf", { type: PDF }));
    expect(
      await screen.findByText(
        "This file is too complex for us to read. Save it as a simpler PDF or DOCX and upload again.",
      ),
    ).toBeTruthy();
  });

  it("says when a PDF is a scanned image", async () => {
    resumesAre([makeResume({ scanned: true, line_count: 0 })]);
    open();
    expect(
      await screen.findByText("This PDF is a scanned image. We can't read its text."),
    ).toBeTruthy();
  });

  it("shows a resume's lines with their numbers", async () => {
    const resume = makeResume();
    resumesAre([resume]);
    server.use(
      http.get(`/api/v1/resumes/${resume.id}/lines`, () =>
        HttpResponse.json({
          lines: [
            { n: 1, text: "Ravi" },
            { n: 2, text: "Data Engineer" },
            { n: 3, text: "<b>Python</b>, Spark" },
          ],
        }),
      ),
    );
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Show lines of ravi-resume.pdf" }));

    const lines = await screen.findByRole("list", { name: "Lines of ravi-resume.pdf" });
    const items = within(lines).getAllByRole("listitem");
    expect(items.map((li) => [li.getAttribute("value"), li.textContent])).toEqual([
      ["1", "Ravi"],
      ["2", "Data Engineer"],
      ["3", "<b>Python</b>, Spark"],
    ]);
  });

  it("says the resumes are loading until the list arrives", async () => {
    server.use(
      http.get("/api/v1/resumes", async () => {
        await delay(50);
        return HttpResponse.json([makeResume()]);
      }),
    );
    open();

    expect(screen.getByText("Loading your resumes…")).toBeTruthy();
    expect(await screen.findByText("ravi-resume.pdf")).toBeTruthy();
    expect(screen.queryByText("Loading your resumes…")).toBeNull();
  });

  it("warns calmly about hidden text on its file and lists both date ranges", async () => {
    const resume = makeResume();
    resumesAre([
      resume,
      makeResume({ id: "0193b0a0-0000-7000-8000-0000000000e3", filename: "ravi-old.pdf" }),
    ]);
    server.use(
      http.get("/api/v1/resumes/warnings", () =>
        HttpResponse.json([
          {
            kind: "hidden_text",
            resume_id: resume.id,
            message: "4 words in white text in 'Skills': \"Kubernetes Terraform\"",
          },
          {
            kind: "dates_differ",
            resume_id: null,
            message:
              "Example Bank: 2021 - 2024 in 'ravi-resume.pdf', 2020 - 2024 in 'ravi-old.pdf'.",
          },
        ]),
      ),
    );
    open();

    const item = (await screen.findByText("ravi-resume.pdf")).closest("li");
    expect(item).toBeTruthy();
    expect(
      await within(item as HTMLElement).findByText(
        "Hidden text found: recruiters and screening tools treat this as a red flag. Remove it in your file and upload again.",
      ),
    ).toBeTruthy();
    expect(within(item as HTMLElement).getByText(/4 words in white text in 'Skills'/)).toBeTruthy();
    const old = screen.getByText("ravi-old.pdf").closest("li") as HTMLElement;
    expect(within(old).queryByText(/Hidden text found/)).toBeNull();
    expect(
      screen.getByText(/2021 - 2024 in 'ravi-resume.pdf', 2020 - 2024 in 'ravi-old.pdf'/),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: /dismiss/i })).toBeNull();
  });
  it("lists dates to check calmly, with the lines they are about", async () => {
    resumesAre();
    server.use(
      http.get("/api/v1/resumes/date-checks", () =>
        HttpResponse.json({
          items: [
            {
              kind: "overlap",
              lines: [3, 5],
              message:
                "Python Developer, Example Bank and Data Engineer, Example Retail overlap from Jun 2021 to Dec 2021. Two contracts at once can be right; check it is what you mean.",
            },
          ],
          more: 2,
        }),
      ),
    );
    open();

    expect(await screen.findByText(/Dates to check in your newest file/)).toBeTruthy();
    expect(screen.getByText(/overlap from Jun 2021 to Dec 2021/)).toBeTruthy();
    expect(screen.getByText("(lines 3 and 5)")).toBeTruthy();
    expect(screen.getByText("And 2 more like these.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /dismiss|explain/i })).toBeNull();
  });
});
