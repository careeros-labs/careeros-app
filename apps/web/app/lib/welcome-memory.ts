// What the welcome steps remember on this device: whether they were offered (per device), and the
// answers typed so far (per tab, so a reload keeps them).
const OFFERED = "careeros.welcome-offered";
const ANSWERS = "careeros.welcome-answers";

export function wasOffered(): boolean {
  try {
    return localStorage.getItem(OFFERED) === "1";
  } catch {
    return true;
  }
}

export function markOffered() {
  try {
    localStorage.setItem(OFFERED, "1");
  } catch {
    // Storage blocked (private window): the user is simply not sent again this time.
  }
}

/** The saved answers as stored; the caller checks their shape. */
export function readWelcomeAnswers(): unknown {
  try {
    return JSON.parse(sessionStorage.getItem(ANSWERS) ?? "null");
  } catch {
    return null;
  }
}

export function rememberWelcomeAnswers(answers: unknown) {
  try {
    sessionStorage.setItem(ANSWERS, JSON.stringify(answers));
  } catch {
    // Not kept; the steps still work, a reload just starts them again.
  }
}

export function forgetWelcomeAnswers() {
  try {
    sessionStorage.removeItem(ANSWERS);
  } catch {
    // Nothing was stored.
  }
}

/** On sign-out: the next person on this device starts fresh. */
export function forgetWelcome() {
  forgetWelcomeAnswers();
  try {
    localStorage.removeItem(OFFERED);
  } catch {
    // Nothing was stored.
  }
}
