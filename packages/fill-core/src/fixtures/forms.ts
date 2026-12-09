// Hand-built application forms in the shape of three common ATS pages. All people are fictional.

export const greenhouseLike = `
<form id="application_form">
  <label for="first_name">First Name *</label>
  <input id="first_name" name="job_application[first_name]" type="text" aria-required="true">
  <label for="last_name">Last Name *</label>
  <input id="last_name" name="job_application[last_name]" type="text">
  <label for="email">Email *</label>
  <input id="email" name="job_application[email]" type="text">
  <label for="phone">Phone</label>
  <input id="phone" name="job_application[phone]" type="text" value="+1 555 0100">
  <label for="resume">Resume/CV</label>
  <input id="resume" name="job_application[resume]" type="file">
  <label for="cover">Cover Letter</label>
  <input id="cover" name="job_application[cover_letter]" type="file">
  <label for="li">LinkedIn Profile</label>
  <input id="li" name="job_application[answers][0][text_value]" type="text">
  <label for="state">State</label>
  <select id="state" name="job_application[answers][1][answer_selected_options]">
    <option value="">Select...</option><option>United States</option><option>Texas</option>
  </select>
  <label for="q_auth">Are you legally authorized to work in the United States?</label>
  <select id="q_auth" name="job_application[answers][2][boolean_value]">
    <option value="">Select...</option><option>Yes</option><option>No</option>
  </select>
  <fieldset>
    <legend>Gender</legend>
    <input type="radio" id="g1" name="gender" value="1"><label for="g1">Male</label>
    <input type="radio" id="g2" name="gender" value="2"><label for="g2">Female</label>
    <input type="radio" id="g3" name="gender" value="3"><label for="g3">Decline To Self Identify</label>
  </fieldset>
  <label for="pw">Create a password</label>
  <input id="pw" name="password" type="password">
  <input type="hidden" name="token" value="fake-token">
  <input type="submit" value="Submit Application">
</form>`;

export const leverLike = `
<form>
  <ul>
    <li class="application-question"><label><div class="application-label">Full name</div>
      <input name="name" type="text"></label></li>
    <li class="application-question"><label><div class="application-label">Email</div>
      <input name="email" type="email"></label></li>
    <li class="application-question"><label><div class="application-label">Current company</div>
      <input name="org" type="text"></label></li>
    <li class="application-question"><label><div class="application-label">GitHub URL</div>
      <input name="urls[GitHub]" type="text"></label></li>
    <li class="application-question"><label><div class="application-label">Portfolio URL</div>
      <input name="urls[Portfolio]" type="text"></label></li>
    <li class="application-question"><label><div class="application-label">What are your rate expectations?</div>
      <input name="cards[pay][field0]" type="text"></label></li>
    <li class="application-question"><label><div class="application-label">Will you now or in the future require sponsorship?</div>
      <input name="cards[visa][field0]" type="text"></label></li>
    <li class="application-question"><label>
      <input name="consent" type="checkbox"> I certify that the information above is true and correct</label></li>
    <li class="application-question"><label><div class="application-label">Enter the code we sent you</div>
      <input name="otp" type="text" autocomplete="one-time-code"></label></li>
  </ul>
  <div class="h-captcha"><textarea name="h-captcha-response"></textarea></div>
  <button type="submit">Submit application</button>
</form>`;

export const workdayLike = `
<div data-automation-id="applyFlowPage">
  <div data-automation-id="formField-legalNameSection_firstName">
    <label for="input-1">Given Name(s)</label>
    <input id="input-1" data-automation-id="legalNameSection_firstName" type="text" autocomplete="given-name">
  </div>
  <div data-automation-id="formField-legalNameSection_lastName">
    <label for="input-2">Family Name</label>
    <input id="input-2" type="text" autocomplete="family-name">
  </div>
  <div data-automation-id="formField-city">
    <span id="city-label">City</span>
    <input id="input-3" type="text" aria-labelledby="city-label">
  </div>
  <div data-automation-id="formField-countryDropdown">
    <label for="input-4">Country</label>
    <select id="input-4"><option>Select One</option><option>India</option><option>United States of America</option></select>
  </div>
  <div data-automation-id="formField-years">
    <label for="input-5">How many years of Python experience do you have?</label>
    <input id="input-5" type="text">
  </div>
  <div data-automation-id="formField-title">
    <input id="input-6" type="text" aria-label="Most recent job title">
  </div>
  <div data-automation-id="formField-salary">
    <label for="input-7">What is your current salary?</label>
    <input id="input-7" type="text">
  </div>
  <div data-automation-id="formField-ssn">
    <label for="input-8">Social Security Number</label>
    <input id="input-8" type="text">
  </div>
  <input id="input-9" type="text" disabled aria-label="Email">
  <label for="input-10">Card number</label>
  <input id="input-10" type="text">
  <button data-automation-id="bottom-navigation-next-button">Save and Continue</button>
</div>`;
