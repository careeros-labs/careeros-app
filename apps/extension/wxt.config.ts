import { defineConfig } from "wxt";
import { ATS_HOSTS } from "./lib/ats-hosts";

export default defineConfig({
  imports: false,
  // Chrome preloads modules itself; Vite's fallback would add a fetch() to the popup.
  vite: () => ({ build: { modulePreload: { polyfill: false } } }),
  manifest: {
    name: "CareerOS",
    description:
      "Fill job application forms with your CareerOS profile and preview job pages to save. You check every answer and click Submit yourself.",
    permissions: ["activeTab", "scripting", "storage"],
    host_permissions: ATS_HOSTS,
  },
});
