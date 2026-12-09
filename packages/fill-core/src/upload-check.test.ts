// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { uploadShowsFile } from "./index";

function fileInput(html: string) {
  document.body.innerHTML = html;
  const input = document.querySelector<HTMLInputElement>("input[type=file]");
  if (!input) throw new Error("no file input");
  return input;
}

describe("uploadShowsFile (CO-APP-02 upload check)", () => {
  it("is true when the page shows the file name next to the upload field", () => {
    const input = fileInput(`<div class="field"><label>Resume</label>
      <input type="file"><span class="filename">Ravi-Kumar-Resume.pdf</span></div>`);
    expect(uploadShowsFile(input, "Ravi-Kumar-Resume.pdf")).toBe(true);
  });

  it("is false when the page shows nothing or another file", () => {
    const empty = fileInput(`<div class="field"><label>Resume</label><input type="file"></div>`);
    expect(uploadShowsFile(empty, "Ravi-Kumar-Resume.pdf")).toBe(false);
    const other = fileInput(`<div><input type="file"><span>Old-Resume.pdf</span></div>`);
    expect(uploadShowsFile(other, "Ravi-Kumar-Resume.pdf")).toBe(false);
  });

  it("does not count the same name shown far away on the page", () => {
    const input = fileInput(`<p>Last time you sent Ravi-Kumar-Resume.pdf</p>
      <form><fieldset><div><span><input type="file"></span></div></fieldset></form>`);
    expect(uploadShowsFile(input, "Ravi-Kumar-Resume.pdf")).toBe(false);
  });

  it("ignores an empty file name", () => {
    const input = fileInput(`<div><input type="file"><span>file.pdf</span></div>`);
    expect(uploadShowsFile(input, "")).toBe(false);
  });
});
