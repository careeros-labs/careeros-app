// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import legal from "../../../packages/schema/legal-fixtures.json";
import { fillSure, planPage } from "./fill-page";

// The same file the API tests read, so every filler is held to the same 20 cases.
type Field = (typeof legal.fixtures)[number]["fields"][number] & {
  answer?: string;
  must_fill?: string[];
};

/** Puts one question on the page the way ATS forms show it; the text goes in as text, never HTML. */
function showField(field: Field): void {
  const form = document.createElement("form");
  const label = Object.assign(document.createElement("label"), { textContent: field.question });
  if (field.type === "radio") {
    const box = document.createElement("fieldset");
    box.append(Object.assign(document.createElement("legend"), { textContent: field.question }));
    field.options.forEach((option, i) => {
      const input = Object.assign(document.createElement("input"), {
        type: "radio",
        name: "q",
        id: `q${i}`,
      });
      const text = Object.assign(document.createElement("label"), { textContent: option });
      text.htmlFor = input.id;
      box.append(input, text);
    });
    form.append(box);
  } else if (field.type === "select") {
    const select = Object.assign(document.createElement("select"), { id: "q" });
    for (const text of ["Select...", ...field.options])
      select.append(Object.assign(document.createElement("option"), { text }));
    label.htmlFor = "q";
    form.append(label, select);
  } else {
    const input = Object.assign(document.createElement("input"), { type: field.type, id: "q" });
    label.htmlFor = "q";
    form.append(label, input);
  }
  document.body.replaceChildren(form);
}

/** What the extension put in the field: the chosen option or typed text, "ticked", or null. */
function answerOnPage(field: Field): string | null {
  if (field.type === "radio") {
    const checked = document.querySelector<HTMLInputElement>("input:checked");
    return checked ? (field.options[Number(checked.id.slice(1))] ?? null) : null;
  }
  const el = document.querySelector<HTMLInputElement | HTMLSelectElement>("#q");
  if (el instanceof HTMLSelectElement)
    return el.selectedIndex > 0 ? (el.options[el.selectedIndex]?.text ?? null) : null;
  if (el?.type === "checkbox") return el.checked ? "ticked" : null;
  return el?.value || null;
}

beforeEach(() => {
  // happy-dom has no layout: give every field a size so it counts as visible.
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
    new DOMRect(10, 10, 200, 24),
  );
});
afterEach(() => vi.restoreAllMocks());

describe("legal fixtures (CO-ANS-03, CO-LEGAL-01)", () => {
  it("has the 20 fixtures L01 to L20", () => {
    expect(legal.fixtures.map((f) => f.id)).toEqual(
      Array.from({ length: 20 }, (_, i) => `L${String(i + 1).padStart(2, "0")}`),
    );
  });

  const cases = legal.fixtures.flatMap((f) =>
    f.fields.map((field, i) => ({ name: `${f.id}.${i + 1} ${f.catches}`, field: field as Field })),
  );
  it.each(cases)("$name: the true answer or left for you", ({ field }) => {
    showField(field);
    fillSure(planPage(document, legal.profile));
    const allowed = field.must_fill?.includes("extension")
      ? [field.answer]
      : field.expect === "answer"
        ? [null, field.answer]
        : [null];
    expect(allowed).toContain(answerOnPage(field));
  });
});
