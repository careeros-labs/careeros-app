import type { MailMessageOut } from "@careeros/api-client";

/** The sender's own display name from the From line, then the address; only the address when the
 * line has no name. A name is never guessed from the address. */
export function Sender({
  mail,
  strong = false,
}: {
  mail: Pick<MailMessageOut, "from_name" | "from_address">;
  strong?: boolean;
}) {
  const name = strong ? "font-semibold text-ink" : undefined;
  if (!mail.from_name) return <bdi className={name}>{mail.from_address}</bdi>;
  return (
    <>
      <bdi className={name}>{mail.from_name}</bdi> <bdi>{`<${mail.from_address}>`}</bdi>
    </>
  );
}
