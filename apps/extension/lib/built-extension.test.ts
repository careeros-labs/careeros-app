import { describe, expect, it } from "vitest";
import { apiBase } from "./api-base";
import { ATS_HOSTS } from "./ats-hosts";

// Reads what `wxt build` wrote, so the checks cover what would really ship. Run the build first.
const built: Record<string, string> = import.meta.glob(
  "../.output/chrome-mv3/**/*.{js,json,html}",
  { query: "?raw", import: "default", eager: true },
);
const manifestText = built["../.output/chrome-mv3/manifest.json"];
// Same variable and mode as the production build that `make check` runs first.
const API_BASE = apiBase(process.env.WXT_API_BASE, "production");
const scripts = Object.entries(built).filter(([path]) => path.endsWith(".js"));
const WORKER = "../.output/chrome-mv3/background.js";

describe("the built extension", () => {
  it("asks only for activeTab, identity, scripting, storage, the API and the fixed application sites", () => {
    expect(manifestText).toBeDefined();
    const manifest: unknown = JSON.parse(manifestText ?? "{}");
    expect(manifest).toMatchObject({
      manifest_version: 3,
      permissions: ["activeTab", "identity", "scripting", "storage"],
      host_permissions: [...ATS_HOSTS, `${API_BASE}/*`],
      content_scripts: [
        { matches: [...ATS_HOSTS].sort(), js: ["content-scripts/ats.js"], all_frames: true },
      ],
    });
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
    // The ATS patterns are only compared with frame addresses, never requested.
    expect(new Set(worker.match(/\b[a-z][a-z0-9+.-]*:\/\/[^\s"'`)]*/gi))).toEqual(
      new Set([API_BASE, ...ATS_HOSTS]),
    );
  });

  it("ships no sample person: filling uses only the signed-in user's profile", () => {
    const sample = /Ravi|ravi@example\.com|Sample data/;
    const found = Object.entries(built).filter(([, code]) => sample.test(code));
    expect(found.map(([path]) => path)).toEqual([]);
  });

  it("keeps tokens and stored profile data out of the content script, and the test-only sign-in out", () => {
    const content = scripts.filter(([path]) => path.includes("/content-scripts/"));
    expect(content.length).toBeGreaterThan(0);
    const unsafe = /storage\.session|refreshToken|Authorization|\/oauth\/|storage\.\w+\.set\(/;
    expect(content.filter(([, code]) => unsafe.test(code)).map(([path]) => path)).toEqual([]);
    const withHook = Object.entries(built).filter(([, code]) => code.includes("X-CareerOS-Test"));
    expect(withHook.map(([path]) => path)).toEqual([]);
  });
});
