import { PrimaryButton } from "./button";

// Looks only: the Search button is disabled until the jobs search API exists.
export function SearchBar({ label, placeholder }: { label: string; placeholder: string }) {
  return (
    <search className="flex items-center gap-2 rounded-full border border-line bg-surface py-2 pr-2 pl-6">
      <input
        type="search"
        aria-label={label}
        placeholder={placeholder}
        className="min-w-0 flex-1 bg-transparent py-2 text-body-l placeholder:text-muted"
      />
      <PrimaryButton disabled>Search</PrimaryButton>
    </search>
  );
}
