import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { RulesBanner } from "./rules-banner";

const file = (key: string, state: string, last: string | null, age: number | null) => ({
  key,
  name: `List ${key}`,
  last_checked: last,
  age_days: age,
  state,
});

function serve(files: unknown[], banner: boolean) {
  server.use(
    http.get("/api/v1/rules/freshness", () =>
      HttpResponse.json({ files, banner, note: "Not legal advice." }),
    ),
  );
}

describe("Rules last-checked banner", () => {
  it("warns about a stale list and keeps an undated one to a quiet line", async () => {
    serve(
      [
        file("a", "stale", "2026-08-01", 131),
        file("b", "not_checked", null, null),
        file("c", "fresh", "2026-12-07", 3),
      ],
      true,
    );
    renderScreens({ "/": RulesBanner }, "/");
    expect(await screen.findByText("These rules may have changed.")).toBeTruthy();
    expect(screen.getByText(/List a: last checked 2026-08-01 \(131 days ago\)/)).toBeTruthy();
    expect(screen.getByText(/not checked yet: List b/)).toBeTruthy();
    expect(screen.queryByText(/List c/)).toBeNull();
  });

  it("shows no box, only one quiet line, when a list simply has no date", async () => {
    serve([file("b", "not_checked", null, null), file("c", "fresh", "2026-12-07", 3)], false);
    renderScreens({ "/": RulesBanner }, "/");
    expect(await screen.findByText(/not checked yet: List b/)).toBeTruthy();
    expect(screen.queryByText("These rules may have changed.")).toBeNull();
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});
