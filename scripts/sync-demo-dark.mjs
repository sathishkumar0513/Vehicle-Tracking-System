// Copy the dark mode rules from frontend/src/index.css into both demo HTML files.
// Run from anywhere: node scripts/sync-demo-dark.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const cssPath = resolve(root, "frontend/src/index.css");
const targets = [
  resolve(root, "Sajo VTS demo.html"),
  resolve(root, "..", "Sajo VTS demo.html"),
];

const RULES_START = "/* Dark mode: remap";
const STYLE_START = '<style id="demo-dark">';
const DEMO_ONLY_START = "/* Demo mobile widgets and theme button */";

const css = readFileSync(cssPath, "utf8").replace(/\r\n/g, "\n");
const rulesStart = css.indexOf(RULES_START);
if (rulesStart === -1) {
  throw new Error(`Marker "${RULES_START}" not found in ${cssPath}`);
}
const rules = css.slice(rulesStart).trimEnd();

let changed = 0;
for (const file of targets) {
  const html = readFileSync(file, "utf8");
  const eol = html.includes("\r\n") ? "\r\n" : "\n";

  const styleStart = html.indexOf(STYLE_START);
  if (styleStart === -1) {
    throw new Error(`"${STYLE_START}" not found in ${file}`);
  }
  const demoOnlyStart = html.indexOf(DEMO_ONLY_START, styleStart);
  if (demoOnlyStart === -1) {
    throw new Error(`"${DEMO_ONLY_START}" not found in ${file}`);
  }

  const before = html.slice(0, styleStart + STYLE_START.length);
  const after = html.slice(demoOnlyStart);
  const next = before + eol + rules.replace(/\n/g, eol) + eol + after;

  if (next === html) {
    console.log(`up to date: ${file}`);
  } else {
    writeFileSync(file, next, "utf8");
    changed += 1;
    console.log(`updated:    ${file}`);
  }
}

console.log(`Done. ${changed} file(s) updated.`);
