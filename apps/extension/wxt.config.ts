import { defineConfig } from "wxt";
import { apiBase } from "./lib/api-base";
import { ATS_HOSTS } from "./lib/ats-hosts";

export default defineConfig({
  imports: false,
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
      "Save job pages to CareerOS and fill job application forms from your CareerOS profile. You check every answer and click Submit yourself.",
    permissions: ["activeTab", "identity", "scripting", "storage"],
    host_permissions: [...ATS_HOSTS, `${apiBase(process.env.WXT_API_BASE, mode)}/*`],
  }),
});
