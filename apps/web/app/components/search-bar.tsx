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
        className="flex items-center gap-2 rounded-full border border-line bg-surface py-2 pr-2 pl-6"
      >
        <input
          type="search"
          aria-label={label}
          placeholder={placeholder}
          value={text}
          onChange={(event) => type(event.target.value)}
          className="min-w-0 flex-1 bg-transparent py-2 text-body-l placeholder:text-muted"
        />
        <PrimaryButton type="submit">Search</PrimaryButton>
      </form>
    </search>
  );
}
