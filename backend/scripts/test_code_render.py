#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_code_render.py -- T1530.
#
# Guards backend/code_render.py, the producing half of the warehouse loop
# (assign -> print -> stick -> scan). The assertions are chosen around one
# theme: a code that cannot be produced must SAY SO, because the failure mode
# this module exists to prevent is a blank sticker on a physical part, which
# looks exactly like a part that was labelled correctly and only surfaces months
# later at the scanner.
#
#   python3 backend/scripts/test_code_render.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


def raises(fn, fragment):
    """The message matters as much as the refusal: it is shown to the user."""
    try:
        fn()
    except cr.CodeError as exc:
        return fragment in str(exc), str(exc)
    except Exception as exc:  # noqa: BLE001 - a wrong exception TYPE is a failure
        return False, "raised %s, not CodeError: %s" % (type(exc).__name__, exc)
    return False, "did not raise"


from backend import code_render as cr  # noqa: E402

# ── it produces something an <img> can actually show ─────────────────────────
uri = cr.qr_data_uri("Northwind-PART-000123")
check("returns an SVG data URI", uri.startswith("data:image/svg+xml"), uri[:60])
check("the URI carries a payload", len(uri) > 200, "len=%d" % len(uri))

# Determinism is not cosmetic: the table renders the same code on every scroll,
# and a caching layer downstream is only safe if the same text gives the same
# bytes.
check("same text renders identically", cr.qr_data_uri("Northwind-PART-000123") == uri)
check("different text renders differently", cr.qr_data_uri("Northwind-PART-000124") != uri)

# ── every refusal is loud, and names its cause ───────────────────────────────
okc, msg = raises(lambda: cr.qr_data_uri(""), "empty")
check("empty content is refused", okc, msg)

okc, msg = raises(lambda: cr.qr_data_uri("   \n\t "), "empty")
check("whitespace-only content is refused (not silently encoded)", okc, msg)

okc, msg = raises(lambda: cr.qr_data_uri("x" * (cr.MAX_TEXT + 1)), str(cr.MAX_TEXT))
check("over-long content is refused and the limit is named", okc, msg)

okc, msg = raises(lambda: cr.qr_data_uri("ok", error="z"), "error-correction")
check("unknown error level is refused", okc, msg)

okc, msg = raises(lambda: cr.qr_data_uri("ok", scale=0), "scale")
check("scale below 1 is refused", okc, msg)

okc, msg = raises(lambda: cr.qr_data_uri(None), "text")
check("a non-string is refused by type, not by crashing", okc, msg)

# ── the quiet zone is floored, not trusted ───────────────────────────────────
# The QR spec requires four modules of margin and scanners genuinely fail
# without it. A caller trimming the border to fit more labels per sheet must not
# be able to produce a denser sheet that scans worse -- so border=0 has to come
# out IDENTICAL to border=4, and only a LARGER value may differ.
check("border below the spec minimum is raised to it",
      cr.qr_data_uri("Northwind-1", border=0) == cr.qr_data_uri("Northwind-1", border=cr.MIN_BORDER))
check("a border above the minimum is honoured",
      cr.qr_data_uri("Northwind-1", border=cr.MIN_BORDER + 4) != cr.qr_data_uri("Northwind-1"))

# Correction level changes the symbol; if it did not, the parameter would be
# decorative and labels for rough surfaces would silently get the default.
check("error correction level reaches the symbol",
      cr.qr_data_uri("Northwind-1", error="l") != cr.qr_data_uri("Northwind-1", error="h"))

# ── the batch keeps going, and says which row failed ─────────────────────────
rows = [
    {"id": 1, "text": "Northwind-A"},
    {"id": 2, "text": ""},              # empty source field
    {"id": 3, "text": "Northwind-C"},
    {"id": 4, "text": "y" * (cr.MAX_TEXT + 1)},
]
out = cr.qr_batch(rows)
check("batch returns one entry per input", len(out) == len(rows), "got %d" % len(out))
check("batch preserves id and order", [r["id"] for r in out] == [1, 2, 3, 4],
      str([r.get("id") for r in out]))
check("a bad row does not abort the good ones",
      "uri" in out[0] and "uri" in out[2],
      "row0=%s row2=%s" % (sorted(out[0]), sorted(out[2])))
check("the failed row carries a REASON, not just a missing uri",
      "error" in out[1] and "uri" not in out[1] and out[1]["error"].strip() != "",
      str(out[1]))
check("the over-long row fails for its own reason",
      "error" in out[3] and str(cr.MAX_TEXT) in out[3]["error"], str(out[3]))

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
