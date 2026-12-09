import type { Frame, Page } from "@playwright/test";

// A page, or a cross-site iframe in it (an embedded application form).
type Target = Page | Frame;
const pageOf = (target: Target): Page => ("mouse" in target ? target : target.page());

type DomNode = {
  nodeName: string;
  backendNodeId: number;
  children?: DomNode[];
  shadowRoots?: DomNode[];
};

function findPanel(node: DomNode): DomNode | undefined {
  if (node.nodeName === "CAREEROS-FILL-PANEL") return node;
  for (const child of [...(node.children ?? []), ...(node.shadowRoots ?? [])]) {
    const found = findPanel(child);
    if (found) return found;
  }
  return undefined;
}

// The panel's shadow root is closed, so neither page scripts nor Playwright locators can see
// into it. The DevTools protocol can: it runs `fn` with `this` set to the panel's shadow root.
async function inPanel(target: Target, fn: string, arg = ""): Promise<unknown> {
  const cdp = await pageOf(target).context().newCDPSession(target);
  try {
    const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true });
    const shadow = findPanel(root)?.shadowRoots?.[0];
    if (!shadow) return undefined;
    const { object } = await cdp.send("DOM.resolveNode", { backendNodeId: shadow.backendNodeId });
    const { result } = await cdp.send("Runtime.callFunctionOn", {
      objectId: object.objectId,
      functionDeclaration: fn,
      arguments: [{ value: arg }],
      returnByValue: true,
    });
    return result.value;
  } finally {
    await cdp.detach();
  }
}

export async function panelText(target: Target): Promise<string> {
  const text = await inPanel(target, "function () { return this.textContent; }");
  return typeof text === "string" ? text : "";
}

/** Button names in the panel: the aria-label if there is one, else the text. */
export async function panelButtons(target: Target): Promise<string[]> {
  const names = await inPanel(
    target,
    `function () {
      return [...this.querySelectorAll("button")].map((b) => b.getAttribute("aria-label") ?? b.textContent);
    }`,
  );
  return Array.isArray(names) ? names.map(String) : [];
}

/** A real mouse click on a panel button, found by its aria-label or text. */
export async function clickInPanel(target: Target, name: string): Promise<void> {
  const point = await inPanel(
    target,
    `function (name) {
      const button = [...this.querySelectorAll("button")].find(
        (b) => b.getAttribute("aria-label") === name || b.textContent === name,
      );
      if (!button) return null;
      button.scrollIntoView({ block: "center" });
      const box = button.getBoundingClientRect();
      return [box.x + box.width / 2, box.y + box.height / 2];
    }`,
    name,
  );
  if (!Array.isArray(point) || typeof point[0] !== "number" || typeof point[1] !== "number")
    throw new Error(`no "${name}" button in the panel`);
  // Inside an iframe the point is relative to the frame, so add where the frame sits on the page.
  const frame = "mouse" in target ? null : await (await target.frameElement()).boundingBox();
  await pageOf(target).mouse.click(point[0] + (frame?.x ?? 0), point[1] + (frame?.y ?? 0));
}
