#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: the button "run it on your own server without a terminal" and its chapters exist
and are SWITCHED OFF.

  1. off: the landing page shows no provider, the manual and the self-hosted guide do not
     mention the chapters, and the drafts are outside everything that is built or published;
  2. the links: the provider's own address with the address of our compose file and
     NOTHING else (no referral code, no tracking), over https;
  3. switched on (rendered here, not written): the sentence about the price, one button per
     provider, the link to the chapter;
  4. the drafts say what the page says, promise no price and name only the listed providers.

To switch on: help/drafts/README.md. Then this test changes with it: OFF becomes False and
the chapters are looked for in docs/manual/en.

The public tree has no help/ (the drafts never leave our repository): there the checks of
the drafts are left out, and it says so. A tree WITH help/ and without the drafts fails.
"""
import importlib.util
import os
import re
import sys
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OFF = True
PRICE = "edablo is free. You pay only for the server, directly to the provider."
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


spec = importlib.util.spec_from_file_location("site_build", os.path.join(ROOT, "site", "build.py"))
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)
page = read("site", "index.html")
names = [n for n, _, _ in site.EASY_PROVIDERS]

# ── 1: off ───────────────────────────────────────────────────────────────────
check("the switch is off", site.EASY is False and OFF)
block = re.search(r"<!-- easy:start -->(.*?)<!-- easy:end -->", page, re.S)
check("the landing page has the place for the block, and it is empty", bool(block) and block.group(1).strip() == "",
      block and block.group(1)[:200])
check("the landing page names no provider and no compose address",
      not any(n.lower() in page.lower() for n in names) and "compose_url" not in page and "selfhosted/easy" not in page)
check("the page is what the build writes with the switch off", site.easy_section() in page)
manual = os.path.join(ROOT, "docs", "manual", "en")
check("the chapters are not in the manual", not os.path.exists(os.path.join(manual, "own-server.md"))
      and not os.path.exists(os.path.join(manual, "administration", "own-server-n8n.md")))
for where in (("docs", "manual", "en", "README.md"), ("selfhosted", "README.md"), ("docs_site", "descriptions.json")):
    text = read(*where)
    check(f"{'/'.join(where)} does not mention them", "own-server" not in text and "compose_url" not in text
          and not any(n.lower() in text.lower() for n in names))
drafts = os.path.join(ROOT, "help", "drafts")
HAVE_HELP = os.path.isdir(os.path.join(ROOT, "help"))
if not HAVE_HELP:
    print("skip  the drafts: this tree has no help/ (the public one)")
check("the drafts exist, or this tree has no help/ at all", not HAVE_HELP or all(os.path.exists(os.path.join(drafts, f))
                              for f in ("README.md", "own-server.md", "own-server-n8n.md", "readme-button.md")))
check("help/ is not in the image", not re.search(r"^!help\b", read(".dockerignore"), re.M)
      and not re.search(r"^COPY help\b", read("Dockerfile"), re.M))

# ── 2: the links ─────────────────────────────────────────────────────────────
for address in (site.EASY_COMPOSE, site.EASY_TRAEFIK):
    name = address.removeprefix("https://edablo.com/")
    check(f"{name} is at our own address, and is a file of this repository",
          address.startswith("https://edablo.com/easy/") and os.path.exists(os.path.join(ROOT, "selfhosted", name)))
    refresh = os.path.join(ROOT, "backend", "scripts", "edablo-web-refresh")      # not in the public tree
    check("... and the website's script serves it", not os.path.exists(refresh)
          or f'"{name}": "selfhosted/{name}"' in read("backend", "scripts", "edablo-web-refresh"))
for name, url, note in site.easy_links():
    u = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
    check(f"{name}: https, and the only parameter is the address of our file",
          u.scheme == "https" and q == [("compose_url", site.EASY_TRAEFIK)] and not u.fragment, url)
    check(f"{name}: no referral, affiliate or tracking word in the link",
          not re.search(r"ref|aff|utm|coupon|partner|promo|campaign|click", url.replace(site.EASY_TRAEFIK, ""), re.I), url)
    check(f"{name}: the note promises no price", not re.search(r"[$€£]|\d+\s*(usd|eur|pln|/mo)|per month|free", note, re.I), note)
check("one provider today", names == ["Hostinger"], names)

# ── 3: switched on ───────────────────────────────────────────────────────────
on = site.easy_section(on=True)
check("on: the sentence about the price, word for word", PRICE in on)
check("on: one button per provider", on.count('class="btn btn-primary"') == len(names) and all(n in on for n in names))
check("on: no price", not re.search(r"[$€£]\s*\d|\d+\s*(usd|eur|pln)|per month|/mo\b", on, re.I))
check("on: the chapter is linked", f'data-doc="{site.EASY_CHAPTER}"' in on and site.EASY_CHAPTER == "docs/manual/en/own-server.md")
check("on: the address of the file stands there to copy, once, with its button's label",
      re.findall(r'<span data-copy="Copy the address">(.*?)</span>', on) == [site.EASY_TRAEFIK])
BY_HAND = ("Docker Manager", "Compose", "Compose from URL", "edablo", "Deploy")       # the clicks at Hostinger
at = [on.find(f"<b>{w}</b>") for w in BY_HAND]
check("on: the way without the button, click by click, in this order", -1 not in at and at == sorted(at), at)
check("on: one warning of the browser is announced before the clicks", 0 < on.find("One warning from your browser") < at[0])
check("on: it promises no pictures (the chapter has none)", "picture" not in on)
copy = read("site", "copy.js")
check("on: the script makes a button for every text to copy", "querySelectorAll('[data-copy]')" in copy)
was, site.EASY = site.EASY, True
whole = site.render()[0]
site.EASY = False
unswitched = site.render()[0]
site.EASY = was
check("the whole page, on: the block is in it once, above the install command, which keeps its own button",
      whole.count("<!-- easy:start -->") == 1 and whole.index(site.EASY_TRAEFIK) < whole.index("<span data-copy>curl -fsSL"))
check("the whole page: on and off differ in the block and nowhere else",
      re.sub(r"<!-- easy:start.*?<!-- easy:end -->", "", whole, flags=re.S)
      == re.sub(r"<!-- easy:start.*?<!-- easy:end -->", "", unswitched, flags=re.S))
check("the whole page, off: the file in site/", unswitched == page)
check("on: it starts and ends with the markers (the build can write it again)",
      on.startswith("<!-- easy:start -->") and on.endswith("<!-- easy:end -->"))

# ── 4: the drafts ────────────────────────────────────────────────────────────
if HAVE_HELP:
    chapter, n8n, button = (read("help", "drafts", f) for f in ("own-server.md", "own-server-n8n.md", "readme-button.md"))
    check("the chapter and the README section carry the sentence about the price", PRICE in chapter and PRICE in button)
    for label, text in (("chapter", chapter), ("n8n chapter", n8n), ("README section", button)):
        check(f"the {label} promises no price", not re.search(r"[$€£]\s*\d|\d+\s*(usd|eur|pln)|per month|/mo\b", text, re.I))
        check(f"the {label} carries no referral code", not re.search(r"[?&](ref|aff|utm_\w+|coupon|partner)=", text, re.I))
    known = {"hostinger"}
    others = re.findall(r"\b(hetzner|digitalocean|ovh|contabo|linode|vultr|scaleway|netcup|ionos|aws|azure)\b",
                        (chapter + n8n + button).lower())
    check("only providers whose path we tried are named", not others and {n.lower() for n in names} <= known, others)
    check("the README section's link is the build's", site.easy_links()[0][1] in button)
    check("the chapter gives the compose address for any other provider", site.EASY_COMPOSE in chapter and site.EASY_TRAEFIK in chapter
          and "raw.githubusercontent.com" not in chapter + button)
    # What the first customer at a provider stumbled over.
    check("the chapter says: Exited is normal, the code comes at the end, Not secure goes with a browser restart",
          "**Exited**" in chapter and "it appears when the preparation ends" in chapter and '"Not secure"' in chapter)
    # P1, P9: the button may bring nothing along, and the warning must be known before the first click.
    step1 = chapter[chapter.index("## 1."):chapter.index("## 2.")]
    at = [step1.find(w) for w in ("**One warning from your browser", "**Docker Manager**", "**Compose**", "**Compose from URL**",
                                  site.EASY_TRAEFIK, "`edablo`", "**Deploy**", "**Docker and Traefik**. This erases")]
    check("the chapter leads on without the button: the warning, the clicks, the address, the system, in this order",
          -1 not in at and at == sorted(at), at)
    # F8: the browser's warning. The reader must know it before the click, and when to stop.
    step2 = chapter[chapter.index("## 2."):chapter.index("## 3.")]
    check("the chapter announces the warning before the button is pressed, and says when to stop",
          0 < step2.index("your browser will show a warning") < step2.index("Then press **Open**")
          and "When to stop" in step2)
    check("... one row per browser", all(f"| {b} |" in step2 for b in
          ("Chrome", "Edge", "Firefox", "Safari on a Mac", "Safari on an iPhone")))
    script = read("backend", "setup_page", "app.js")
    check("... the page's own words fit browsers without an Advanced button too",
          '"Advanced"' in script and '"Show Details"' in script and "Open the page again" in script
          and "Open the page again" in chapter and "Yes, use this address" in chapter)
    check("the product is edablo, in lowercase, in every draft",
          not re.search(r"\bedablo\b|\bEDABLO\b|\bEDABLO\b(?!_)|\bEdablo\b", chapter + n8n + button))
    check("the n8n chapter says n8n is not part of the package, recommends 8 GB, and names the two variables",
          "not part of edablo's package" in n8n and "8 GB" in n8n and "N8N_WEBHOOK_HOSTS" in n8n and "N8N_WEBHOOK_SECRET" in n8n)
    compose = read("selfhosted", "easy", "docker-compose.yml")
    for var in ("EDABLO_ADDRESS", "EDABLO_HTTP_PORT", "EDABLO_TLS", "N8N_WEBHOOK_HOSTS", "N8N_WEBHOOK_SECRET"):
        check(f"{var}, named in the chapters, is a variable of the compose file", "${" + var + ":-" in compose
              and var in chapter + n8n)
    check("the page the chapter describes says the same words",
          all(w in read("backend", "setup_page", "index.html") for w in ("Create my account", "Use my own domain"))
          and "Create my account" in chapter and "Use my own domain" in chapter and "SETUP CODE:" in chapter
          and "SETUP CODE: " in read("backend", "setup_room.py"))

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
