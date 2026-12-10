import { useDebouncedText } from "../lib/use-debounced-text";
import { PrimaryButton } from "./button";

type SearchBarProps = {
  label: string;
  placeholder: string;
  value: string;
  onSearch: (text: string) => void;
};

// Searches when typing pauses, on Enter and on the Search button.
export function SearchBar({ label, placeholder, value, onSearch }: SearchBarProps) {
  const { text, type, commitNow } = useDebouncedText(value, onSearch);
  return (
    <search>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          commitNow();
        }}
        className="flex items-center gap-2 rounded-full border border-line bg-surface py-1 pr-1 pl-6 lg:py-1 lg:pr-1"
      >
        <input
          type="search"
          aria-label={label}
          placeholder={placeholder}
          value={text}
          onChange={(event) => type(event.target.value)}
          className="min-h-11 min-w-0 flex-1 bg-transparent py-1 text-body-l placeholder:text-muted lg:py-1"
        />
        <PrimaryButton type="submit">Search</PrimaryButton>
      </form>
    </search>
  );
}
