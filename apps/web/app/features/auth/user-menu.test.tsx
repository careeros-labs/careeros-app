import { getGetMeQueryKey } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { queryClient } from "./query-client";
import { ravi, renderRoutes, server } from "./test-setup";
import { UserMenu } from "./user-menu";

function Where() {
  const { pathname, search } = useLocation();
  return <p>At {pathname + search}</p>;
}

describe("UserMenu", () => {
  it("two menus on one page (sidebar and More) each open their own popover", async () => {
    server.use(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
    function Both() {
      return (
        <>
          <UserMenu />
          <UserMenu />
        </>
      );
    }
    renderRoutes([{ path: "/", Component: Both }], "/");

    const buttons = await screen.findAllByRole("button", { name: "Ravi" });
    const targets = buttons.map((button) => button.getAttribute("popovertarget"));
    expect(new Set(targets).size).toBe(2);
    for (const target of targets) expect(document.getElementById(target ?? "")).toBeTruthy();
  });

  it("Sign out POSTs logout, clears the cache and shows /sign-in", async () => {
    localStorage.setItem("careeros.recent-jobs", '[{"id":"1","title":"Data Engineer"}]');
    localStorage.setItem("careeros.welcome-offered", "1");
    sessionStorage.setItem("careeros.welcome-answers", '{"draft":{}}');
    localStorage.setItem("careeros.theme", "dark");
    let loggedOut = 0;
    server.use(
      // Like the real API: after logout the session is gone, so /me answers 401.
      http.get("/api/v1/me", () =>
        loggedOut === 0
          ? HttpResponse.json(ravi)
          : HttpResponse.json({ error: { code: "unauthenticated", message: "" } }, { status: 401 }),
      ),
      http.post("/auth/logout", () => {
        loggedOut += 1;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderRoutes(
      [
        { path: "/", Component: UserMenu },
        { path: "/sign-in", Component: Where },
      ],
      "/",
    );

    fireEvent.click(await screen.findByRole("button", { name: "Ravi" }));
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByText("At /sign-in?signed-out")).toBeTruthy();
    expect(loggedOut).toBe(1);
    // The menu leaves the page first and empties the cache after, so wait for that last step.
    await waitFor(() => expect(queryClient.getQueryData(getGetMeQueryKey())).toBeUndefined());
    // What this user did on the device goes too; device settings like the theme stay.
    expect(localStorage.getItem("careeros.recent-jobs")).toBeNull();
    expect(localStorage.getItem("careeros.welcome-offered")).toBeNull();
    expect(sessionStorage.getItem("careeros.welcome-answers")).toBeNull();
    expect(localStorage.getItem("careeros.theme")).toBe("dark");
  });
});
