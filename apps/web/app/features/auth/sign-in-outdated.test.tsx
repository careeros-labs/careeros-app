import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { Outlet, useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { queryClient } from "./query-client";
import { RequireSignIn } from "./require-sign-in";
import { SignInOutdated } from "./sign-in-outdated";
import { ravi, renderRoutes, server } from "./test-setup";

const csrfFailed = () =>
  HttpResponse.json({ error: { code: "csrf_failed", message: "" } }, { status: 403 });

function Where() {
  const { pathname, search } = useLocation();
  return <p>At {pathname + search}</p>;
}

/** A new person on the terms questions; the save answers csrf_failed the first `failures` times. */
function openQuestions(failures: number) {
  let accepted = false;
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/me", () => {
      asked.push("me");
      return HttpResponse.json({ ...ravi, needs_acceptance: !accepted });
    }),
    // Signing out needs a CSRF token too, so it would only fail again.
    http.post("/auth/logout", () => {
      asked.push("logout");
      return new HttpResponse(null, { status: 204 });
    }),
    http.post("/api/v1/me/acceptance", () => {
      asked.push("acceptance");
      if (asked.filter((a) => a === "acceptance").length <= failures) return csrfFailed();
      accepted = true;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  renderRoutes(
    [
      {
        Component: () => (
          <>
            <SignInOutdated />
            <RequireSignIn>
              <Outlet />
            </RequireSignIn>
          </>
        ),
        children: [{ path: "/", Component: () => <h1>Today</h1> }],
      },
      { path: "/sign-in", Component: Where },
    ],
    "/",
  );
  return asked;
}

async function accept() {
  fireEvent.click(await screen.findByRole("checkbox", { name: "I am 18 or older" }));
  fireEvent.click(
    screen.getByRole("checkbox", { name: "I accept the Terms and the Privacy notice" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
}

describe("an out-of-date sign-in (csrf_failed)", () => {
  it("asks /me for a fresh cookie, saves again once, and says nothing when that works", async () => {
    const asked = openQuestions(1);
    await accept();

    expect(await screen.findByRole("heading", { name: "Today" })).toBeTruthy();
    expect(asked.filter((a) => a === "acceptance")).toHaveLength(2);
    expect(asked.indexOf("me", asked.indexOf("acceptance"))).toBeLessThan(
      asked.lastIndexOf("acceptance"),
    );
    expect(screen.queryByText(/Your sign-in is out of date/)).toBeNull();
  });

  it("says the sign-in is out of date when the second try fails too, and Sign in again starts over", async () => {
    const asked = openQuestions(2);
    await accept();

    expect(
      await screen.findByText("Your sign-in is out of date. Please sign in again."),
    ).toBeTruthy();
    expect(asked.filter((a) => a === "acceptance")).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));

    expect(await screen.findByText("At /sign-in?next=%2F")).toBeTruthy();
    expect(queryClient.getQueryCache().getAll()).toEqual([]);
    expect(screen.queryByText(/Your sign-in is out of date/)).toBeNull();
    expect(asked).not.toContain("logout");
  });
});
