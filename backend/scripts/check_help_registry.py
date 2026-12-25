#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_help_registry.py -- T1112 gate for frontend/src/help/registry.js.

The registry is the single source of user-facing explanations, which makes it
exactly the kind of file that rots quietly: a `kb` path outlives the article it
points at, a nav.* key outlives the tab it names, an entry loses its tone and
silently renders as info when it was written as a warning.

Checks, all of them cheap and mechanical:
  1. every key is unique and lower.dotted
  2. every entry has a `short` and a `tone`, and tone is 'info' or 'warn'
  3. every `kb:` path is a chapter of the user manual (docs/manual/en, T2380)
  4. every nav.* key names a real id in widgetConfig/navConfig.jsx NAV_LABELS,
     and every NAV_LABELS id has a nav.* entry (the rail must not grow a tab
     that explains nothing, nor keep help for a tab that is gone)
  5. T1549: every TYPE in the three registries (page widgets, view types,
     record widgets) is explained -- it has a help entry, that entry carries a
     `kb:` path, the file exists, AND the article NAMES the type. The last
     clause is the one that bites: several types point at a shared article that
     never mentions them, which is a link, not an explanation. Existing gaps
     live in help_coverage_baseline.txt and may only shrink.

Exit 1 on any violation, with the offending key named.
"""
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parent.parent.parent))
# T1376: the registry is TWO files since registry.js hit its size ratchet --
# the tool-widget entries were moved to a sibling and spread back into HELP.
# Both are read here: a gate that silently stopped covering the moved half
# would report OK on a set it no longer sees.
# T1747: a THIRD file, for the same reason and with the same consequence --
# registry.js crossed its cap again and the section/badge/stat block moved out.
# Every registry file must be listed here: the one that is missing is the one
# the gate reports OK on without having read.
REGISTRIES = [ROOT / "frontend/src/help/registry.js",
              ROOT / "frontend/src/help/registry.toolWidgets.js",
              ROOT / "frontend/src/help/registry.sections.js",
              ROOT / "frontend/src/help/registry.calendar.js",   # T2050
              ROOT / "frontend/src/help/registry.options.js"]   # T2151

# T2151 (audit S-29): the rules above ask per TYPE, so a new CHAPTER of a type needs no help
# and stays green: six shipped that way in one month while DoD 15 said a gate had it. Each
# entry = the file that draws the chapter and the id it must carry. A new option-level chapter
# adds a row here by hand; the count printed below shows how many chapters still have none.
OPTION_ANCHORS = {
    "frontend/src/components/widgetConfig/viewDisplayCfgs/HierarchyCfg.jsx": ["table.hierarchy"],
    "frontend/src/components/widgetConfig/ColumnSettingsPopover.jsx": ["table.freeze"],
    "frontend/src/components/rawData/TableAccessDialog.jsx": ["table.roleAccess"],
    "frontend/src/components/widgetConfig/TableSightNote.jsx": ["table.sightNote"],   # T2561
    "frontend/src/components/ClosedTablesWarning.jsx": ["publish.closedTables"],
    "frontend/src/components/widgetConfig/ButtonBarEditor.jsx": ["buttons.barLayout"],
    "frontend/src/components/PdfSettingsBlock.jsx": ["print.labelPreset"],
    "frontend/src/widgets/RouteMap/Config.jsx": ["routeMap.mapShows", "routeMap.run"],
    "frontend/src/components/widgetConfig/viewDisplayCfgs/CalendarSpecialDaysCfg.jsx": ["calendar.specialDays"],
    "frontend/src/components/widgetConfig/viewDisplayCfgs/GalleryDisplayCfg.jsx": ["cards.photoFit"],
}
SETUP_GROUP_RE = re.compile(r"<SetupGroup\b(?![^>]*\bhelp=)")
NAVCONFIG = ROOT / "frontend/src/components/widgetConfig/navConfig.jsx"
KB_PREFIX = "docs/manual/en/"   # backend/manual.py REPO_PREFIX

# T1549. The audit has reported "a widget ships and help does not know about it"
# three audits running -- ten widgets at once the first time, three the last. A
# gate closes that class; counting it by hand every quarter does not.
WIDGET_REG = ROOT / "frontend/src/widgets/registry.js"
VIEW_TYPES = ROOT / "frontend/src/widgets/viewTypes.js"
RECORD_REG = ROOT / "frontend/src/widgets/recordWidgets/registry.js"
COVERAGE_BASELINE = ROOT / "backend/scripts/help_coverage_baseline.txt"

# A type's help entries are keyed by a PREFIX, and the prefix is usually the
# camelCase of the type -- usually, not always. These are the names that
# diverged, written down instead of guessed: guessing produces a gate that is
# quietly wrong in both directions (a covered type reported missing, and a
# missing one matched to somebody else's article).
HELP_PREFIX_ALIAS = {
    "map": "routeMap", "route": "routeMap", "alerts": "alertBoard",
    "section_header": "section", "list": "cards",
}

KEY_RE = re.compile(r"^  '([A-Za-z][\w.]*)':\s*\{", re.M)
TONE_RE = re.compile(r"tone:\s*'(\w+)'")
SHORT_RE = re.compile(r"\bshort:")
KB_RE = re.compile(r"\bkb:\s*'([^']+)'")
NAV_LABEL_RE = re.compile(r"(\w+):\s*'[^']*'")

VALID_TONES = {"info", "warn"}


def entry_blocks(src):
    """Yield (key, body) for each top-level entry, body up to the next key."""
    marks = [(m.group(1), m.start()) for m in KEY_RE.finditer(src)]
    for i, (key, start) in enumerate(marks):
        end = marks[i + 1][1] if i + 1 < len(marks) else len(src)
        yield key, src[start:end], src[:start].count("\n") + 1


def nav_ids():
    """Ids declared in NAV_LABELS, ignoring comment lines."""
    src = NAVCONFIG.read_text(encoding="utf-8")
    m = re.search(r"export const NAV_LABELS\s*=\s*\{(.*?)\n\};", src, re.S)
    if not m:
        return None
    ids = set()
    for line in m.group(1).splitlines():
        line = line.strip()
        if line.startswith("//"):
            continue
        ids.update(NAV_LABEL_RE.findall(line))
    return ids


def _const_block(path, var):
    """Body of `export const VAR = { ... };` -- bounded, so a later export's
    keys cannot leak in (measured: reading to end of file collected a
    `defaultSize` from the NEXT export and offered it as a widget type)."""
    if not path.exists():
        return None
    m = re.search(r"export const %s\s*=\s*\{(.*?)\n\};" % var,
                  path.read_text(encoding="utf-8"), re.S)
    return m.group(1) if m else None


def _typed_labels(body):
    """{key: label} for the top-level entries of a registry object."""
    out = {}
    for key in re.findall(r"^  (\w+):\s*\{", body, re.M):
        seg = re.search(r"^  %s:\s*\{(.*?)^  \}" % key, body, re.S | re.M)
        label = re.search(r"label:\s*'([^']*)'", seg.group(1)) if seg else None
        out[key] = label.group(1) if label else ""
    return out


def registry_types():
    """[(kind, type, label)] across the three registries, or None if unreadable."""
    w = _const_block(WIDGET_REG, "WIDGET_REGISTRY")
    r = _const_block(RECORD_REG, "RECORD_WIDGET_TYPES")
    if w is None or r is None or not VIEW_TYPES.exists():
        return None
    out = [("widget", t, l) for t, l in _typed_labels(w).items()]
    out += [(("view"), t, l) for t, l in
            re.findall(r"\{\s*type:\s*'(\w+)',\s*label:\s*'([^']*)'",
                       VIEW_TYPES.read_text(encoding="utf-8"))]
    out += [("record", t, l) for t, l in _typed_labels(r).items()]
    return out


def _camel(t):
    head, *rest = t.split("_")
    return head + "".join(p.capitalize() for p in rest)


def coverage_gaps(entries):
    """[(kind, type, reason)] for every type help does not actually explain."""
    types = registry_types()
    if types is None:
        return None
    by_prefix = {}
    for _, key, body, _ in entries:
        by_prefix.setdefault(key.split(".")[0], set()).update(KB_RE.findall(body))

    gaps = []
    for kind, t, label in types:
        cands = {_camel(t), t}
        if t in HELP_PREFIX_ALIAS:
            cands.add(HELP_PREFIX_ALIAS[t])
        hit = [c for c in cands if c in by_prefix]
        if not hit:
            gaps.append((kind, t, "no help entry"))
            continue
        kbs = set().union(*(by_prefix[h] for h in hit))
        if not kbs:
            gaps.append((kind, t, "help entry without a kb article"))
            continue
        # An article that never says the widget's name is a link, not an
        # explanation -- this is what "pivot points at charts.md" looks like.
        named = any((ROOT / kb).exists() and label
                    and label.lower() in (ROOT / kb).read_text(encoding="utf-8").lower()
                    for kb in kbs)
        if not named:
            gaps.append((kind, t, "article never names it (%s)" % ", ".join(sorted(kbs))))
    return gaps


def load_coverage_baseline():
    if not COVERAGE_BASELINE.exists():
        return set()
    out = set()
    for line in COVERAGE_BASELINE.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            out.add(line)
    return out


_SRC_CACHE = None


def _src_texts():
    """Every frontend source file's text, once. The registries themselves are
    excluded: an id defined there and mentioned nowhere else is exactly the case
    this is looking for, and reading them back would make every entry its own
    anchor."""
    global _SRC_CACHE
    if _SRC_CACHE is None:
        out = []
        src = ROOT / "frontend" / "src"
        for path in src.rglob("*"):
            if path.suffix not in (".js", ".jsx") or "/help/registry" in path.as_posix():
                continue
            try:
                out.append(path.read_text(encoding="utf-8"))
            except OSError:
                continue
        _SRC_CACHE = out
    return _SRC_CACHE


def main():
    missing = [r for r in REGISTRIES if not r.exists()]
    if missing:
        print("check_help_registry: %s not found" % ", ".join(str(m) for m in missing))
        return 1

    errors = []
    seen = {}
    nav_keys = set()

    # A key duplicated ACROSS the two files is the failure the split introduces
    # -- the spread would silently let one shadow the other -- so `seen` spans
    # both and the message says which file the first one was in.
    entries = [(r.name, key, body, line)
               for r in REGISTRIES
               for key, body, line in entry_blocks(r.read_text(encoding="utf-8"))]

    for fname, key, body, line in entries:
        if key in seen:
            errors.append(f"{key}: duplicate key (also in {seen[key][0]} line {seen[key][1]})")
        seen[key] = (fname, line)

        tone = TONE_RE.search(body)
        if not tone:
            errors.append(f"{key}: no tone (line {line})")
        elif tone.group(1) not in VALID_TONES:
            errors.append(f"{key}: tone '{tone.group(1)}' is not info/warn (line {line})")

        if not SHORT_RE.search(body):
            errors.append(f"{key}: no short (line {line})")

        for kb in KB_RE.findall(body):
            if not kb.startswith(KB_PREFIX) or not (ROOT / kb).exists():
                errors.append(f"{key}: kb path '{kb}' is not a chapter of {KB_PREFIX} (line {line})")

        if key.startswith("nav."):
            nav_keys.add(key[4:])

    ids = nav_ids()
    if ids is None:
        errors.append("could not parse NAV_LABELS from navConfig.jsx")
    else:
        for extra in sorted(nav_keys - ids):
            errors.append(f"nav.{extra}: no such nav id in NAV_LABELS")
        for missing in sorted(ids - nav_keys):
            errors.append(f"nav.{missing}: nav id has no registry entry")

    gaps = coverage_gaps(entries)
    if gaps is None:
        errors.append("could not read the widget / view / record registries")
        gaps = []
    baseline = load_coverage_baseline()
    live = {"%s:%s" % (k, t) for k, t, _ in gaps}
    for kind, t, why in sorted(gaps):
        if "%s:%s" % (kind, t) not in baseline:
            errors.append(f"{kind} type '{t}' is not explained anywhere: {why}"
                          f" -- add a help entry with a kb article, or baseline it")
    # The ratchet only turns one way: a type that GAINED an article must leave
    # the baseline, or the file quietly re-permits the gap it just closed.
    for stale in sorted(baseline - live):
        errors.append(f"{stale}: baselined as unexplained, but it is explained now"
                      f" -- remove the line from {COVERAGE_BASELINE.name}")

    # ── T1500: an entry nobody can reach is a warning that was written and never
    # shown. Three of them had sat here since T1112 S2 -- field.typeChange,
    # field.optionRemoval, api.tokenRotation -- each describing an IRREVERSIBLE
    # operation, while the screens beside them carried their own hand-typed,
    # milder wording. The registry looked like a safeguard and was decoration.
    # HELP is only ever read by literal id (HelpText's `HELP[id]`), so "is it
    # reachable" is answerable: does that id appear as a literal anywhere in src?
    # nav.* is the documented exception -- those are built as `nav.${id}` and are
    # already covered by the nav check above.
    for key in sorted(seen):
        if key.startswith("nav."):
            continue
        if not any(f"'{key}'" in t or f'"{key}"' in t or f"`{key}`" in t
                   for t in _src_texts()):
            errors.append(f"{key}: no anchor in frontend/src -- nothing reads this id, so "
                          f"nobody will ever see it. Point a screen at it, or drop the entry")

    # T2151: an option-level chapter keeps its "?" (OPTION_ANCHORS, up top).
    anchored = 0
    for rel, ids_wanted in OPTION_ANCHORS.items():
        path = ROOT / rel
        src = path.read_text(encoding="utf-8") if path.exists() else ""
        for wanted in ids_wanted:
            if wanted not in seen:
                errors.append(f"{wanted}: named in OPTION_ANCHORS, no such registry entry")
            elif f'"{wanted}"' not in src and f"'{wanted}'" not in src:
                errors.append(f"{rel}: option chapter lost its help anchor {wanted}")
            else:
                anchored += 1
    bare_groups = [str(p.relative_to(ROOT)) for base in ("frontend/src/components/widgetConfig", "frontend/src/widgets")
                   for p in sorted((ROOT / base).rglob("*.jsx"))
                   if SETUP_GROUP_RE.search(p.read_text(encoding="utf-8"))]

    if errors:
        print("check_help_registry: FAIL")
        for e in errors:
            print(f"  {e}")
        return 1

    kb_count = sum(len(KB_RE.findall(body)) for _, _, body, _ in entries)
    types = registry_types() or []
    print(f"check_help_registry: OK ({len(seen)} entries, {kb_count} kb links, "
          f"{len(nav_keys)} nav tabs covered, every id anchored, "
          f"{len(types) - len(baseline)}/{len(types)} "
          f"types explained, {len(baseline)} baselined, {anchored} option anchors)" + gate_root.tag(ROOT))
    # Not a failure: a group of one obvious setting needs no "?". Printed so it stays a
    # number somebody can see instead of a claim that the chapters are covered.
    if "--list-bare" in sys.argv:
        print("  files with a SetupGroup without help=: " + ", ".join(bare_groups))
    else:
        print(f"  note: {len(bare_groups)} file(s) hold a SetupGroup without help= (--list-bare names them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
