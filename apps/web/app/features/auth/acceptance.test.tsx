import { ApiError, getGetMeQueryKey } from "@careeros/api-client";
import { useQuery } from "@tanstack/react-query";
import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { Outlet, useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { queryClient } from "./query-client";
import { RequireSignIn } from "./require-sign-in";
import { ravi, renderRoutes, server } from "./test-setup";

const DRAFT = { terms_version: "draft-2026-12", privacy_version: "draft-2026-12" };

function Where() {
  const { pathname } = useLocation();
  return <p>At {pathname}</p>;
}

/** A new person: /me says they still have to accept; the app page would ask for jobs. */
function newPerson() {
  let accepted = false;
  const sent: unknown[] = [];
  const jobRequests: string[] = [];
  server.use(
    http.get("/api/v1/me", () => HttpResponse.json({ ...ravi, needs_acceptance: !accepted })),
    http.post("/api/v1/me/acceptance", async ({ request }) => {
      sent.push(await request.json());
      accepted = true;
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/jobs/search", ({ request }) => {
      jobRequests.push(request.url);
      return HttpResponse.json({ items: [], next_cursor: null, approx_total: 0 });
    }),
  );
  return { sent, jobRequests };
}

function JobsPage() {
  // Stands in for Today and the shell: a page that asks the API as soon as it shows.
  useQuery({ queryKey: ["jobs-page"], queryFn: () => fetch("/api/v1/jobs/search") });
  return <h1>Jobs</h1>;
}

function openApp() {
  renderRoutes(
    [
      {
        Component: () => (
          <RequireSignIn>
            <Outlet />
          </RequireSignIn>
        ),
        children: [{ path: "/", Component: JobsPage }],
      },
      { path: "/sign-in", Component: Where },
    ],
    "/",
  );
}

const ageBox = () => screen.getByRole("checkbox", { name: "I am 18 or older" });
const termsBox = () =>
  screen.getByRole("checkbox", { name: "I accept the Terms and the Privacy notice" });

describe("Acceptance", () => {
  it("shows only the 18+ and terms questions, focused, and asks for nothing else", async () => {
    const { jobRequests } = newPerson();
    openApp();

    const heading = await screen.findByRole("heading", { name: "Before you start" });
    expect(document.activeElement).toBe(heading);
    expect(screen.getByRole("group", { name: "Confirm both to use CareerOS" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Terms" }).getAttribute("href")).toBe("/terms");
    expect(screen.getByRole("link", { name: "Privacy notice" }).getAttribute("href")).toBe(
      "/privacy",
    );
    expect(screen.queryByRole("heading", { name: "Jobs" })).toBeNull();
    expect(jobRequests).toEqual([]);
  });

  it("names each box left empty and moves focus to the first one", async () => {
    const { sent } = newPerson();
    openApp();
    await screen.findByRole("heading", { name: "Before you start" });

    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(document.activeElement).toBe(ageBox());
    expect(ageBox().getAttribute("aria-invalid")).toBe("true");
    expect(ageBox().getAttribute("aria-describedby")).toContain("age-error");
    expect(screen.getByText("Tick this box if you are 18 or older.").id).toBe("age-error");
    expect(termsBox().getAttribute("aria-describedby")).toContain("terms-error");
    expect(screen.getByText("Tick this box to accept the Terms and the Privacy notice.").id).toBe(
      "terms-error",
    );
    expect(sent).toEqual([]);
  });

  it("sends both answers with the draft versions, then shows the app", async () => {
    const { sent, jobRequests } = newPerson();
    openApp();
    await screen.findByRole("heading", { name: "Before you start" });

    fireEvent.click(ageBox());
    fireEvent.click(termsBox());
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "Jobs" })).toBeTruthy();
    expect(sent).toEqual([{ is_18_or_older: true, ...DRAFT }]);
    expect(jobRequests).toHaveLength(1);
  });

  it("tries once more with the versions the API names when the notices changed", async () => {
    const { sent } = newPerson();
    const current = { terms_version: "2027-02", privacy_version: "2027-01" };
    server.use(
      http.post("/api/v1/me/acceptance", async ({ request }) => {
        const body = (await request.json()) as typeof current;
        sent.push(body);
        if (body.terms_version === current.terms_version) {
          server.use(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
          return new HttpResponse(null, { status: 204 });
        }
        return HttpResponse.json(
          { error: { code: "validation_failed", message: "", details: current } },
          { status: 422 },
        );
      }),
    );
    openApp();
    await screen.findByRole("heading", { name: "Before you start" });

    fireEvent.click(ageBox());
    fireEvent.click(termsBox());
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "Jobs" })).toBeTruthy();
    expect(sent).toEqual([
      { is_18_or_older: true, ...DRAFT },
      { is_18_or_older: true, ...current },
    ]);
  });

  it("says so plainly when saving fails, and stays on the questions", async () => {
    newPerson();
    let tries = 0;
    server.use(
      http.post("/api/v1/me/acceptance", () => {
        tries += 1;
        return HttpResponse.json(
          { error: { code: "validation_failed", message: "", details: DRAFT } },
          { status: 422 },
        );
      }),
    );
    openApp();
    await screen.findByRole("heading", { name: "Before you start" });

    fireEvent.click(ageBox());
    fireEvent.click(termsBox());
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByText("We could not save your answers. Try again.")).toBeTruthy();
    expect(tries).toBe(2);
    expect(screen.getByRole("heading", { name: "Before you start" })).toBeTruthy();
  });

  it("stops a person under 18 without sending anything, and lets them sign out", async () => {
    const { sent } = newPerson();
    server.use(http.post("/auth/logout", () => new HttpResponse(null, { status: 204 })));
    openApp();
    await screen.findByRole("heading", { name: "Before you start" });

    fireEvent.click(screen.getByRole("button", { name: "I am under 18" }));

    const stop = await screen.findByRole("heading", {
      name: "CareerOS is for people 18 or older.",
    });
    expect(document.activeElement).toBe(stop);
    expect(sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText("At /sign-in")).toBeTruthy();
  });

  it("asks /me again when any answer says the terms must be accepted first", async () => {
    newPerson();
    server.use(
      http.get("/api/v1/me", () => HttpResponse.json({ ...ravi, needs_acceptance: false })),
    );
    openApp();
    await screen.findByRole("heading", { name: "Jobs" });

    // The terms changed while the person was using the app.
    server.use(
      http.get("/api/v1/me", () => HttpResponse.json({ ...ravi, needs_acceptance: true })),
    );
    await queryClient
      .fetchQuery({
        queryKey: ["jobs-test"],
        queryFn: () => Promise.reject(new ApiError(403, "acceptance_required")),
      })
      .catch(() => undefined);

    expect(await screen.findByRole("heading", { name: "Before you start" })).toBeTruthy();
    expect(queryClient.getQueryData(getGetMeQueryKey())).toMatchObject({ needs_acceptance: true });
  });
});
