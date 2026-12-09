import {
  isProfileKey,
  PROFILE_LABELS,
  profileValue,
  type ProfileSnapshot,
} from "@careeros/fill-core";

/** The profile values with a Copy button each, for forms the extension cannot fill. */
export function copyList(doc: Document, profile: ProfileSnapshot): HTMLElement {
  const list = doc.createElement("ul");
  for (const key of Object.keys(PROFILE_LABELS).filter(isProfileKey)) {
    // The resume is a file to attach, not text to paste.
    const value = key === "resume" ? null : profileValue(profile, key);
    if (value === null) continue;
    const name = PROFILE_LABELS[key];
    const row = doc.createElement("li");
    const button = doc.createElement("button");
    button.type = "button";
    button.textContent = "Copy";
    button.setAttribute("aria-label", `Copy ${name}`);
    button.addEventListener("click", () => {
      doc.defaultView?.navigator.clipboard.writeText(value).then(
        () => (button.textContent = "Copied"),
        () => (button.textContent = "Copy failed"),
      );
    });
    row.append(`${name}: ${value} `, button);
    list.append(row);
  }
  return list;
}
