# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_tool_base.py -- T2153: the pieces of ai_data_tools.py that the filter
# compiler needs and that need nothing of it (ToolError and three pure helpers), so
# ai_filter_compile can sit UNDER ai_data_tools without an import cycle. Moved verbatim.
import re
import unicodedata

class ToolError(ValueError):
    """What the model reads back (anthropic_client turns it into an is_error result)."""


# ---------------------------------------------------------------- helpers
def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("ł", "l").replace("Ł", "L").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _field(fields, name):
    s = str(name or "").strip()
    if re.fullmatch(r"field_\d+", s):
        hit = [f for f in fields if f.get("id") == s]
    else:
        hit = [f for f in fields if f.get("title") == s] or [f for f in fields if _norm(f.get("title")) == _norm(s)]
    if len(hit) == 1:
        return hit[0]
    if not hit:
        raise ToolError("No such field '%s' (or you may not see it). Fields: " % s
                        + ", ".join(f.get("title") or "" for f in fields))
    raise ToolError("'%s' matches several fields: " % s + ", ".join("%s (%s)" % (f["title"], f["id"]) for f in hit))


def _choices(f):
    if f.get("uidt") not in ("SingleSelect", "MultiSelect"):
        return []
    opts = f.get("options") or {}
    ch = opts.get("choices") if isinstance(opts, dict) else opts
    if not isinstance(ch, list):
        return []
    return [str(x.get("value") or x.get("title")) for x in ch if isinstance(x, dict) and (x.get("value") or x.get("title"))]
