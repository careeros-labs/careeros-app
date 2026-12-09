import { getExportApplicationsUrl } from "@careeros/api-client";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { rateExample } from "../../lib/rate-example";
import { setLetterKeys, useLetterKeys } from "../../lib/letter-keys";
import { readGap, resetGap, saveGap, useGap } from "../../lib/rate-gap";
import { DEFAULT_GAP } from "../../lib/rates";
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

export function KeyboardSection() {
  const on = useLetterKeys();
  return (
    <section aria-labelledby="keyboard-heading" className="flex flex-col gap-2">
      <h2 id="keyboard-heading" className="text-h2 font-semibold">
        Keyboard
      </h2>
      <p className="text-muted">
        J / K, O, S, A, E and G then a letter, on this device. ⌘K and ⌘B always work.
      </p>
      <label className="inline-flex min-h-6 items-center gap-2">
        {/* A checkbox with role="switch" already tells its state through `checked`; the lint rule
            asks for aria-checked only because it does not know that native case. */}
        {/* oxlint-disable jsx-a11y/role-has-required-aria-props */}
        <input
          type="checkbox"
          role="switch"
          checked={on}
          onChange={(event) => setLetterKeys(event.target.checked)}
        />
        {/* oxlint-enable jsx-a11y/role-has-required-aria-props */}
        Single-letter keyboard shortcuts
        <span aria-hidden="true" className="font-medium">
          {on ? "On" : "Off"}
        </span>
      </label>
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

export function PayEstimatesSection() {
  const gap = useGap();
  const [texts, setTexts] = useState({ min: String(gap.min), max: String(gap.max) });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const errorId = useId();

  function save() {
    const result = readGap(texts.min, texts.max);
    if ("error" in result) {
      setError(result.error);
      setMessage("");
      return;
    }
    saveGap(result.gap);
    setError("");
    setMessage(`Saved. Example: ${rateExample(result.gap)}.`);
  }

  function reset() {
    resetGap();
    setTexts({ min: String(DEFAULT_GAP.min), max: String(DEFAULT_GAP.max) });
    setError("");
    setMessage(
      `Back to ${DEFAULT_GAP.min}–${DEFAULT_GAP.max}%. Example: ${rateExample(DEFAULT_GAP)}.`,
    );
  }

  const field = (key: "min" | "max", label: string) => (
    <label className="inline-flex items-center gap-2">
      {label}
      <input
        type="text"
        inputMode="numeric"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        value={texts[key]}
        onChange={(event) => setTexts({ ...texts, [key]: event.target.value })}
        className="min-h-9 w-16 rounded-full border border-line-strong bg-surface px-3"
      />
    </label>
  );

  return (
    <section aria-labelledby="pay-heading" className="flex flex-col items-start gap-2">
      <h2 id="pay-heading" className="text-h2 font-semibold">
        Pay estimates
      </h2>
      <p className="text-muted">
        On contract jobs we guess the W2 pay from C2C or 1099 pay (and the other way), taking C2C
        pay to be this many percent above W2 pay. It is a rule of thumb on this device, not tax
        advice.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        {field("min", "Lowest %")}
        {field("max", "Highest %")}
        <SecondaryButton onClick={save}>Save range</SecondaryButton>
        <SecondaryButton onClick={reset}>Reset</SecondaryButton>
      </div>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
      <output>{message}</output>
    </section>
  );
}

// A plain link, not the API client: the client reads answers as JSON, and this answer is a file.
export function ExportSection() {
  return (
    <section aria-labelledby="export-heading" className="flex flex-col items-start gap-2">
      <h2 id="export-heading" className="text-h2 font-semibold">
        Export
      </h2>
      <p className="text-muted">
        A CSV file with all your applications. It opens in Excel, Numbers or Google Sheets.
      </p>
      <a
        href={getExportApplicationsUrl()}
        download
        className="min-h-6 font-medium text-primary underline"
      >
        Download my applications (CSV)
      </a>
    </section>
  );
}
