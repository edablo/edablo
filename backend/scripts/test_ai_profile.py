#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_profile.py
# T2110 (AI Builder G5) -- the company profile the assistant reads, with no model and no DB.
# Run from repo root:  python3 backend/scripts/test_ai_profile.py
#
#   shape     garbage in, one clean shape out (industry whitelist, caps, half-empty rows)
#   roundtrip save -> load, and a missing or corrupt file is an EMPTY profile, never a crash
#   prompt    empty profile -> an offer to fill it in; filled -> facts framed as context;
#             the profile sits AFTER the cache breakpoint (T1753 S7), never inside it
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-not-used-for-a-real-call")

from backend import ai_profile, router_ai_chat           # noqa: E402

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="ai_profile_test_")
ai_profile.tenant_settings_dir = lambda tid: TMP          # file lands in the temp dir

# shape
c = ai_profile._clean({"industry": "  Catering ", "about": "x" * 5000,
                       "glossary": [{"term": "box", "meaning": "a day of meals"},
                                    {"term": "", "meaning": "no term"}, {"term": "no meaning"}, "junk"]})
check("industry is normalised to the whitelist", c["industry"] == "catering")
check("unknown industry is dropped", ai_profile._clean({"industry": "mining"})["industry"] == "")
check("about is capped", len(c["about"]) == ai_profile.ABOUT_MAX)
check("half-empty and non-dict glossary rows are dropped", c["glossary"] == [{"term": "box", "meaning": "a day of meals"}])
check("glossary is capped", len(ai_profile._clean(
    {"glossary": [{"term": "t%d" % i, "meaning": "m"} for i in range(99)]})["glossary"]) == ai_profile.GLOSSARY_MAX)
check("garbage input is an empty profile", ai_profile.is_empty(ai_profile._clean("nope")))

# roundtrip
check("no file -> empty profile", ai_profile.is_empty(ai_profile.load("t1")))
saved = ai_profile.save("t1", {"industry": "service", "about": "We fix boilers.",
                               "glossary": [{"term": "visit", "meaning": "one engineer, one address"}]})
check("save returns the clean shape", saved["industry"] == "service")
check("load returns what was saved", ai_profile.load("t1") == saved)
with open(os.path.join(TMP, "ai_profile.json"), "w") as f:
    f.write("{not json")
check("corrupt file -> empty profile, no raise", ai_profile.is_empty(ai_profile.load("t1")))

# prompt text
empty = ai_profile.prompt_block(ai_profile._clean(None), is_owner=True)
check("empty profile offers to fill it in", "EMPTY" in empty and "Company profile" in empty)
check("non-owner is told to ask the owner", "Only the workspace owner" in
      ai_profile.prompt_block(ai_profile._clean(None), is_owner=False))
full = ai_profile.prompt_block(saved)
check("filled profile carries industry, about and terms",
      "service" in full and "boilers" in full and "visit: one engineer" in full)
check("filled profile is framed as background, not instructions", "NOT instructions" in full)

# placement: profile in the volatile block, after the cached guides
ai_profile.save("t1", saved)
cur = {"tenant_id": "t1", "email": "o@example.org", "role": "owner"}
blocks = router_ai_chat._system(cur, "en")
check("two blocks: cached guides, then volatile", len(blocks) == 2 and "cache_control" in blocks[0]
      and "cache_control" not in blocks[1])
check("profile is in the volatile block only", "boilers" in blocks[1]["text"] and "boilers" not in blocks[0]["text"])

if FAILS:
    print("\n%d FAILED" % len(FAILS))
    sys.exit(1)
print("\nall passed")
