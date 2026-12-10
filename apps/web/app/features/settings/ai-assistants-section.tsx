import {
  useCreateMcpToken,
  useListMcpTokens,
  useRevokeMcpToken,
  type McpTokenInScopesItem,
} from "@careeros/api-client";
import { useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";

type Scope = McpTokenInScopesItem;

const SCOPES: [Scope, string][] = [
  ["jobs:read", "Search jobs and read one job"],
  ["applications:read", "See your applications and follow-ups due"],
  ["interviews:read", "See your upcoming interviews"],
  ["today:read", "See your Today list"],
];
const WORDS = new Map(SCOPES);
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

/** Tokens that let an AI assistant (Claude, ChatGPT, Cursor) read CareerOS over MCP. Read only. */
export function AiAssistantsSection() {
  const tokens = useListMcpTokens();
  const [picked, setPicked] = useState<Scope[]>(SCOPES.map(([scope]) => scope));
  const make = useCreateMcpToken({ mutation: { onSuccess: () => void tokens.refetch() } });
  const end = useRevokeMcpToken({ mutation: { onSuccess: () => void tokens.refetch() } });

  function tick(scope: Scope, on: boolean) {
    setPicked(SCOPES.map(([s]) => s).filter((s) => (s === scope ? on : picked.includes(s))));
  }

  return (
    <section aria-labelledby="mcp-heading" className="flex flex-col items-start gap-2">
      <h2 id="mcp-heading" className="text-h2 font-semibold">
        AI assistants
      </h2>
      <p className="text-muted">
        Let Claude, ChatGPT or Cursor read your CareerOS. They cannot apply, send or change
        anything.
      </p>
      {tokens.data && (
        <p>
          Address (MCP server URL): <code>{tokens.data.mcp_url}</code>
        </p>
      )}
      <p>
        How to connect: in your assistant, add a custom connector with this address, and give it a
        token from here as the Bearer token.
      </p>
      <fieldset className="flex flex-col gap-1">
        <legend className="font-medium">What the token may read</legend>
        {SCOPES.map(([scope, words]) => (
          <Checkbox
            key={scope}
            label={words}
            checked={picked.includes(scope)}
            onChange={(on) => tick(scope, on)}
          />
        ))}
      </fieldset>
      <PrimaryButton
        busy={make.isPending}
        disabled={picked.length === 0}
        onClick={() => make.mutate({ data: { scopes: picked } })}
      >
        Make a token
      </PrimaryButton>
      {make.isError && (
        <p role="alert" className="text-danger">
          Could not make a token. Try again.
        </p>
      )}
      {make.data && (
        <output className="block">
          Your new token. Copy it now: it is shown only once. <code>{make.data.token}</code>
        </output>
      )}
      {tokens.isError && <p role="alert">Your tokens could not be loaded.</p>}
      {tokens.data && tokens.data.items.length > 0 && (
        <ul className="flex flex-col gap-2">
          {tokens.data.items.map((token) => (
            <li key={token.id} className="flex flex-wrap items-center gap-2">
              <span>
                {token.scopes.map((s) => WORDS.get(s)).join(", ")}. Ends{" "}
                {day.format(new Date(token.expires_at))}.
              </span>
              <SecondaryButton
                busy={end.isPending}
                onClick={() => end.mutate({ tokenId: token.id })}
              >
                End this token
              </SecondaryButton>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
