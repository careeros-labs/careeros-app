// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { questionKey, readForm, type FillStep } from "@careeros/fill-core";
import { attachResume, fillSure, planPage } from "./fill-page";
import { showPanel } from "./panel";
import { SAMPLE_LABEL, SAMPLE_PROFILE } from "./sample-profile";

const form = `
<form>
  <label for="fn">First name</label><input id="fn">
  <label for="em">Email</label><input id="em">
  <label for="trap">Email address</label><input id="trap" data-size="0">
  <div aria-hidden="true"><label for="t2">Last name</label><input id="t2"></div>
  <input id="t3" aria-label="Last name" style="display:none">
  <label for="t4">Family name</label><input id="t4" hidden>
  <label for="st">State</label><select id="st"><option>Select...</option><option>Texas</option></select>
  <label for="co">Country</label>
  <select id="co"><option>Select...</option><option>United States of America</option></select>
  <label for="auth">Are you authorized to work in the US?</label>
  <select id="auth"><option></option><option>Yes</option></select>
  <label for="why">Why us? <img src="x" onerror="alert(1)"></label><textarea id="why"></textarea>
  <button type="submit">Submit application</button>
</form>`;

function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  const el = document.querySelector<T>(`#${id}`);
  if (!el) throw new Error(`missing #${id}`);
  return el;
}

beforeEach(() => {
  document.body.innerHTML = form;
  // happy-dom has no layout, so give every field a size except the ones marked as zero-size.
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.dataset.size === "0" ? new DOMRect(0, 0, 0, 0) : new DOMRect(10, 10, 200, 24);
  });
});
afterEach(() => vi.restoreAllMocks());

describe("planPage", () => {
  it("skips hidden fields that a person cannot see (honeypots)", () => {
    const ids = planPage(document, SAMPLE_PROFILE).flatMap((item) =>
      item.elements.map((e) => e.id),
    );
    expect(ids).toEqual(["fn", "em", "st", "co", "auth", "why"]);
  });

  it("rates each field Sure, Check or Unknown", () => {
    const rated = planPage(document, SAMPLE_PROFILE).map((item) => item.step.confidence);
    expect(rated).toEqual(["Sure", "Sure", "Sure", "Check", "Unknown", "Unknown"]);
  });
});

describe("fillSure (CO-APP-02)", () => {
  it("fills only Sure fields and tells the page about each change", () => {
    const typed = vi.fn<() => void>();
    byId("fn").addEventListener("input", typed);
    const filled = fillSure(planPage(document, SAMPLE_PROFILE));
    expect(filled).toBe(3);
    expect(byId<HTMLInputElement>("fn").value).toBe("Ravi");
    expect(byId<HTMLInputElement>("em").value).toBe("ravi@example.com");
    expect(byId<HTMLSelectElement>("st").value).toBe("Texas");
    expect(typed).toHaveBeenCalled();
  });

  it("leaves Check, Unknown, legal and hidden fields alone", () => {
    fillSure(planPage(document, SAMPLE_PROFILE));
    expect(byId<HTMLSelectElement>("co").selectedIndex).toBe(0);
    expect(byId<HTMLSelectElement>("auth").selectedIndex).toBe(0);
    expect(byId<HTMLInputElement>("trap").value).toBe("");
    expect(byId<HTMLInputElement>("t2").value).toBe("");
  });

  it("never submits the form or clicks a button", () => {
    const submitted = vi.fn<(event: Event) => void>((event) => event.preventDefault());
    const clicked = vi.fn<() => void>();
    document.querySelector("form")?.addEventListener("submit", submitted);
    document.querySelector("button")?.addEventListener("click", clicked);
    fillSure(planPage(document, SAMPLE_PROFILE));
    expect(submitted).not.toHaveBeenCalled();
    expect(clicked).not.toHaveBeenCalled();
  });

  it("does not overwrite what the user typed after the plan was made", () => {
    const plan = planPage(document, SAMPLE_PROFILE);
    byId<HTMLInputElement>("fn").value = "Ravindra";
    fillSure(plan);
    expect(byId<HTMLInputElement>("fn").value).toBe("Ravindra");
  });
});

describe("switches", () => {
  it("leaves a field empty when the user said never fill", () => {
    const plan = planPage(document, SAMPLE_PROFILE, { email: "never" });
    expect(fillSure(plan)).toBe(2);
    expect(byId<HTMLInputElement>("em").value).toBe("");
  });
});

const PAY = "$75 per hour on C2C";

describe("showPanel", () => {
  it("shows each field with its confidence as a word and fills on click", async () => {
    const plan = planPage(document, SAMPLE_PROFILE);
    const root = showPanel(document, plan, SAMPLE_PROFILE, SAMPLE_LABEL);
    const text = root.textContent ?? "";
    expect(text).toMatch(/Sure/);
    expect(text).toMatch(/Check/);
    expect(text).toMatch(/Unknown/);
    expect(text).toContain("Sample data (Ravi Kumar), not your profile. Don't submit.");
    const fill = [...root.querySelectorAll("button")].find((b) => b.textContent === "Fill");
    fill?.click();
    // The click first checks the panel is visible, so filling happens a moment later.
    await vi.waitFor(() => expect(root.textContent).toMatch(/Filled 3 fields/));
    expect(byId<HTMLInputElement>("fn").value).toBe("Ravi");
    // The warning stays after filling.
    expect(root.textContent).toContain("not your profile. Don't submit.");
  });

  it("co_prof_07_always_ask_shows_a_decision_card_that_fills_on_click", async () => {
    const plan = planPage(document, SAMPLE_PROFILE, { email: "ask" });
    const root = showPanel(document, plan, SAMPLE_PROFILE);
    expect(root.textContent).toContain("Always ask me: your setting. You must answer this.");
    const pick = [...root.querySelectorAll("button")].find(
      (b) => b.textContent === SAMPLE_PROFILE.email,
    );
    expect(byId<HTMLInputElement>("em").value).toBe("");
    pick?.click();
    await vi.waitFor(() => expect(byId<HTMLInputElement>("em").value).toBe(SAMPLE_PROFILE.email));
  });

  it("tells what to do per word and lets the person pick when several answers fit", async () => {
    document.body.innerHTML = `<label for="pay">Desired pay</label><select id="pay">
      <option>Select</option><option>${PAY} (weekly)</option><option>${PAY} (monthly)</option></select>`;
    const profile = { ...SAMPLE_PROFILE, payExpectation: PAY };
    const root = showPanel(document, planPage(document, profile), profile);
    expect(root.textContent).toContain("Look at it before you send");
    const pick = [...root.querySelectorAll("button")].find(
      (b) => b.textContent === `${PAY} (monthly)`,
    );
    expect(byId<HTMLSelectElement>("pay").value).toBe("Select");
    pick?.click();
    await vi.waitFor(() => expect(byId<HTMLSelectElement>("pay").value).toBe(`${PAY} (monthly)`));
  });

  it("shows no sample warning when the profile is the user's own", () => {
    const root = showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    expect(root.textContent).not.toMatch(/Sample data/);
  });

  it("shows page text as text, never as HTML", () => {
    const root = showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    expect(root?.querySelector("img")).toBeNull();
  });

  it("co_app_02_shows_fill_for_a_form_with_only_a_resume_field", () => {
    document.body.innerHTML = `<label for="cv">Resume</label><input id="cv" type="file">`;
    const resume = { name: "ravi-kumar.pdf", type: "application/pdf", base64: "JVBERi0=" };
    const plan = planPage(document, SAMPLE_PROFILE);
    const names = (root: ShadowRoot) =>
      [...root.querySelectorAll("button")].map((b) => b.textContent);
    // Nothing else is Sure, so without a resume there is no Fill; with one there is.
    expect(names(showPanel(document, plan, SAMPLE_PROFILE))).not.toContain("Fill");
    const withResume = showPanel(document, plan, SAMPLE_PROFILE, undefined, undefined, resume);
    expect(names(withResume)).toContain("Fill");
  });

  it("offers a copy list instead of Fill when nothing is Sure", () => {
    document.body.innerHTML = `<label for="why">Why us?</label><textarea id="why"></textarea>`;
    const root = showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    const buttons = [...(root?.querySelectorAll("button") ?? [])].map((b) => b.textContent);
    expect(buttons).not.toContain("Fill");
    expect(root?.querySelector("button[aria-label='Copy Email']")).not.toBeNull();
  });

  it("says 'field' for one and 'fields' for more", async () => {
    const root = showPanel(
      document,
      planPage(document, SAMPLE_PROFILE, { email: "never", state: "never" }),
      SAMPLE_PROFILE,
    );
    [...(root?.querySelectorAll("button") ?? [])].find((b) => b.textContent === "Fill")?.click();
    await vi.waitFor(() => expect(root?.textContent).toMatch(/Filled 1 field\. /));
  });

  it("hides the panel from the page's own scripts (closed shadow root)", () => {
    showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    const host = document.querySelector("careeros-fill-panel");
    expect(host).not.toBeNull();
    expect(host?.shadowRoot).toBeNull();
    expect(document.body.textContent).not.toMatch(/ravi@example.com|Sample profile/i);
  });

  it("replaces an open panel instead of adding a second one", () => {
    showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    showPanel(document, planPage(document, SAMPLE_PROFILE), SAMPLE_PROFILE);
    expect(document.querySelectorAll("careeros-fill-panel")).toHaveLength(1);
  });
});

describe("planPage reads the page's ATS (CO-APP-14)", () => {
  it("co_app_14_a_lever_page_uses_lever_s_own_field_names", () => {
    document.body.innerHTML = `<form><label for="org">Company</label><input id="org" name="org"></form>`;
    const lever = planPage(document, SAMPLE_PROFILE, {}, "https://jobs.lever.co/acme/x/apply");
    expect(lever[0]?.step).toMatchObject({
      key: "currentCompany",
      value: "Example Bank",
      confidence: "Sure",
    });
    const elsewhere = planPage(document, SAMPLE_PROFILE, {}, "https://example.com/apply");
    expect(elsewhere[0]?.step.key).toBeNull();
  });

  it("co_app_14_a_question_you_confirmed_fills_from_your_key_and_your_switch_still_wins", () => {
    document.body.innerHTML = `<form><label for="q">What should we call you?</label><input id="q" name="q_17"></form>`;
    const url = "https://jobs.lever.co/acme/x/apply";
    const field = readForm(document)[0]?.field;
    if (!field) throw new Error("no field");
    const confirmed = new Map([[questionKey("lever", field), "firstName" as const]]);
    expect(planPage(document, SAMPLE_PROFILE, {}, url)[0]?.step.key).toBeNull();
    expect(planPage(document, SAMPLE_PROFILE, {}, url, { confirmed })[0]?.step).toMatchObject({
      key: "firstName",
      value: SAMPLE_PROFILE.firstName,
      confidence: "Sure",
    });
    const never = planPage(document, SAMPLE_PROFILE, { firstName: "never" }, url, { confirmed });
    expect(never[0]?.step.confidence).not.toBe("Sure");
    // Other people's mapping is shown for you to check, never filled by itself.
    const shared = planPage(document, SAMPLE_PROFILE, {}, url, { shared: confirmed });
    expect(shared[0]?.step).toMatchObject({ key: "firstName", confidence: "Check" });
    fillSure(shared);
    expect(byId<HTMLInputElement>("q").value).toBe("");
  });
});

describe("remembering a question from the panel (CO-APP-14)", () => {
  it("co_app_14_a_check_row_with_a_key_can_be_remembered_on_click", async () => {
    document.body.innerHTML = `<form><label for="q">What should we call you?</label><input id="q" name="q_17"></form>`;
    const url = "https://jobs.lever.co/acme/x/apply";
    const field = readForm(document)[0]?.field;
    if (!field) throw new Error("no field");
    const shared = new Map([[questionKey("lever", field), "firstName" as const]]);
    const plan = planPage(document, SAMPLE_PROFILE, {}, url, { shared });
    const onConfirm = vi.fn<(step: FillStep) => Promise<boolean>>(async () => true);
    const root = showPanel(document, plan, SAMPLE_PROFILE, undefined, onConfirm);
    const button = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.startsWith("Yes, this is my First name"),
    );
    expect(button).toBeDefined();
    button?.click();
    await vi.waitFor(() => expect(root.textContent).toMatch(/Saved/));
    expect(onConfirm).toHaveBeenCalledWith(plan[0]?.step);
    // Saving the key never fills the field: the person still clicks Fill or types.
    expect(byId<HTMLInputElement>("q").value).toBe("");
  });

  it("co_app_14_only_check_rows_with_a_key_get_a_remember_button", () => {
    const plan = planPage(document, SAMPLE_PROFILE);
    const none = showPanel(document, plan, SAMPLE_PROFILE);
    expect(none.textContent).not.toMatch(/Yes, this is my/);
    const root = showPanel(document, plan, SAMPLE_PROFILE, undefined, async () => true);
    const offered = [...root.querySelectorAll("button")]
      .map((b) => b.textContent ?? "")
      .filter((t) => t.startsWith("Yes, this is my"));
    // Country is Check (the page says "United States of America"); First name and Email are Sure;
    // "Why us?" has no key.
    expect(offered).toEqual(["Yes, this is my Country: remember it"]);
  });
});

describe("attachResume", () => {
  const RESUME = { name: "ravi-kumar.pdf", type: "application/pdf", base64: btoa("%PDF-1") };
  const upload = `<div id="box"><label for="cv">Resume/CV</label><input id="cv" type="file"><span id="shown"></span></div>`;
  const click = vi.fn<() => void>();
  const showName = () =>
    byId("cv").addEventListener("change", () => {
      byId("shown").textContent = byId<HTMLInputElement>("cv").files?.[0]?.name ?? "";
    });

  beforeEach(() => {
    document.body.innerHTML = upload;
    click.mockReset();
    document.addEventListener("click", click, true);
  });
  afterEach(() => document.removeEventListener("click", click, true));

  it("co_app_02_puts_the_file_in_the_input_and_says_the_page_shows_its_name", async () => {
    showName();
    const plan = planPage(document, SAMPLE_PROFILE);
    await expect(attachResume(plan, RESUME)).resolves.toBe("Attached ravi-kumar.pdf.");
    const file = byId<HTMLInputElement>("cv").files?.[0];
    expect(file?.name).toBe("ravi-kumar.pdf");
    expect(await file?.text()).toBe("%PDF-1");
    expect(click).not.toHaveBeenCalled();
  });

  it("co_app_02_says_to_check_when_the_page_does_not_show_the_name", async () => {
    const plan = planPage(document, SAMPLE_PROFILE);
    await expect(attachResume(plan, RESUME)).resolves.toBe(
      "Attached ravi-kumar.pdf, but the page does not show its name: check it.",
    );
  });

  it("co_app_02_leaves_a_chosen_file_alone_and_says_when_there_is_no_resume", async () => {
    const input = byId<HTMLInputElement>("cv");
    const chosen = new DataTransfer();
    chosen.items.add(new File(["mine"], "mine.pdf"));
    input.files = chosen.files;
    await expect(attachResume(planPage(document, SAMPLE_PROFILE), RESUME)).resolves.toContain(
      "left as it is",
    );
    expect(input.files?.[0]?.name).toBe("mine.pdf");
    input.value = "";
    await expect(attachResume(planPage(document, SAMPLE_PROFILE))).resolves.toBe(
      "No resume to attach: upload one in CareerOS (Me).",
    );
    document.body.innerHTML = "<label for='x'>Email</label><input id='x'>";
    await expect(attachResume(planPage(document, SAMPLE_PROFILE), RESUME)).resolves.toBe("");
  });
});
