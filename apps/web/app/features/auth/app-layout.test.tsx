import { ApiError, getGetMeQueryKey } from "@careeros/api-client";
import { useQuery } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { Outlet, useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { queryClient } from "./query-client";
import { RequireSignIn } from "./require-sign-in";
import { SignInForm } from "./sign-in-form";
import { ravi, renderRoutes, server } from "./test-setup";

const unauthenticated = () =>
  HttpResponse.json({ error: { code: "unauthenticated", message: "" } }, { status: 401 });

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

  it("leaves for /sign-in when a later /me check answers 401, though the old answer is cached", async () => {
    server.use(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
    openApp("/jobs");
    await screen.findByRole("heading", { name: "Jobs" });

    server.use(http.get("/api/v1/me", unauthenticated));
    await queryClient.refetchQueries({ queryKey: getGetMeQueryKey() });

    expect(await screen.findByText("At /sign-in?next=%2Fjobs")).toBeTruthy();
  });

  it("any 401 mid-session ends on the sign-in form, which does not bounce back on the old answer", async () => {
    server.use(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
    let jobsAnswer: "ok" | "401" = "ok";
    function Jobs() {
      useQuery({
        queryKey: ["jobs-test"],
        queryFn: () => {
          if (jobsAnswer === "401") throw new ApiError(401, "unauthenticated");
          return "ok";
        },
      });
      return <h1>Jobs</h1>;
    }
    renderRoutes(
      [
        {
          Component: () => (
            <RequireSignIn>
              <Outlet />
            </RequireSignIn>
          ),
          children: [{ path: "/jobs", Component: Jobs }],
        },
        { path: "/sign-in", Component: SignInForm },
      ],
      "/jobs",
    );
    await screen.findByRole("heading", { name: "Jobs" });

    server.use(http.get("/api/v1/me", unauthenticated));
    jobsAnswer = "401";
    await queryClient.refetchQueries({ queryKey: ["jobs-test"] });

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(queryClient.getQueryData(getGetMeQueryKey())).toBeUndefined();
  });
});
