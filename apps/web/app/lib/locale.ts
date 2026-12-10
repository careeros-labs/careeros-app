/**
 * The signed-in person's locale (CO-FND-13): how numbers and money are written for them, such as
 * en-IN for "12,34,567". RequireSignIn sets it from /me; until then, and for a tag the browser
 * cannot read, it is en-US.
 */
let current = "en-US";

export function setLocale(tag: string): void {
  try {
    [current = "en-US"] = Intl.getCanonicalLocales(tag);
  } catch {
    current = "en-US";
  }
}

export function locale(): string {
  return current;
}
