import { defineConfig } from "wxt";
import { apiBase } from "./lib/api-base";
import { ATS_HOSTS } from "./lib/ats-hosts";

export default defineConfig({
  imports: false,
  hooks: {
    // Filling still uses a sample person, so production builds leave the fill script out.
    "entrypoints:resolved": (wxt, entrypoints) => {
      if (wxt.config.mode !== "production") return;
      const fill = entrypoints.findIndex((entry) => entry.name === "ats");
      if (fill >= 0) entrypoints.splice(fill, 1);
    },
  },
  vite: ({ mode }) => ({
    // Chrome preloads modules itself; Vite's fallback would add a fetch() to the popup.
    build: { modulePreload: { polyfill: false } },
    define: {
      "import.meta.env.WXT_API_BASE": JSON.stringify(apiBase(process.env.WXT_API_BASE, mode)),
    },
  }),
  manifest: ({ mode }) => ({
    name: "CareerOS",
    description:
      "Save job pages you find to CareerOS. Filling application forms comes later; you will always check every answer and click Submit yourself.",
    permissions: ["activeTab", "identity", "scripting", "storage"],
    host_permissions: [
      ...(mode === "production" ? [] : ATS_HOSTS),
      `${apiBase(process.env.WXT_API_BASE, mode)}/*`,
    ],
  }),
});
