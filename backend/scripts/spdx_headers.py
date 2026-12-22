#!/usr/bin/env python3
"""Every source file says its licence: `SPDX-License-Identifier: AGPL-3.0-or-later`.

    python3 backend/scripts/spdx_headers.py            list files without the line (exit 1)
    python3 backend/scripts/spdx_headers.py --write    add it: first line, or right after `#!`

Only tracked files. A file that already carries any SPDX line in its first five lines is
left alone, so code under another licence keeps its own. T2368.
"""
import os
import subprocess
import sys

LICENCE = "SPDX-License-Identifier: AGPL-3.0-or-later"
MARK = "SPDX-License-Identifier:"
COMMENT = {".py": "# ", ".sh": "# ", ".js": "// ", ".jsx": "// ", ".ts": "// ", ".tsx": "// ",
           ".cjs": "// ", ".mjs": "// "}
SKIP = (".claude/", "docs/archive/")   # never leave our repository
# Not ours, with its source named in the file.
THIRD_PARTY = {"frontend/src/components/IconPicker/iconTags.js"}   # tags of lucide (ISC)


def comment_for(path, first):
    ext = os.path.splitext(path)[1]
    if ext:
        return COMMENT.get(ext)
    if first.startswith("#!"):      # a command without an extension
        return "// " if "node" in first else "# "
    return None


def main(argv):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    names = subprocess.check_output(["git", "-C", root, "ls-files", "-z"]).decode().split("\0")
    missing, seen = [], 0
    for rel in filter(None, names):
        full = os.path.join(root, rel)
        ext = os.path.splitext(rel)[1]
        if rel.startswith(SKIP) or rel in THIRD_PARTY or os.path.islink(full) or not os.path.isfile(full) or (ext and ext not in COMMENT):
            continue
        with open(full, "rb") as fh:
            raw = fh.read()
        if not raw.strip():
            continue                # an empty __init__.py holds nothing to license
        lines = raw.split(b"\n")
        mark = comment_for(rel, lines[0].decode("utf-8", "replace"))
        if mark is None:
            continue
        seen += 1
        if any(MARK.encode() in line for line in lines[:5]):
            continue
        missing.append(rel)
        if "--write" in argv:
            end = b"\r" if lines[0].endswith(b"\r") else b""
            at = 1 if lines[0].startswith(b"#!") else 0
            if at < len(lines) and lines[at].startswith(b"#") and b"coding" in lines[at][:30]:
                at += 1             # PEP 263: the encoding line must stay in the first two
            bom = b""
            if at == 0 and lines[0].startswith(b"\xef\xbb\xbf"):
                bom, lines[0] = b"\xef\xbb\xbf", lines[0][3:]
            lines.insert(at, bom + (mark + LICENCE).encode() + end)
            with open(full, "wb") as fh:
                fh.write(b"\n".join(lines))
    if not seen:
        print("spdx_headers: nothing checked")
        return 2
    if "--write" in argv:
        print(f"spdx_headers: added to {len(missing)} of {seen} files")
        return 0
    for rel in missing:
        print(rel)
    print(f"spdx_headers: {'FAIL' if missing else 'OK'} ({seen} files, {len(missing)} without the line)")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
