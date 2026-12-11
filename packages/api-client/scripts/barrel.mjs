// Writes src/generated/index.ts: one export per file, a blank line between them.
// Two PRs that add different files then touch different lines, so git merges them without a conflict.
import { readdirSync, writeFileSync } from "node:fs";

const gen = new URL("../src/generated/", import.meta.url);
const files = [];
for (const dir of ["api", "model"]) {
  for (const entry of readdirSync(new URL(`${dir}/`, gen), { recursive: true })) {
    if (entry.endsWith(".ts")) files.push(`${dir}/${entry.slice(0, -3)}`);
  }
}
files.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)); // plain code-point order, same on every machine
const head = "// Written by scripts/barrel.mjs (make gen). Do not edit by hand.\n";
writeFileSync(new URL("index.ts", gen), head + files.map((f) => `\nexport * from "./${f}";\n`).join(""));
