// web/memorize.js's page-free part, OWBMemoryCore: the review schedule word
// review uses, and verse ids.
// Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import vm from "node:vm";

const ROOT = new URL("../../", import.meta.url).pathname;
// A browser script: OWBMemoryCore is a global; the page part needs a page.
const context = vm.createContext({});
vm.runInContext(readFileSync(join(ROOT, "web/memorize.js"), "utf-8"), context, { filename: "web/memorize.js" });
const C = context.OWBMemoryCore;
const plain = (x) => JSON.parse(JSON.stringify(x));

test("the review schedule spaces out what is known and brings back what is missed", () => {
  const now = Date.UTC(2026, 10, 14, 12);
  let e = { add: now, at: now };
  e = C.review(e, 2, now);
  assert.equal(e.iv, 2);
  assert.equal(e.n, 1);
  assert.ok(e.due > now + C.DAY && e.due <= now + 3 * C.DAY);
  const ivs = [];
  for (let i = 0; i < 4; i++) { e = C.review(e, 2, now); ivs.push(e.iv); }
  assert.deepEqual(ivs, [4, 9, 20, 44]);
  assert.equal(C.review(e, 1, now).iv, 53);
  assert.equal(C.review(e, 0, now).iv, 1);
});

test("verse ids", () => {
  assert.deepEqual(plain(C.parse("GAL.6.14")), { book: "GAL", chapter: 6, from: 14, to: 14 });
  assert.deepEqual(plain(C.parse("1JN.1.9-10")), { book: "1JN", chapter: 1, from: 9, to: 10 });
  assert.equal(C.parse("GAL.6.16-14"), null);
  assert.equal(C.parse("Galatians 6:14"), null);
});
