// web/site.js's OWBDevice: one account's reading never shows to, or is sent
// for, another that signs in on the same browser. Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import vm from "node:vm";

const ROOT = new URL("../../", import.meta.url).pathname;
const source = readFileSync(join(ROOT, "web/site.js"), "utf-8");
const part = source.slice(source.indexOf("window.OWBDevice"), source.indexOf("// The header's account menu"));

function storage(limit = Infinity) {
  const s = Object.create({
    getItem(k) { return Object.hasOwn(this, k) ? this[k] : null; },
    removeItem(k) { delete this[k]; },
    setItem(k, v) {
      const size = Object.keys(this).reduce((n, x) => n + (x === k ? 0 : this[x].length), 0) + String(v).length;
      if (size > limit) throw new Error("QuotaExceededError");
      this[k] = String(v);
    },
  });
  return s;
}

function browser({ synced = true, limit } = {}) {
  const local = storage(limit), session = storage(), calls = [];
  const window = { addEventListener() {}, OWBSync: () => Promise.resolve(synced) };
  const context = vm.createContext({ window, localStorage: local, sessionStorage: session, setTimeout: () => 0,
    location: { reload() {} }, document: { querySelector: () => ({ content: "https://api" }) },
    fetch: (url, o) => { calls.push([url, o.headers.Authorization]); return Promise.resolve({}); } });
  vm.runInContext(part, context, { filename: "web/site.js" });
  const b = {
    device: window.OWBDevice, local, session, calls,
    put: (k, v) => local.setItem(k, JSON.stringify(v)),
    get: (k) => JSON.parse(local.getItem(k)),
    signIn(email, token = email) { b.put("owb.account", { token, user: { email } }); return window.OWBDevice.claim(); },
  };
  return b;
}
const NOTE = { "JHN.3.16-17": { n: "private", at: 5 } };

test("what was kept while signed out joins the account that signs in", () => {
  const b = browser();
  b.put("owb.notes", NOTE);
  assert.ok(b.signIn("a@example.org"));
  assert.deepEqual(b.get("owb.notes"), NOTE);
});

test("signing out clears what the account has and keeps the rest for it alone", async () => {
  const b = browser();
  b.signIn("a@example.org");
  b.put("owb.notes", NOTE);
  b.put("owb.done", { JHN: [1, 3] });
  b.put("owb.settings", { level: "L", at: 9 });
  assert.equal(await b.device.signOut(), true);
  assert.deepEqual(b.calls, [["https://api/api/auth/sign-out", "Bearer a@example.org"]]);
  for (const key of ["owb.account", "owb.owner", "owb.notes", "owb.done"]) assert.equal(b.local.getItem(key), null, key);
  assert.ok(!b.local.getItem("owb.kept").includes("private"));
  // The look of the page stays, but is no longer this account's change to send.
  assert.deepEqual(b.get("owb.settings"), { level: "L" });

  b.signIn("b@example.org");
  assert.equal(b.local.getItem("owb.done"), null);
  b.put("owb.done", { GEN: [1] });
  await b.device.signOut();
  b.signIn("a@example.org", "a new token");
  assert.deepEqual(b.get("owb.done"), { JHN: [1, 3] });
  assert.deepEqual(Object.keys(b.get("owb.kept")), ["b@example.org"]);
});

test("what could not be sent is put aside, not lost", async () => {
  const b = browser({ synced: false });
  b.signIn("a@example.org");
  b.put("owb.notes", NOTE);
  assert.equal(await b.device.signOut(), false);
  assert.equal(b.local.getItem("owb.notes"), null);
  b.signIn("b@example.org");
  assert.equal(b.local.getItem("owb.notes"), null);
  await b.device.signOut();
  b.signIn("a@example.org");
  assert.deepEqual(b.get("owb.notes"), NOTE);
});

test("a sign-in that ended by itself still doesn't mix two accounts", () => {
  const b = browser();
  b.signIn("a@example.org");
  b.put("owb.notes", NOTE);
  b.local.removeItem("owb.account");   // the token expired
  b.signIn("b@example.org");
  assert.equal(b.local.getItem("owb.notes"), null);
});

test("the same account under a new address or a new token keeps its reading", () => {
  const b = browser();
  b.signIn("a@example.org", "t1");
  b.put("owb.notes", NOTE);
  assert.ok(b.signIn("new@example.org", "t1"));
  assert.ok(b.signIn("new@example.org", "t2"));
  assert.deepEqual(b.get("owb.notes"), NOTE);
});

test("brought back, the later change to each verse and plan wins", async () => {
  const b = browser({ synced: false });
  b.signIn("a@example.org");
  b.put("owb.marks", { x: { h: "yellow", at: 1 }, y: { b: true, at: 9 } });
  b.put("owb.plans", { active: "p", at: 1, plans: { p: { done: [1], at: 1 } } });
  await b.device.signOut();
  b.put("owb.marks", { x: { h: "green", at: 2 }, y: { at: 3 } });
  b.put("owb.plans", { active: "q", at: 2, plans: { q: { done: [2], at: 2 } } });
  b.signIn("a@example.org");
  assert.deepEqual(b.get("owb.marks"), { x: { h: "green", at: 2 }, y: { b: true, at: 9 } });
  assert.deepEqual(b.get("owb.plans"), { active: "q", at: 2, plans: { p: { done: [1], at: 1 }, q: { done: [2], at: 2 } } });
});

test("no room to put it aside: nothing is lost and nothing may be sent", () => {
  const b = browser({ limit: 720 });
  b.signIn("a@example.org");
  b.put("owb.notes", { x: { n: "z".repeat(600), at: 1 } });
  assert.equal(b.signIn("b@example.org"), false);
  assert.ok(b.local.getItem("owb.notes").includes("zzz"));
  assert.equal(b.get("owb.owner").email, "a@example.org");
});

test("deleting an account and clearing the device", async () => {
  const b = browser();
  b.signIn("b@example.org");
  b.put("owb.done", { GEN: [1] });
  await b.device.signOut();
  b.signIn("a@example.org");
  b.put("owb.notes", NOTE);
  b.device.drop();
  assert.equal(b.local.getItem("owb.notes"), null);
  assert.deepEqual(Object.keys(b.get("owb.kept")), ["b@example.org"]);
  b.local.setItem("owb-theme", "dark");
  b.local.setItem("other", "1");
  await b.device.forgetAll();
  assert.deepEqual(Object.keys(b.local), ["other"]);
});
