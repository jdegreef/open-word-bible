// web/site.js's OWBTakeRoot: links that open Take Root's add-a-verse form
// with the verse filled in (take-root's /memorize?translation=&book=&chapter=&verse=).
// Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import vm from "node:vm";

const ROOT = new URL("../../", import.meta.url).pathname;
const source = readFileSync(join(ROOT, "web/site.js"), "utf-8");
const part = source.slice(source.indexOf("window.OWBTakeRoot"), source.indexOf("// Sync for a signed-in reader"));

function load(meta) {
  const context = vm.createContext({ window: {}, URLSearchParams, document: { querySelector: () => meta } });
  vm.runInContext(part, context, { filename: "web/site.js" });
  return context.window.OWBTakeRoot;
}

test("a verse opens Take Root's form, in our translation where Take Root has the language", () => {
  const T = load({ content: "https://takeroot.bible", getAttribute: () => "en es ja" });
  assert.equal(T.url("JHN.3.16", "en"), "https://takeroot.bible/memorize?translation=owb-en&book=JHN&chapter=3&verse=16");
  assert.equal(T.url("1JN.1.9", "ja"), "https://takeroot.bible/memorize?translation=owb-ja&book=1JN&chapter=1&verse=9");
  // A language Take Root does not carry leaves the translation to it.
  assert.equal(T.url("GAL.6.14", "ar"), "https://takeroot.bible/memorize?book=GAL&chapter=6&verse=14");
  // A range: its first verse.
  assert.equal(T.url("GAL.6.14-16", "es"), "https://takeroot.bible/memorize?translation=owb-es&book=GAL&chapter=6&verse=14");
  assert.equal(T.url("Galatians 6:14", "en"), "");
});

test("no address, no link", () => {
  const T = load(null);
  assert.equal(T.base(), "");
  assert.equal(T.url("JHN.3.16", "en"), "");
});
