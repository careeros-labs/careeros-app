import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { SignInLinkPage, signInWithLink } from "./sign-in-link";
import { ravi, renderRoutes, server } from "./test-setup";

const token = "a-fictional-token-of-enough-length";

function openLink() {
  window.history.replaceState(null, "", `/sign-in/link#token=${token}`);
  renderRoutes(
    [
      { path: "/sign-in/link", Component: SignInLinkPage, loader: signInWithLink },
      { path: "/", Component: () => <h1>Today</h1> },
      { path: "/sign-in", Component: () => <h1>Sign in</h1> },
    ],
    "/sign-in/link",
  );
}

describe("sign-in link page", () => {
  it("removes the token from the address bar before it POSTs, and POSTs it once", async () => {
    const posts: { body: unknown; addressBar: string }[] = [];
    server.use(
      http.post("/auth/email/verify", async ({ request }) => {
        posts.push({ body: await request.json(), addressBar: window.location.href });
        return HttpResponse.json(ravi);
      }),
    );
    openLink();

    expect(await screen.findByRole("heading", { name: "Today" })).toBeTruthy();
    expect(posts).toHaveLength(1);
    expect(posts[0]?.body).toEqual({ token });
    expect(posts[0]?.addressBar).not.toContain(token);
  });

  it("shows expired or already used on magic_link_used_or_expired and links to /sign-in", async () => {
    server.use(
      http.post("/auth/email/verify", () =>
        HttpResponse.json(
          { error: { code: "magic_link_used_or_expired", message: "This link has expired." } },
          { status: 400 },
        ),
      ),
    );
    openLink();

    expect(await screen.findByText(/This link has expired or was already used/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Send a new link" }).getAttribute("href")).toBe(
      "/sign-in",
    );
  });
});
