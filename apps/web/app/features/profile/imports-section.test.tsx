import type { ProfileImportsOut } from "@careeros/api-client";
import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ImportsSection } from "./imports-section";

const PROFILE = "p1";

describe("ImportsSection", () => {
  it("imports a file, lists every item as unchecked and confirms one", async () => {
    let imports: ProfileImportsOut = { work: [], education: [], skills: [], certifications: [] };
    server.use(
      http.get(`/api/v1/profiles/${PROFILE}/imports`, () => HttpResponse.json(imports)),
      http.post(`/api/v1/profiles/${PROFILE}/imports`, () => {
        imports = {
          work: [
            {
              name: "Example Consulting Inc",
              position: "Data Engineer",
              summary: null,
              location: "Dallas, TX",
              start_date: "Mar 2021",
              end_date: null,
              type: null,
              status: "unverified",
            },
          ],
          education: [],
          skills: [{ name: "Python", status: "unverified" }],
          certifications: [],
        };
        return HttpResponse.json({ ...imports, skipped: 1 });
      }),
      http.post(`/api/v1/profiles/${PROFILE}/imports/:kind/:index/confirm`, ({ params }) => {
        expect(params).toEqual({ kind: "skills", index: "0" });
        imports = { ...imports, skills: [{ name: "Python", status: "verified" }] };
        return HttpResponse.json(imports);
      }),
    );
    renderScreens({ "/me": () => <ImportsSection profileId={PROFILE} /> }, "/me");
    const input = await screen.findByLabelText("Import a file (.zip or .json, up to 50 MB)");
    fireEvent.change(input, { target: { files: [new File(["x"], "notes.txt")] } });
    expect(screen.getByText(/LinkedIn data-export \.zip or a JSON Resume/)).toBeTruthy();
    fireEvent.change(input, {
      target: { files: [new File(["PK"], "Basic_LinkedInDataExport.zip")] },
    });
    expect(
      await screen.findByText(
        "Imported 2 items to check. 1 skipped (over 50 or holding a private number).",
      ),
    ).toBeTruthy();
    expect(
      await screen.findByText("Example Consulting Inc · Data Engineer · Dallas, TX · Mar 2021"),
    ).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Confirm / })).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Confirm Python" }));
    expect(await screen.findByText("Confirmed")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Confirm / })).toHaveLength(1);
  });
});
