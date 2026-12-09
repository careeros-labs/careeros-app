/**
 * After a resume upload: true when the page shows the file name next to the file input (in its
 * parent or grandparent), the way ATS pages confirm an attached file.
 */
export function uploadShowsFile(input: HTMLInputElement, fileName: string): boolean {
  if (!fileName) return false;
  let node = input.parentElement;
  for (let level = 0; node && level < 2; level++, node = node.parentElement) {
    if ((node.textContent ?? "").includes(fileName)) return true;
  }
  return false;
}
