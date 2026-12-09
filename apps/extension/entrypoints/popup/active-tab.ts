import { browser } from "wxt/browser";

/** The tab the user is looking at; with activeTab, its url is known after the popup click. */
export async function activeTab(): Promise<{ id: number; url?: string }> {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  if (tab?.id === undefined) throw new Error("no tab");
  return { id: tab.id, url: tab.url };
}
