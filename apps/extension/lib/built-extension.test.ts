import { describe, expect, it } from "vitest";
import { ATS_HOSTS } from "./ats-hosts";

// Reads what `wxt build` wrote, so the checks cover what would really ship. Run the build first.
const built: Record<string, string> = import.meta.glob("../.output/chrome-mv3/**/*.{js,json}", {
  query: "?raw",
  import: "default",
  eager: true,
});
const manifestText = built["../.output/chrome-mv3/manifest.json"];

describe("the built extension", () => {
  it("asks only for activeTab, scripting, storage and the fixed company application sites", () => {
    expect(manifestText).toBeDefined();
    const manifest: unknown = JSON.parse(manifestText ?? "{}");
    expect(manifest).toMatchObject({
      manifest_version: 3,
      permissions: ["activeTab", "scripting", "storage"],
      host_permissions: ATS_HOSTS,
    });
    expect(manifest).not.toHaveProperty("optional_permissions");
    expect(manifest).not.toHaveProperty("optional_host_permissions");
    expect(manifest).not.toHaveProperty("externally_connectable");
  });

  it("has no network calls and never submits or clicks", () => {
    const scripts = Object.entries(built).filter(([path]) => path.endsWith(".js"));
    expect(scripts.length).toBeGreaterThan(0);
    const unsafe =
      /fetch\(|XMLHttpRequest|WebSocket|sendBeacon|EventSource|\.submit\(|requestSubmit|\.click\(\)/;
    expect(scripts.filter(([, code]) => unsafe.test(code)).map(([path]) => path)).toEqual([]);
  });
});
