import { cleanup, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { WelcomeRedirect } from "./welcome-redirect";

function Home() {
  return (
    <>
      <WelcomeRedirect />
      <h1>Today</h1>
    </>
  );
}

function open() {
  return renderScreens({ "/": Home, "/welcome": () => <h1>Welcome</h1> }, "/");
}

beforeEach(() => localStorage.clear());

describe("WelcomeRedirect", () => {
  it("sends a user with no profile to /welcome once", async () => {
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([])));
    open();
    expect(await screen.findByRole("heading", { name: "Welcome" })).toBeTruthy();
  });

  it("does not send them again after the first time", async () => {
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([])));
    open();
    await screen.findByRole("heading", { name: "Welcome" });
    cleanup();

    open();
    expect(await screen.findByRole("heading", { name: "Today" })).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole("heading", { name: "Welcome" })).toBeNull();
  });

  it("leaves a user with a profile on the page", async () => {
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])));
    open();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByRole("heading", { name: "Today" })).toBeTruthy();
  });
});
