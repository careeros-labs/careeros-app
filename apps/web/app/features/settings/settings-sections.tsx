import { type Theme, setTheme, useTheme } from "../../lib/theme";

const THEMES: [Theme, string][] = [
  ["system", "System"],
  ["light", "Light"],
  ["dark", "Dark"],
];

export function AppearanceSection() {
  const theme = useTheme();
  return (
    <section aria-labelledby="appearance-heading" className="flex flex-col gap-2">
      <h2 id="appearance-heading" className="text-h2 font-semibold">
        Appearance
      </h2>
      <p className="text-muted">Colours on this device. System follows your computer.</p>
      <fieldset aria-labelledby="appearance-heading" className="flex flex-wrap gap-x-5 gap-y-2">
        {THEMES.map(([value, label]) => (
          <label key={value} className="inline-flex min-h-6 items-center gap-2">
            <input
              type="radio"
              name="theme"
              checked={theme === value}
              onChange={() => setTheme(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
    </section>
  );
}

const COMING: [title: string, words: string][] = [
  [
    "Notifications",
    "Coming soon: choose which updates reach you, by email or on your phone, and when.",
  ],
  [
    "Connected email",
    "Coming soon: connect Gmail or Outlook so replies from employers and vendors show up here.",
  ],
  [
    "Autopilot",
    "Coming soon: decide what CareerOS may do for you on its own, and what always waits for you.",
  ],
];

export function ComingSoonSections() {
  return COMING.map(([title, words]) => (
    <section key={title} aria-label={title} className="flex flex-col gap-1">
      <h2 className="text-h2 font-semibold">{title}</h2>
      <p className="text-muted">{words}</p>
    </section>
  ));
}
