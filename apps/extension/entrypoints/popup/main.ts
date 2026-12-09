import { browser } from "wxt/browser";
import type { AuthReply } from "../../lib/auth";
import type { SaveReply } from "../../lib/save-job";
import {
  captureFromBlocks,
  previewFromBlocks,
  readJsonLdBlocks,
  showPreview,
} from "../../lib/job-preview";
import { activeTab } from "./active-tab";
import { showFillTools } from "./fill-tools";

const status = document.querySelector<HTMLDivElement>("#status");
const fillTools = document.querySelector<HTMLDivElement>("#fill-tools");
const account = document.querySelector<HTMLParagraphElement>("#account");
const authButton = document.querySelector<HTMLButtonElement>("#auth");

void askAuth("auth-status");
authButton?.addEventListener("click", () => {
  void askAuth(authButton.dataset.action === "sign-out" ? "sign-out" : "sign-in");
});

document.querySelector("#save")?.addEventListener("click", () => {
  void previewJob();
});

// Runs only on this click, in the tab the user is looking at (activeTab), and reads only JSON-LD.
// The click is the user's choice to save: the worker then sends the job to CareerOS.
async function previewJob() {
  if (!status) return;
  let tab: { id: number; url?: string };
  let blocks: unknown;
  try {
    tab = await activeTab();
    const [result] = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      func: readJsonLdBlocks,
    });
    blocks = result?.result;
  } catch {
    status.textContent = "This page can't be read. Open a job page and try again.";
    return;
  }
  showPreview(status, previewFromBlocks(blocks));
  const posting = captureFromBlocks(blocks);
  if (!posting) return;
  const line = document.createElement("p");
  line.textContent = "Saving to CareerOS…";
  status.append(line);
  showSaved(line, await askToSave(tab.url, posting));
}

async function askToSave(url: string | undefined, posting: Record<string, string>) {
  try {
    const reply: SaveReply = await browser.runtime.sendMessage({ type: "save-job", url, posting });
    return reply;
  } catch {
    return { saved: false, error: "CareerOS could not be reached. Please try again." };
  }
}

function showSaved(line: HTMLElement, reply: SaveReply) {
  if (!reply.saved) {
    line.textContent = reply.error ?? "Saving did not work. Please try again.";
    return;
  }
  const link = document.createElement("a");
  link.href = `${import.meta.env.WXT_API_BASE}/applications`;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = "Open in Applications";
  line.replaceChildren("Saved to CareerOS · ", link);
}

// Only the background worker holds tokens; it answers with who is signed in, never a token.
async function askAuth(type: string) {
  if (!account || !authButton) return;
  authButton.disabled = true;
  try {
    const reply: AuthReply = await browser.runtime.sendMessage({ type });
    const who = reply.signedIn ? (reply.email ? `Signed in as ${reply.email}` : "Signed in") : "";
    account.textContent = [who, reply.error ?? ""].filter(Boolean).join(". ");
    authButton.textContent = reply.signedIn ? "Sign out" : "Sign in";
    authButton.dataset.action = reply.signedIn ? "sign-out" : "sign-in";
    showFill(reply.signedIn);
  } catch {
    account.textContent = "CareerOS could not be reached. Check your connection and try again.";
  } finally {
    authButton.disabled = false;
  }
}

// Development builds fill with a labelled sample person, so they need no sign-in.
function showFill(signedIn: boolean) {
  if (!fillTools || !status) return;
  if (signedIn || import.meta.env.MODE === "development") showFillTools(fillTools, status);
  else fillTools.textContent = "Sign in to fill forms";
}
