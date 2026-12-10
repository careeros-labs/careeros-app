import { type ReactNode, useId } from "react";
import { createPortal } from "react-dom";

import { GLOSSARY, type GlossaryWord } from "../lib/glossary";

/**
 * A special word with a dotted underline; a click, tap or Enter shows what it means. The browser's popover
 * closes it on Esc or a click outside. The meaning lives at the end of <body>, so it never becomes part of a
 * heading's or a fact's text, and it never takes the heading's bold.
 */
export function Term({ word, children }: { word: GlossaryWord; children?: ReactNode }) {
  const id = useId();
  const { meaning, example } = GLOSSARY[word];
  return (
    <>
      <button
        type="button"
        popoverTarget={id}
        className="cursor-help underline decoration-dotted underline-offset-4"
      >
        {children ?? word}
      </button>
      {createPortal(
        <span
          id={id}
          popover="auto"
          className="term-pop max-w-xs rounded-2xl border border-line bg-surface p-3 text-small text-ink shadow-lg"
        >
          <b>{word}</b>: {meaning} <i>Example: {example}</i>
        </span>,
        document.body,
      )}
    </>
  );
}
