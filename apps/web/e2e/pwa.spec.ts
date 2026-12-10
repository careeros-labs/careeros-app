import { expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

// Runs against FastAPI serving the real build (like csp.spec.ts), so the real headers and CSP apply.

test("the install files are served with the right types and fresh-check caching", async ({
  request,
}) => {
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.headers()["content-type"]).toBe("application/manifest+json");
  const app = (await manifest.json()) as {
    name: string;
    display: string;
    icons: { src: string }[];
  };
  expect(app).toMatchObject({ name: "CareerOS", display: "standalone" });
  for (const icon of app.icons) {
    const file = await request.get(icon.src);
    expect(file.headers()["content-type"], icon.src).toBe("image/png");
  }

  const worker = await request.get("/sw.js");
  expect(worker.headers()["content-type"]).toMatch(/^text\/javascript/);
  // A changed worker must reach people at once, so it is never cached for a year like /assets/.
  expect(worker.headers()["cache-control"]).toBe("no-cache");

  const offline = await request.get("/offline.html");
  expect(await offline.text()).toContain("You are offline");
});

test("the worker starts under the CSP, stores no API answers, and shows the offline page", async ({
  page,
  context,
}) => {
  const violations: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) violations.push(message.text());
  });
  page.on("pageerror", (error) => violations.push(error.message));
  await skipWelcome(page);

  await page.goto("/sign-in");
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
    "href",
    "/manifest.webmanifest",
  );
  await page.evaluate(() => navigator.serviceWorker.ready);
  // The first load is not yet controlled by the worker; the second one is.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  expect(await page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)).toMatch(
    /\/sw\.js$/,
  );

  // The page asked the API (/api/v1/me and more); none of it may be in the cache.
  const cached = await page.evaluate(async () => {
    const paths: string[] = [];
    for (const name of await caches.keys()) {
      for (const request of await (await caches.open(name)).keys()) {
        paths.push(new URL(request.url).pathname);
      }
    }
    return paths;
  });
  expect(cached).toContain("/offline.html");
  expect(cached.some((path) => path.startsWith("/assets/"))).toBe(true);
  expect(cached.filter((path) => !path.startsWith("/assets/") && path !== "/offline.html")).toEqual(
    [],
  );

  await context.setOffline(true);
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "You are offline" })).toBeVisible();
  await context.setOffline(false);
  expect(violations).toEqual([]);
});
