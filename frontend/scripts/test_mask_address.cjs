#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2719: addresses in error reports, and whose remembered search texts stay.
const path = require("path");
const fs = require("fs");

let failed = 0;
const check = (name, cond) => { console.log((cond ? "  ok   " : "  FAIL ") + name); if (!cond) failed++; };
const load = (source) => import("data:text/javascript," + encodeURIComponent(source));
const src = (f) => fs.readFileSync(path.join(__dirname, "..", "src", f), "utf8");

(async () => {
  const { maskEvent, maskBreadcrumb, maskAddress } = await load(src("observability/maskAddress.js"));
  const ev = maskEvent({
    request: { url: "https://a.example/panel/invite/TOKEN", headers: { Referer: "https://a.example/panel/f/TOKEN?x=1" } },
    breadcrumbs: [{ data: { from: "/panel/f/TOKEN", to: "/panel/login" } }],
  });
  check("page address", ev.request.url === "https://a.example/panel/invite/[hidden]");
  check("referer", ev.request.headers.Referer === "https://a.example/panel/f/[hidden]?x=1");
  check("navigation breadcrumb", ev.breadcrumbs[0].data.from === "/panel/f/[hidden]" && ev.breadcrumbs[0].data.to === "/panel/login");
  check("request breadcrumb", maskBreadcrumb({ data: { url: "/api/public-form/TOKEN" } }).data.url === "/api/public-form/[hidden]");
  check("other addresses stay", maskAddress("/panel/page/abc") === "/panel/page/abc");

  const mem = new Map();
  global.localStorage = {
    getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)),
    removeItem: (k) => mem.delete(k), key: (i) => [...mem.keys()][i], get length() { return mem.size; },
  };
  const { claimSearchTexts } = await load(src("utils/storage.js"));
  claimSearchTexts("one@example.com");
  mem.set("edablo_search_1__w", "text"); mem.set("other", "kept");
  claimSearchTexts("one@example.com");
  check("the same person keeps the text", mem.has("edablo_search_1__w"));
  claimSearchTexts("two@example.com");
  check("another person does not get it", !mem.has("edablo_search_1__w") && mem.get("other") === "kept");
  const auth = src("context/AuthContext.jsx");
  check("every way of signing in goes through that check", /const setUser = useCallback\(\(u\) => \{ claimSearchTexts\(u\?\.email\); putUser\(u\); \}/.test(auth)
    && (auth.match(/putUser\(/g) || []).length === 1);
  process.exit(failed ? 1 : 0);
})();
