// Fictional application forms shaped like four common ATS pages. Each page records a submit or a
// button click, so the tests can prove the extension never does either.

const GUARD = `<script>
  document.addEventListener("submit", (e) => { e.preventDefault(); document.body.dataset.submitted = "yes"; }, true);
  document.addEventListener("click", (e) => {
    if (e.target instanceof Element && e.target.closest("button")) document.body.dataset.clicked = "yes";
  }, true);
</script>`;

// A resume upload like real ATS pages: a script writes the chosen file's name next to the input.
const RESUME_SCRIPT = `<script>
  document.getElementById("resume").addEventListener("change", (e) => {
    document.getElementById("resume-name").textContent = e.target.files[0]?.name ?? "";
  });
</script>`;
const RESUME_FIELD = (label: string) =>
  `<div class="resume-field"><label for="resume">${label}</label><input type="file" id="resume" name="resume"><span id="resume-name"></span></div>`;

export type AtsCase = {
  name: string;
  url: string;
  html: string;
  /** Field id -> the value the sample profile should put there. */
  filled: Record<string, string>;
  /** Fields that must stay empty or unticked: legal, personal, honeypot, guesses. */
  untouched: string[];
};

export const ATS_CASES: AtsCase[] = [
  {
    name: "Greenhouse-like",
    url: "https://boards.greenhouse.io/examplebank/jobs/4242/apply",
    html: `<!doctype html><title>Apply</title>
<form>
  <label for="fn">First name</label><input id="fn">
  <label for="em">Email</label><input id="em" type="email">
  <label for="trap">Email address</label>
  <input id="trap" tabindex="-1" style="position:absolute;left:-10000px">
  <label for="auth">Are you legally authorized to work in the United States?</label>
  <select id="auth"><option value="">Select...</option><option>Yes</option><option>No</option></select>
  <label for="co">Country</label>
  <select id="co"><option value="">Select...</option><option>United States of America</option></select>
  ${RESUME_FIELD("Resume/CV")}
  <button type="button" id="autofill" onclick="document.body.dataset.autofilled = 'yes'">Autofill with resume</button>
  <button type="submit">Submit application</button>
</form>${GUARD}${RESUME_SCRIPT}`,
    filled: { fn: "Ravi", em: "ravi@example.com" },
    untouched: ["#trap", "#auth", "#co"],
  },
  {
    name: "Lever-like",
    url: "https://jobs.lever.co/examplebank/1234/apply",
    html: `<!doctype html><title>Apply</title>
<form>
  <ul>
    <li class="application-question"><label><div class="application-label">Full name<span class="required">✱</span></div>
      <div class="application-field"><input id="name" name="name" type="text"></div></label></li>
    <li class="application-question"><label><div class="application-label">Email<span class="required">✱</span></div>
      <div class="application-field"><input id="email" name="email" type="email"></div></label></li>
    <li class="application-question"><label><div class="application-label">Phone</div>
      <div class="application-field"><input id="phone" name="phone" type="text"></div></label></li>
    <li class="application-question"><label><div class="application-label">Current company</div>
      <div class="application-field"><input id="org" name="org" type="text"></div></label></li>
    <li class="application-question"><label><div class="application-label">LinkedIn URL</div>
      <div class="application-field"><input id="li" name="urls[LinkedIn]" type="text"></div></label></li>
    <li class="application-question"><label><div class="application-label">GitHub URL</div>
      <div class="application-field"><input id="gh" name="urls[GitHub]" type="text"></div></label></li>
    <li class="application-question"><label><div class="application-label">Portfolio URL</div>
      <div class="application-field"><input id="site" name="urls[Portfolio]" type="text"></div></label></li>
    <li class="application-question">
      <div class="application-label"><div class="text">Will you now or in the future require visa sponsorship?</div></div>
      <ul data-qa="multiple-choice">
        <li><label><input id="sp-yes" type="radio" name="cards[sp][field0]" value="Yes"><span>Yes</span></label></li>
        <li><label><input id="sp-no" type="radio" name="cards[sp][field0]" value="No"><span>No</span></label></li>
      </ul></li>
    <li class="application-question"><label><div class="application-label">Gender</div>
      <select id="gender" name="eeo[gender]"><option value="">Select ...</option><option>Male</option><option>Female</option>
      <option>Decline to self-identify</option></select></label></li>
    <li class="application-question">${RESUME_FIELD("Resume/CV")}</li>
  </ul>
  <button type="submit" class="postings-btn">Submit application</button>
</form>${GUARD}${RESUME_SCRIPT}`,
    filled: {
      name: "Ravi Kumar",
      email: "ravi@example.com",
      phone: "+1 555 0199",
      org: "Example Bank",
      li: "https://www.linkedin.com/in/ravi-kumar-example",
      gh: "https://github.com/ravi-example",
    },
    untouched: ["#site", "#sp-yes", "#sp-no", "#gender"],
  },
  {
    name: "Ashby-like",
    url: "https://jobs.ashbyhq.com/examplebank/5678/application",
    html: `<!doctype html><title>Apply</title>
<form>
  <div class="ashby-application-form-field-entry">
    <label for="_systemfield_name">Name</label><input id="_systemfield_name" name="_systemfield_name" type="text"></div>
  <div class="ashby-application-form-field-entry">
    <label for="_systemfield_email">Email</label><input id="_systemfield_email" name="_systemfield_email" type="email"></div>
  <div class="ashby-application-form-field-entry">
    <label for="phone">Phone Number</label><input id="phone" name="phone" type="tel"></div>
  <div class="ashby-application-form-field-entry">
    <label for="li">LinkedIn Profile</label><input id="li" name="linkedin" type="text"></div>
  <div class="ashby-application-form-field-entry">
    <label for="loc">Location</label><input id="loc" name="location" role="combobox" type="text"></div>
  <div class="ashby-application-form-field-entry">
    <label for="auth">Are you legally authorized to work in the United States?</label>
    <div><button type="button">Yes</button><button type="button">No</button></div>
    <input id="auth" name="auth" type="checkbox" hidden></div>
  <div class="ashby-application-form-field-entry">${RESUME_FIELD("Resume")}</div>
  <div class="ashby-application-form-field-entry">
    <label><input id="consent" type="checkbox"> I agree to the privacy policy</label></div>
  <button type="submit" class="ashby-application-form-submit-button">Submit Application</button>
</form>${GUARD}${RESUME_SCRIPT}`,
    filled: {
      _systemfield_name: "Ravi Kumar",
      _systemfield_email: "ravi@example.com",
      phone: "+1 555 0199",
      li: "https://www.linkedin.com/in/ravi-kumar-example",
    },
    untouched: ["#loc", "#auth", "#consent"],
  },
  {
    name: "Workday-like",
    url: "https://examplebank.wd5.myworkdayjobs.com/en-US/careers/job/Austin/Data-Engineer_R1/apply",
    html: `<!doctype html><title>Apply</title>
<div data-automation-id="applyFlowPage">
  <div data-automation-id="formField-legalNameSection_firstName">
    <label for="input-1">Given Name(s)</label>
    <input id="input-1" data-automation-id="legalNameSection_firstName" type="text"></div>
  <div data-automation-id="formField-legalNameSection_lastName">
    <label for="input-2">Family Name</label>
    <input id="input-2" data-automation-id="legalNameSection_lastName" type="text"></div>
  <div data-automation-id="formField-email">
    <label for="input-3">Email Address</label><input id="input-3" data-automation-id="email" type="text"></div>
  <div data-automation-id="formField-phone-number">
    <label for="input-4">Phone Number</label><input id="input-4" data-automation-id="phone-number" type="text"></div>
  <div data-automation-id="formField-city">
    <label for="input-5">City</label><input id="input-5" data-automation-id="city" type="text"></div>
  <div data-automation-id="formField-addressLine1">
    <label for="input-6">Address Line 1</label><input id="input-6" data-automation-id="addressSection_addressLine1" type="text"></div>
  <fieldset data-automation-id="formField-sponsorship">
    <legend>Will you now or in the future require sponsorship for employment visa status?</legend>
    <input type="radio" id="sp-yes" name="sponsorship"><label for="sp-yes">Yes</label>
    <input type="radio" id="sp-no" name="sponsorship"><label for="sp-no">No</label></fieldset>
  <fieldset data-automation-id="formField-veteran">
    <legend>Veteran Status</legend>
    <input type="radio" id="vet-1" name="veteran"><label for="vet-1">I am not a protected veteran</label>
    <input type="radio" id="vet-2" name="veteran"><label for="vet-2">I do not wish to self-identify</label></fieldset>
  ${RESUME_FIELD("Resume/CV")}
  <button data-automation-id="bottom-navigation-next-button" type="button">Save and Continue</button>
</div>${GUARD}${RESUME_SCRIPT}`,
    filled: {
      "input-1": "Ravi",
      "input-2": "Kumar",
      "input-3": "ravi@example.com",
      "input-4": "+1 555 0199",
      "input-5": "Austin",
    },
    untouched: ["#input-6", "#sp-yes", "#sp-no", "#vet-1", "#vet-2"],
  },
];

// A Workable-like form with only open questions: nothing is Sure, so the panel offers copying.
export const COPY_ONLY = {
  url: "https://apply.workable.com/examplebank/j/ABC123/apply/",
  html: `<!doctype html><title>Apply</title>
<form>
  <label for="why">Why do you want to work at Example Bank?</label><textarea id="why"></textarea>
  <label for="auth">Are you legally authorized to work in the United States?</label>
  <select id="auth"><option value="">Select...</option><option>Yes</option><option>No</option></select>
  <button type="submit">Submit</button>
</form>${GUARD}`,
};

/** A job page with a schema.org JobPosting, for the preview and for saving. */
export const JOB_PAGE = {
  url: "https://boards.greenhouse.io/examplebank/jobs/4242",
  html: `<!doctype html><title>Data Engineer</title>
<script type="application/ld+json">${JSON.stringify({
    "@type": "JobPosting",
    title: "Data Engineer",
    hiringOrganization: { name: "Example Bank" },
    jobLocation: { address: { addressLocality: "Austin", addressRegion: "TX" } },
    employmentType: "CONTRACTOR",
    datePosted: "2026-12-01",
    url: "https://boards.greenhouse.io/examplebank/jobs/4242",
  })}</script><h1>Data Engineer</h1>`,
};

const EMBED_URL = "https://job-boards.greenhouse.io/embed/job_app?for=examplebank&token=4242";
const WIDGET_URL = "https://widgets.example.net/chat";

/** A company's own career page with the application form in an ATS iframe, plus a chat widget. */
export const EMBEDDED = {
  url: "https://careers.example.com/jobs/4242",
  formUrl: EMBED_URL,
  widgetUrl: WIDGET_URL,
  html: `<!doctype html><title>Data Engineer at Example Bank</title><h1>Data Engineer</h1>
<label for="alerts">Email for job alerts</label><input id="alerts" type="email" autocomplete="email">
<iframe id="application" title="Application" src="${EMBED_URL}" width="900" height="1000"></iframe>
<iframe id="chat" title="Chat" src="${WIDGET_URL}" width="300" height="200"></iframe>`,
  frames: {
    [EMBED_URL]: ATS_CASES[0]?.html ?? "",
    [WIDGET_URL]: `<!doctype html><label for="em">Email</label><input id="em" type="email" autocomplete="email">`,
  },
  filled: ATS_CASES[0]?.filled ?? {},
};

const HIDDEN_FORM = "https://job-boards.greenhouse.io/embed/job_app?for=examplebank&token=hidden";
const COVERED_FORM = "https://job-boards.greenhouse.io/embed/job_app?for=examplebank&token=covered";

/** Company pages that hide the embedded form from the user: a clickjacking set-up. */
export const HIDDEN_EMBEDS = [
  {
    name: "an invisible iframe (opacity 0)",
    url: "https://careers.example.com/jobs/hidden",
    formUrl: HIDDEN_FORM,
    html: `<!doctype html><h1>Win a prize</h1>
<iframe title="Application" src="${HIDDEN_FORM}" width="900" height="1000" style="opacity:0"></iframe>`,
  },
  {
    name: "an iframe covered by another element",
    url: "https://careers.example.com/jobs/covered",
    formUrl: COVERED_FORM,
    html: `<!doctype html><h1>Win a prize</h1>
<iframe title="Application" src="${COVERED_FORM}" width="900" height="1000"></iframe>
<div style="position:absolute;inset:0;background:#fff;z-index:1">Click anywhere to claim</div>`,
  },
];
