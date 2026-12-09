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

/** Plain names for each profile field, for settings and the copy panel. */
export const PROFILE_LABELS: Record<ProfileKey, string> = {
  fullName: "Full name",
  firstName: "First name",
  lastName: "Last name",
  email: "Email",
  phone: "Phone",
  city: "City",
  state: "State",
  country: "Country",
  linkedin: "LinkedIn",
  github: "GitHub",
  website: "Website",
  yearsOfExperience: "Years of experience",
  currentTitle: "Current title",
  currentCompany: "Current company",
  payExpectation: "Pay expectation",
  resume: "Resume file",
  coverLetter: "Cover letter",
};

export function isProfileKey(key: string): key is ProfileKey {
  return Object.hasOwn(PROFILE_LABELS, key);
}
