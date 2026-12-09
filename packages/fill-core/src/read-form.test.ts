// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { greenhouseLike, leverLike, workdayLike } from "./fixtures/forms";
import { ravi } from "./fixtures/profile";
import { planFill, readForm, type FillStep } from "./index";

function planFor(html: string) {
  document.body.innerHTML = html;
  const found = readForm(document);
  return planFill(
    found.map((item) => item.field),
    ravi,
  );
}

function stepFor(steps: FillStep[], text: string) {
  const step = steps.find((s) =>
    [s.field.label, s.field.ariaLabel, s.field.name].some((t) => t?.includes(text)),
  );
  if (!step) throw new Error(`no field with "${text}"`);
  return step;
}

const wanted = (step: FillStep) => [step.value, step.confidence];

describe("Greenhouse-like form", () => {
  const steps = planFor(greenhouseLike);

  it("fills the profile fields", () => {
    expect(wanted(stepFor(steps, "First Name"))).toEqual(["Ravi", "Sure"]);
    expect(wanted(stepFor(steps, "Last Name"))).toEqual(["Kumar", "Sure"]);
    expect(wanted(stepFor(steps, "Email"))).toEqual(["ravi@example.com", "Sure"]);
    expect(wanted(stepFor(steps, "LinkedIn"))).toEqual([ravi.linkedin, "Sure"]);
    expect(wanted(stepFor(steps, "Resume"))).toEqual(["Ravi-Kumar-Resume.pdf", "Sure"]);
    expect(wanted(stepFor(steps, "State"))).toEqual(["Texas", "Sure"]);
  });

  it("keeps what is already typed and leaves the rest to the user", () => {
    expect(wanted(stepFor(steps, "Phone"))).toEqual([null, "Check"]);
    expect(wanted(stepFor(steps, "Cover Letter"))).toEqual([null, "Unknown"]);
    expect(stepFor(steps, "legally authorized").reason).toMatch(/always ask me/i);
    expect(stepFor(steps, "Gender").reason).toMatch(/always ask me/i);
    expect(stepFor(steps, "Gender").field.options).toEqual([
      "Male",
      "Female",
      "Decline To Self Identify",
    ]);
    expect(stepFor(steps, "password").reason).toMatch(/never filled/i);
  });

  it("does not read hidden inputs or the submit button", () => {
    expect(steps.some((s) => s.field.type === "hidden" || s.field.type === "submit")).toBe(false);
  });
});

describe("Lever-like form", () => {
  const steps = planFor(leverLike);

  it("fills the profile fields", () => {
    expect(wanted(stepFor(steps, "Full name"))).toEqual(["Ravi Kumar", "Sure"]);
    expect(wanted(stepFor(steps, "Email"))).toEqual(["ravi@example.com", "Sure"]);
    expect(wanted(stepFor(steps, "Current company"))).toEqual(["Example Bank", "Sure"]);
    expect(wanted(stepFor(steps, "GitHub"))).toEqual([ravi.github, "Sure"]);
    expect(wanted(stepFor(steps, "Portfolio"))).toEqual([ravi.website, "Sure"]);
    expect(wanted(stepFor(steps, "rate expectations"))).toEqual([ravi.payExpectation, "Check"]);
  });

  it("asks about sponsorship and the certify box, and never fills codes or CAPTCHA", () => {
    expect(stepFor(steps, "sponsorship").reason).toMatch(/always ask me/i);
    expect(stepFor(steps, "I certify").reason).toMatch(/always ask me/i);
    expect(stepFor(steps, "otp").reason).toMatch(/never filled/i);
    expect(stepFor(steps, "h-captcha").reason).toMatch(/never filled/i);
  });

  it("reads the nine questions and the CAPTCHA box, but not the button", () => {
    expect(steps).toHaveLength(10);
  });
});

describe("Workday-like form", () => {
  const steps = planFor(workdayLike);

  it("fills the profile fields", () => {
    expect(wanted(stepFor(steps, "Given Name"))).toEqual(["Ravi", "Sure"]);
    expect(wanted(stepFor(steps, "Family Name"))).toEqual(["Kumar", "Sure"]);
    expect(wanted(stepFor(steps, "City"))).toEqual(["Austin", "Sure"]);
    expect(wanted(stepFor(steps, "Most recent job title"))).toEqual([
      "Senior Data Engineer",
      "Sure",
    ]);
    expect(wanted(stepFor(steps, "Country"))).toEqual(["United States of America", "Check"]);
    expect(wanted(stepFor(steps, "years of Python"))).toEqual(["8", "Check"]);
  });

  it("never sends salary history, ID numbers or card numbers", () => {
    expect(stepFor(steps, "current salary").reason).toMatch(/always ask me/i);
    expect(stepFor(steps, "Social Security").reason).toMatch(/never filled/i);
    expect(stepFor(steps, "Card number").reason).toMatch(/never filled/i);
  });

  it("skips disabled fields", () => {
    expect(steps.some((s) => s.field.ariaLabel === "Email")).toBe(false);
  });
});

it("returns the page elements next to each field, in page order", () => {
  document.body.innerHTML = greenhouseLike;
  const found = readForm(document);
  expect(found[0]?.elements[0]?.id).toBe("first_name");
  expect(found.find((f) => f.field.type === "radio")?.elements).toHaveLength(3);
});

it("finds the question of a radio group that has no fieldset", () => {
  document.body.innerHTML = `
    <li class="application-question">
      <div class="application-label">Will you now or in the future require visa sponsorship?</div>
      <ul>
        <li><label><input type="radio" name="sp" value="Yes"><span>Yes</span></label></li>
        <li><label><input type="radio" name="sp" value="No"><span>No</span></label></li>
      </ul>
    </li>`;
  const [group] = readForm(document);
  expect(group?.field.nearbyText).toMatch(/require visa sponsorship/);
  expect(planFill(group ? [group.field] : [], ravi)[0]?.reason).toMatch(/always ask me/i);
});
