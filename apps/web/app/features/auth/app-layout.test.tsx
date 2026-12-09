import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { Outlet, useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { RequireSignIn } from "./require-sign-in";
import { ravi, renderRoutes, server } from "./test-setup";

function Where() {
  const { pathname, search } = useLocation();
  return <p>At {pathname + search}</p>;
}

function openApp(path: string) {
  renderRoutes(
    [
      {
        Component: () => (
          <RequireSignIn>
            <Outlet />
          </RequireSignIn>
        ),
        children: [{ path: "/jobs", Component: () => <h1>Jobs</h1> }],
      },
      { path: "/sign-in", Component: Where },
    ],
    path,
  );
}

describe("RequireSignIn", () => {
  it("sends any app route to /sign-in when /me answers 401", async () => {
    server.use(
      http.get("/api/v1/me", () =>
        HttpResponse.json({ error: { code: "unauthenticated", message: "" } }, { status: 401 }),
      ),
    );
    openApp("/jobs?q=data");

    expect(await screen.findByText("At /sign-in?next=%2Fjobs%3Fq%3Ddata")).toBeTruthy();
  });

  it("shows the app page when /me answers 200", async () => {
    server.use(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
    openApp("/jobs");

    expect(await screen.findByRole("heading", { name: "Jobs" })).toBeTruthy();
  });
});
