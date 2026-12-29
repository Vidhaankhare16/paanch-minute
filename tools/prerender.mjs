// Puts the English words of web/strings.js into web/index.html, so that the page says what it is before any script runs:
// for slow phones, link previews, search engines and AI readers. The app paints over them when it starts.
//   node tools/prerender.mjs           rewrite the page
//   node tools/prerender.mjs --check   fail if the page and the words have drifted apart
import { readFileSync, writeFileSync } from "node:fs";
import { STRINGS } from "../web/strings.js";
import { EXERCISES, GROUPS, SOURCES } from "../web/exercises.js";

const file = new URL("../web/index.html", import.meta.url), t = STRINGS.en, moves = EXERCISES.en;
const safe = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const before = readFileSync(file, "utf8").replace(/\r\n/g, "\n");
let page = before;

// Every element that names its words with data-t.
page = page.replace(/(<(\w+)\b[^>]*\bdata-t="(\w+)"[^>]*>)[^<]*(<\/\2>)/g, (whole, open, _tag, key, close) => {
  if (typeof t[key] !== "string") throw new Error(`No words for ${key}`);
  return open + safe(t[key]) + close;
});
// The parts the app builds itself.
const fill = (id, html) => {
  const at = new RegExp(`(<(\\w+)\\b[^>]*\\bid="${id}"[^>]*>)[\\s\\S]*?(</\\2>)`);
  if (!at.test(page)) throw new Error(`No #${id}`);
  page = page.replace(at, (whole, open, _tag, close) => open + html + close);
};
const first = GROUPS[0][1][0];
fill("how-list", t.how.map(([title, text]) => `<div><dt>${safe(title)}</dt><dd>${safe(text)}</dd></div>`).join(""));
fill("preview-name", safe(moves[first].name));
fill("preview-dose", safe(moves[first].dose));
fill("preview-why", safe(moves[first].why));
fill("mem-text", safe(t.memEmpty));
fill("keep-text", safe(t.keepEmpty));
fill("past-summary", safe(t.pastEmpty));
fill("all-moves", GROUPS.flatMap(([, ids]) => ids).map((id) =>
  `<li><b>${safe(moves[id].name)}</b>, ${safe(moves[id].dose)}. ${safe(moves[id].why)} <a href="${safe(SOURCES[id].url)}">${safe(SOURCES[id].who)}</a></li>`).join(""));

if (process.argv.includes("--check")) {
  if (page !== before) { console.error("web/index.html is out of date. Run: node tools/prerender.mjs"); process.exit(1); }
  console.log("The page and its words match.");
} else { writeFileSync(file, page); console.log(`Wrote ${page.length} characters.`); }
