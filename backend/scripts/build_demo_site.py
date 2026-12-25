#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2601 -- write the data files of the public demo page.

    python3 backend/scripts/build_demo_site.py --out <folder> [--today YYYY-MM-DD]

Run nightly next to the website, so the sample dates stay around today. Exit 1
when a demo was refused (it is then missing from the start page)."""
import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from backend import demo_site  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--today')
    args = ap.parse_args()
    today = datetime.date.fromisoformat(args.today) if args.today else None
    result = demo_site.build(args.out, today)
    print('written:', ', '.join(result['written']) or '-')
    for demo, why in result['refused'].items():
        print(f'REFUSED {demo}: {why}')
    return 1 if result['refused'] else 0


if __name__ == '__main__':
    sys.exit(main())
