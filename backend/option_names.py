# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697: the option names in the text of a filter value ("a, b").

One split for the compiler and for the check of a row rule, so the two agree. A comma
separates names, except inside a name that an option really carries: parts that are no
option of their own are put together again. A value whose parts are all options reads
as before."""
from .schema_lookup import select_options


def split_names(text, known):
    parts = str(text).split(",")
    out, i = [], 0
    while i < len(parts):
        end = i + 1
        if parts[i].strip() not in known:
            for j in range(len(parts), i + 1, -1):
                if ",".join(parts[i:j]).strip() in known:
                    end = j
                    break
        out.append(",".join(parts[i:end]).strip())
        i = end
    return list(dict.fromkeys(n for n in out if n))


def field_option_names(cur, fid, text):
    """split_names against the options of select field `fid`."""
    if "," not in str(text):
        return split_names(text, ())
    return split_names(text, {o[1] for o in select_options(cur, fid)})


def lookup_option_names(cur, fid, text):
    """The same for a lookup of a select: the options of the field it looks up."""
    if "," not in str(text):
        return split_names(text, ())
    cur.execute("SELECT target_field_id FROM database_lookupfield WHERE formulafield_ptr_id=%s", (fid,))
    row = cur.fetchone()
    return field_option_names(cur, row[0], text) if row and row[0] else split_names(text, ())


def option_ids_of_names(cur, fid, text):
    """The ids of the options of `fid` that `text` names, or None when no name of the
    text holds a comma (the plain split already asked for the right ones)."""
    rows = select_options(cur, fid)
    names = split_names(text, {r[1] for r in rows})
    if names == split_names(text, ()):
        return None
    return [r[0] for r in rows if r[1] in names]
