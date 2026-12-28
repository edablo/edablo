# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/pdf_name_tokens.py -- variables in a PDF's file name and document title.

T763 S0. A record layout's export settings live on the LAYOUT, so one fixed file
name means all 75 offers download as the same "oferta.pdf". A template --
"Oferta_{field_9281}_{today:YYYY}" -- gives every record its own name.

WHY THE SERVER RESOLVES THIS, not the browser: the substitution reads the row
that /api/pdf/record already fetched through get_table_data, i.e. one that has
been through the tenant guard and the role strip. A field the caller may not read
is simply absent, so it cannot leak into a file name -- which it could if the
client assembled the name from what happens to sit in its store.

TOKENS
  {field_1234}          a field of the record, BY ID (never by title, so renaming
                        the column in Baserow keeps the template working -- see
                        Key learnings, "Field-ID keying")
  {field_1234:YYYY}     the same field formatted as a date
  {today} / {now}       export time, in the server's timezone. Bare {today} is
                        the ISO date; bare {now} is date + time.
  {today:MM}            just the month. Any format below works here.
  {record}/{section}/{view}
                        the names that are inherited when a template is empty --
                        available as tokens so "Oferta_{record}_{today:YYYY}"
                        does not force you to retype what you already inherit.
  {widget}              T839: the widget's own name, for the two exports whose
                        scope IS one widget -- its standalone PDF and the
                        CSV/XLSX file next to it. {record} and {field_*} have no
                        value in those (an export is N rows, not one), so the
                        designer's token menu narrows to what can resolve.

FORMATS -- a small closed set, deliberately not a strftime clone:
  YYYY 2026 · YY 26 · MM 07 · MMM Jul · DD 31 · HH 16 · mm 09 · ss 04

RULES
  * A token with no value disappears TOGETHER with one adjacent separator, so
    "Oferta_{field_x}_2026" with an empty field gives "Oferta_2026" -- never
    "Oferta__2026" and never the literal "{field_x}".
  * An unknown token is treated as empty, not left in the text: a typo must not
    end up in a file name a customer receives.
  * Complex values (link rows, multi-select, attachments) are reduced by
    router_export._flatten_cell -- the SAME rule the CSV/XLSX exports use, so a
    linked customer reads identically in a file name and in a spreadsheet.
  * A get_table_data row is keyed by the field's NAME, not by "field_<id>" --
    every other reader in pdf_render goes through fmap[fid][0] to get at a value,
    and so does this one. The TEMPLATE still stores ids, because a template
    outlives a rename; the id->name hop happens here, at read time, against the
    live schema.
  * The caller still passes the result through router_pdf._safe_filename; this
    module only builds the text.
  * PdfNameField (frontend) mirrors the hole-collapsing rule above for the live
    preview in the designer -- change one, change the other (T825).
"""

import re
import datetime as _dt

# {name} or {name:FORMAT}. Names are restricted so stray braces in a title
# ("Report {draft}") are left alone rather than silently eaten.
_TOKEN = re.compile(r"\{(field_\d+|today|now|record|section|view|widget)(?::([A-Za-z-]{2,12}))?\}")

# Runs that count as separators when a token collapses.
_SEP = re.compile(r"[\s_.\-]+")

_FORMATS = {
    "YYYY": "%Y", "YY": "%y",
    "MM": "%m", "MMM": "%b",
    "DD": "%d",
    "HH": "%H", "mm": "%M", "ss": "%S",
}

_HOLE = "\x00"

# Far above any real title or file name (a file name is cut to 80 anyway).
_TEMPLATE_MAX = 1000
_VALUE_MAX = 1000


def _parse_date(value):
    """A cell value -> datetime, or None when it is not a date at all.

    Baserow hands dates over as 'YYYY-MM-DD' or an ISO timestamp; anything else
    (a number, a name) is not a date and must not be guessed at.
    """
    if isinstance(value, _dt.datetime):
        return value
    if isinstance(value, _dt.date):
        return _dt.datetime(value.year, value.month, value.day)
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        return _dt.datetime.fromisoformat(raw)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return _dt.datetime.strptime(raw[:10], fmt)
        except ValueError:
            continue
    return None


def _format_date(when, fmt):
    """Apply one of the closed-set formats. No format -> a sensible whole date."""
    if when is None:
        return ""
    if not fmt:
        return when.strftime("%Y-%m-%d")
    out = _FORMATS.get(fmt)
    if out is None:
        # Composite like YYYY-MM: expand each known part, keep the separators.
        parts = re.split(r"([^A-Za-z]+)", fmt)
        if not any(p in _FORMATS for p in parts):
            return ""                       # unknown format -> empty, not garbage
        return "".join(when.strftime(_FORMATS[p]) if p in _FORMATS else p for p in parts)
    return when.strftime(out)


def _field_value(row, fid, fmt, fmap=None):
    """One field of the row as text. Absent (role-stripped, empty) -> ''.

    fmap is {fid:int -> (name, model)} from router_export._field_map: the row
    arrives keyed by NAME, so without it a field token can never resolve.
    """
    from .router_export import _flatten_cell        # one flattening rule, not two

    if not isinstance(row, dict):
        return ""
    raw = None
    try:
        entry = (fmap or {}).get(int(fid))
    except (TypeError, ValueError):
        entry = None
    if entry:
        name = entry[0] if isinstance(entry, (list, tuple)) else entry
        raw = row.get(name)
    if raw is None:
        # Defensive: a caller that hands over an id-keyed row still works.
        raw = row.get("field_" + str(fid))
    if raw is None:
        return ""
    if fmt:
        when = _parse_date(raw)
        if when is not None:
            return _format_date(when, fmt)
        # A format on a non-date field is a template mistake, not a reason to
        # print a raw timestamp -- fall through to the plain value.
    flat = _flatten_cell(raw)
    if flat is None:
        return ""
    if isinstance(flat, float) and flat.is_integer():
        flat = int(flat)
    return str(flat).strip()


def _collapse_holes(text):
    """Remove the placeholders left by empty tokens, absorbing one separator.

    The separator kept is the one BEFORE the hole -- for "A_{x}-B" with an empty
    x the result is "A_B". Either neighbour would be defensible; picking one and
    saying so beats a rule nobody can predict. A hole at either end takes its
    separator with it entirely.
    """
    parts = text.split(_HOLE)
    out = list(parts[0])
    for i in range(1, len(parts)):
        segment = parts[i]
        before = ""
        while out and _is_sep(out[-1]):
            before = out.pop()               # ends as the FIRST of the run
        j = 0
        while j < len(segment) and _is_sep(segment[j]):
            j += 1
        rest = segment[j:]
        # "At the end" counts for a template's only hole (what this always did).
        at_end = i == 1 and len(parts) == 2 and not rest
        if out and not at_end:
            out.extend(before or segment[:j][:1])
        out.extend(rest)
    return "".join(out).strip()


def _is_sep(ch):
    return ch.isspace() or ch in "_.-"


def resolve_name_template(template, row=None, fmap=None, names=None, now=None):
    """Render a file-name / document-title template. -> str ('' when it is empty
    or resolves to nothing, which the caller reads as "inherit the default").

    row    the role-stripped record (get_table_data), or None for a page export,
           where field tokens simply have no value.
    fmap   {fid -> (name, model)}; without it field tokens cannot be looked up,
           because the row is keyed by name.
    names  {'record':…, 'section':…, 'view':…, 'widget':…} -- the inherited names.
    now    injectable for tests; defaults to the server's local time, the same
           clock that already stamps today's date onto a file name.
    """
    if not isinstance(template, str) or not template.strip():
        return ""
    when = now or _dt.datetime.now()
    nm = names or {}

    def sub(m):
        name, fmt = m.group(1), m.group(2)
        if name.startswith("field_"):
            value = _field_value(row, name[6:], fmt, fmap)
        elif name in ("today", "now"):
            base = when if name == "now" else _dt.datetime(when.year, when.month, when.day)
            value = _format_date(base, fmt) if fmt else (
                when.strftime("%Y-%m-%d %H-%M") if name == "now" else base.strftime("%Y-%m-%d"))
        else:
            value = str(nm.get(name) or "").strip()
        return value[:_VALUE_MAX] or _HOLE

    return _collapse_holes(_TOKEN.sub(sub, template[:_TEMPLATE_MAX]))


def has_tokens(template):
    """True when a string carries at least one token worth resolving."""
    return bool(isinstance(template, str) and _TOKEN.search(template))


def safe_filename(name: str, ext: str) -> str:
    # Keep Unicode letters/digits (incl. Polish diacritics); strip only chars
    # unsafe for filenames or HTTP headers. The endpoint encodes the result as
    # RFC 5987 filename* so browsers receive the diacritics intact.
    # Mirrored client-side by PdfNameField.toFileName (T825), so the designer's
    # live preview shows the name the file will ACTUALLY carry -- the two must
    # stay in sync, the same deal as _flatten_cell and exportTable.js.
    base = (name or "export").strip()
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", base)   # filesystem/header-unsafe
    base = re.sub(r"\s+", "_", base).strip("_")[:80] or "export"
    return base + "." + ext
