import { describe, expect, it } from "vitest";
import { apiBase } from "./api-base";

// Reads what `wxt build` wrote, so the checks cover what would really ship. Run the build first.
const built: Record<string, string> = import.meta.glob(
  "../.output/chrome-mv3/**/*.{js,json,html}",
  { query: "?raw", import: "default", eager: true },
);
// The test build (`pnpm build:e2e`) is the only one with the fill tools and the content script.
const testBuild: Record<string, string> = import.meta.glob(
  "../.output/chrome-mv3-e2e/content-scripts/*.js",
  { query: "?raw", import: "default", eager: true },
);
const manifestText = built["../.output/chrome-mv3/manifest.json"];
// Same variable and mode as the production build that `make check` runs first.
const API_BASE = apiBase(process.env.WXT_API_BASE, "production");
const scripts = Object.entries(built).filter(([path]) => path.endsWith(".js"));
const WORKER = "../.output/chrome-mv3/background.js";

describe("the built extension", () => {
  it("asks only for activeTab, identity, scripting, storage and the API, with no content script", () => {
    expect(manifestText).toBeDefined();
    const manifest: unknown = JSON.parse(manifestText ?? "{}");
    expect(manifest).toMatchObject({
      manifest_version: 3,
      permissions: ["activeTab", "identity", "scripting", "storage"],
      host_permissions: [`${API_BASE}/*`],
    });
    expect(manifest).not.toHaveProperty("content_scripts");
    expect(manifestText).toContain("Save job pages you find to CareerOS.");
    expect(Object.keys(built).filter((path) => path.includes("/content-scripts/"))).toEqual([]);
    expect(manifest).not.toHaveProperty("optional_permissions");
    expect(manifest).not.toHaveProperty("optional_host_permissions");
    expect(manifest).not.toHaveProperty("externally_connectable");
  });

  it("has no network calls outside the background worker and never submits or clicks", () => {
    expect(scripts.map(([path]) => path)).toContain(WORKER);
    const network = /fetch\(|XMLHttpRequest|WebSocket|sendBeacon|EventSource/;
    const clicks = /\.submit\(|requestSubmit|\.click\(\)/;
    const unsafe = scripts.filter(
      ([path, code]) => clicks.test(code) || (path !== WORKER && network.test(code)),
    );
    expect(unsafe.map(([path]) => path)).toEqual([]);
  });

  it("lets the background worker reach only the API, with fetch alone", () => {
    const worker = built[WORKER] ?? "";
    expect(worker).not.toMatch(/XMLHttpRequest|WebSocket|sendBeacon|EventSource/);
    expect(new Set(worker.match(/\b[a-z][a-z0-9+.-]*:\/\/[^\s"'`)]*/gi))).toEqual(
      new Set([API_BASE]),
    );
  });

  it("ships no sample person and no fill tools, and says filling comes later", () => {
    const sample = /Ravi|ravi@example\.com|Fill this page|Fill settings|Sample data/;
    const found = Object.entries(built).filter(([, code]) => sample.test(code));
    expect(found.map(([path]) => path)).toEqual([]);
    const popup = scripts.filter(([path]) => path.includes("/chunks/popup"));
    expect(popup.map(([, code]) => code).join("")).toContain(
      "Filling forms comes soon. Saving jobs works now.",
    );
  });

  it("keeps tokens out of the test build's content script and the test-only sign-in out of every shipped file", () => {
    const content = Object.entries(testBuild);
    expect(content.length).toBeGreaterThan(0);
    const tokenish = /storage\.session|refreshToken|Authorization|\/oauth\//;
    expect(content.filter(([, code]) => tokenish.test(code)).map(([path]) => path)).toEqual([]);
    const withHook = Object.entries(built).filter(([, code]) => code.includes("X-CareerOS-Test"));
    expect(withHook.map(([path]) => path)).toEqual([]);
  });
});
