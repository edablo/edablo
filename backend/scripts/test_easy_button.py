#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: "Run it on your own server" without a terminal: two steps, published.

  1. on: the landing page holds the block the build writes; the switch still empties it, and
     nothing else on the page depends on it;
  2. the button: the provider's own page and nothing more. An address with a code (tried here, not
     written) always comes with its notice, and the build stops without one;
  3. the words: two steps in this order, the address to copy, the expected warning, a way for
     other providers; no price and nothing that promises one click;
  4. the chapter, the README section and the page say the same, and name only tried providers.

The n8n chapter still waits in help/drafts. The public tree has no help/: there its checks are
left out, and it says so. A tree WITH help/ and without the draft fails.
"""
import importlib.util
import os
import re
import sys
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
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
names = [p["name"] for p in site.EASY_PROVIDERS]
PRICES = r"[$€£]\s*\d|\d+\s*(usd|eur|pln)|per month|/mo\b"
ONE_CLICK = r"\b(one|1|single)[- ]click|already chosen|press the button of your provider|compose_url"
ADVERTISING = r"commission|partner|affiliate|referral|sponsor"

# ── 1: on ────────────────────────────────────────────────────────────────────
on, off = site.relink(site.easy_section(on=True)), site.easy_section(on=False)
check("the switch is on, and the page holds the block once, as the build writes it",
      site.EASY is True and page.count(on) == 1 and page.count("<!-- easy:start -->") == 1)
check("off: nothing between the markers", re.fullmatch(r"<!-- easy:start -->\s*<!-- easy:end -->", off))
site.EASY = False
unswitched = site.render()[0]
site.EASY = True
check("the whole page: on and off differ in the block and nowhere else",
      site.render()[0] == page and page.replace(on, off) == unswitched)
check("the block stands in 'Run it on your own server', below the install command, which a phone shows first",
      page.index('id="self-host"') < page.index("<span data-copy>curl -fsSL") < page.index(on) < page.index('id="compare"'))
check("the FAQ answer about installing leads to the block",
      '<a href="#no-terminal">without a terminal</a>' in page and page.count('id="no-terminal"') == 1 and 'id="no-terminal"' in on)
check("one provider today", names == ["Hostinger"], names)

# ── 2: the links ─────────────────────────────────────────────────────────────
for address in (site.EASY_COMPOSE, site.EASY_TRAEFIK):
    name = address.removeprefix("https://edablo.com/")
    check(f"{name} is at our own address, and is a file of this repository",
          address.startswith("https://edablo.com/easy/") and os.path.exists(os.path.join(ROOT, "selfhosted", name)))
    refresh = os.path.join(ROOT, "backend", "scripts", "edablo-web-refresh")      # not in the public tree
    check("... and the website's script serves it", not os.path.exists(refresh)
          or f'"{name}": "selfhosted/{name}"' in read("backend", "scripts", "edablo-web-refresh"))
for provider in site.EASY_PROVIDERS:
    name = provider["name"]
    url, sentence = site.easy_button(provider)
    u = urllib.parse.urlsplit(url)
    check(f"{name}: https, their page, no parameter at all", u.scheme == "https" and not u.query and not u.fragment, url)
    check(f"{name}: no code, so no notice", provider["code"] == "" and sentence == "")
    coded = {**provider, "code": "TRY-1", "code_page": "https://provider.example/?a=1&c={code}", "notice": "A <notice>."}
    url, sentence = site.easy_button(coded)
    html_ = site.easy_provider(coded)
    check(f"{name}: with a code the button carries it", "TRY-1" in url and url.replace("&", "&amp;") in html_, url)
    check(f"{name}: ... and the notice stands right behind the button, which is marked as sponsored",
          re.search(r'rel="sponsored noopener">[^<]*</a> <span class="note">A &lt;notice&gt;\.</span></p>', html_), html_)
    for what, change in (("with other characters", {"code": 'x"&y'}), ("without a notice", {"notice": ""}), ("without its page", {"code_page": ""})):
        try:
            site.easy_button({**coded, **change})
            stopped = False
        except SystemExit:
            stopped = True
        check(f"{name}: a code {what} stops the build", stopped)

# ── 3: the words on the page ─────────────────────────────────────────────────
check("the sentence about the price, word for word", PRICE in on)
check("one button per provider", on.count('class="btn btn-primary"') == len(names) and all(n in on for n in names))
check("the chapter is linked", f'data-doc="{site.EASY_CHAPTER}"' in on and site.EASY_CHAPTER == "docs/manual/en/own-server.md")
check("both addresses stand there to copy, each with its button's label",
      re.findall(r'<span data-copy="Copy the address">(.*?)</span>', on) == [site.EASY_TRAEFIK, site.EASY_COMPOSE])
check("the script makes a button for every text to copy", "querySelectorAll('[data-copy]')" in read("site", "copy.js"))
STEPS = ("<h4>1. Get a server", "<b>KVM 1</b> (4 GB of RAM)", "Choose the period yourself", 'class="btn btn-primary"',
         "<h4>2. Start edablo on it", "<b>Docker Manager</b>", "<b>Compose</b>", "<b>Compose from URL</b>", site.EASY_TRAEFIK,
         "<b>edablo</b>", "<b>Deploy</b>", "about two minutes", "One warning from your browser is expected", "Another provider?", site.EASY_COMPOSE)
at = [on.find(w) for w in STEPS]
check("two steps, click by click, in this order; then the warning and other providers", -1 not in at and at == sorted(at), at)

# ── 4: the chapter and the README ────────────────────────────────────────────
chapter = read("docs", "manual", "en", "own-server.md")
guide = read("selfhosted", "README.md")
section = guide[guide.index("## Without a terminal"):guide.index("## 1. Server requirements")]
HAVE_HELP = os.path.isdir(os.path.join(ROOT, "help"))
draft = os.path.join(ROOT, "help", "drafts", "own-server-n8n.md")
if not HAVE_HELP:
    print("skip  the n8n draft: this tree has no help/ (the public one)")
n8n = read("help", "drafts", "own-server-n8n.md") if os.path.exists(draft) else ""
check("the n8n draft exists, or this tree has no help/ at all", not HAVE_HELP or os.path.exists(draft))
check("the n8n chapter is not published, and nothing links to it", "own-server-n8n" not in chapter + section + on
      and not os.path.exists(os.path.join(ROOT, "docs", "manual", "en", "administration", "own-server-n8n.md")))
check("help/ is not in the image", not re.search(r"^!help\b", read(".dockerignore"), re.M)
      and not re.search(r"^COPY help\b", read("Dockerfile"), re.M))
for where in (("docs", "manual", "en", "README.md"), ("docs_site", "descriptions.json"), ("docs", "manual", "en", "getting-started.md")):
    check(f"{'/'.join(where)} names the chapter", "own-server.md" in read(*where))
flat = " ".join(section.split())
check("the chapter and the README section carry the sentence about the price", PRICE in chapter and PRICE in flat)
for label, text in (("page", on), ("chapter", chapter), ("README section", section)):
    check(f"the {label} names no price", not re.search(PRICES, text, re.I))
    check(f"the {label} promises no one click and no button that brings edablo along", not re.search(ONE_CLICK, text, re.I))
    check(f"the {label} carries no advertising", not re.search(ADVERTISING, text, re.I))
    links = re.findall(r"https://[a-z.]*hostinger\.com[^\s\")]*", text)
    check(f"the {label} links to the same page of the provider", links == [site.EASY_PROVIDERS[0]["page"]], links)
    check(f"the {label} gives both addresses of the file", site.EASY_COMPOSE in text and site.EASY_TRAEFIK in text
          and "raw.githubusercontent.com" not in text)
others = re.findall(r"\b(hetzner|digitalocean|ovh|contabo|linode|vultr|scaleway|netcup|ionos|aws|azure)\b",
                    (chapter + section + on).lower())
check("only providers whose path we tried are named", not others and {n.lower() for n in names} <= {"hostinger"}, others)
check("the chapter says: Exited is normal, the code comes at the end, Not secure goes with a browser restart",
      "**Exited**" in chapter and "it appears when the preparation ends" in chapter and '"Not secure"' in chapter)
# The warning must be known before the first click.
step1 = chapter[chapter.index("## 1."):chapter.index("## 2.")]
step2 = chapter[chapter.index("## 2."):chapter.index("## 3.")]
check("the chapter, step 1: the server, its size, the period, and that it comes without edablo",
      all(w in step1 for w in ("**KVM 1** (4 GB of RAM)", "Choose the period yourself", "**Docker and Traefik**", "the server is empty")))
at = [step2.find(w) for w in ("**One warning from your browser", "**Docker Manager**", "**Compose**", "**Compose from URL**",
                              site.EASY_TRAEFIK, "`edablo`", "**Deploy**", "**Docker and Traefik**. This erases", "### Another provider")]
check("the chapter, step 2: the warning, the clicks, the address, the system, other providers, in this order",
      -1 not in at and at == sorted(at), at)
# F8: the browser's warning. The reader must know it before the click, and when to stop.
step3 = chapter[chapter.index("## 3."):chapter.index("## 4.")]
check("the chapter announces the warning before the button is pressed, and says when to stop",
      0 < step3.index("your browser will show a warning") < step3.index("Then press **Open**")
      and "When to stop" in step3)
check("... one row per browser", all(f"| {b} |" in step3 for b in
      ("Chrome", "Edge", "Firefox", "Safari on a Mac", "Safari on an iPhone")))
script = read("backend", "setup_page", "app.js")
check("... the page's own words fit browsers without an Advanced button too",
      '"Advanced"' in script and '"Show Details"' in script and "Open the page again" in script
      and "Open the page again" in chapter and "Yes, use this address" in chapter)
# [b]: the public scrubber rewrites the plain word, and the test then refused the right name
check("the product is edablo, in lowercase, everywhere",
      not re.search(r"\beda[b]\b|\bEDA[B]\b|\bEDABLO\b(?!_)|\bEdablo\b", chapter + n8n + section + on.replace("EDABLO_", "")))
check("the n8n draft says n8n is not part of the package, recommends 8 GB, and names the two variables",
      "not part of edablo's package" in n8n and "8 GB" in n8n and "N8N_WEBHOOK_HOSTS" in n8n and "N8N_WEBHOOK_SECRET" in n8n or not HAVE_HELP)
compose = read("selfhosted", "easy", "docker-compose.yml")
for var in ("EDABLO_ADDRESS", "EDABLO_HTTP_PORT", "EDABLO_TLS", "N8N_WEBHOOK_HOSTS", "N8N_WEBHOOK_SECRET"):
    check(f"{var}, named in the chapters, is a variable of the compose file", "${" + var + ":-" in compose
          and (var in chapter + n8n or not HAVE_HELP))
check("the page the chapter describes says the same words",
      all(w in read("backend", "setup_page", "index.html") for w in ("Create my account", "Use my own domain"))
      and "Create my account" in chapter and "Use my own domain" in chapter and "SETUP CODE:" in chapter
      and "SETUP CODE: " in read("backend", "setup_room.py"))

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
