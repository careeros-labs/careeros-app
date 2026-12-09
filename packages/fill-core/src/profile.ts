// What the filler knows about the user: a plain copy, never the legal answer bank.
export type ProfileSnapshot = {
  firstName?: string;
  lastName?: string;
  email?: string;
  phone?: string;
  city?: string;
  state?: string;
  country?: string;
  linkedin?: string;
  github?: string;
  website?: string;
  yearsOfExperience?: number;
  currentTitle?: string;
  currentCompany?: string;
  payExpectation?: string;
  /** File name of the resume to attach. */
  resume?: string;
  coverLetter?: string;
};

export type ProfileKey = keyof ProfileSnapshot | "fullName";

export function profileValue(profile: ProfileSnapshot, key: ProfileKey): string | null {
  if (key === "fullName") {
    return [profile.firstName, profile.lastName].filter(Boolean).join(" ") || null;
  }
  const value = profile[key];
  return value === undefined || value === "" ? null : String(value);
}
