#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_location_value.py
# T829 S4 -- Location field export flattening (backend/location_value.py +
# router_export._flatten_cell). No credentials, no network, repeatable. Run:
#   python3 backend/scripts/test_location_value.py
# Covers: address wins over coordinates, coordinate-only fallback, plain text
# left alone, and -- the point of the strictness -- unrelated JSON in a text
# column is NOT rewritten (unknown keys, wrong types, out-of-range values).
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.location_value import location_text
from backend.router_export import _flatten_cell

PASS, FAIL = [], []


def check(name, cond):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name)


check('address wins over coordinates',
      location_text('{"address": "Zielona 1, Testowo", "lat": 52.2297, "lng": 21.0122, "src": "geocode"}')
      == 'Zielona 1, Testowo')
check('coordinates only -> "lat, lng"',
      location_text('{"lat": 52.1, "lng": 21.0}') == '52.1, 21.0')
check('address only (text mode)',
      location_text('{"address": "Krakow", "src": "text"}') == 'Krakow')
check('whitespace around the JSON is tolerated',
      location_text('  {"address": "Gdansk"}  ') == 'Gdansk')

check('plain text is not a location', location_text('Wroclaw, Rynek') is None)
check('empty string is not a location', location_text('') is None)
check('non-string input is not a location', location_text(42) is None)
check('broken JSON is not a location', location_text('{"address": "x"') is None)
check('JSON array is not a location', location_text('[1, 2]') is None)
check('empty object is not a location', location_text('{}') is None)
check('unrelated JSON keys are left alone',
      location_text('{"address": "x", "phone": "600"}') is None)
check('booleans are not coordinates', location_text('{"lat": true, "lng": false}') is None)
check('out-of-range coordinates are not a location',
      location_text('{"lat": 91, "lng": 21}') is None)
check('blank address without coordinates is not a location',
      location_text('{"address": "   "}') is None)

# _flatten_cell integration: the exporter must show the address, and must keep
# every non-location value byte-for-byte as before.
check('_flatten_cell flattens a location cell',
      _flatten_cell('{"address": "Testowo", "lat": 52.35, "lng": 14.56"}'.replace('"}', '}')) == 'Testowo')
check('_flatten_cell leaves unrelated JSON untouched',
      _flatten_cell('{"a": 1}') == '{"a": 1}')
check('_flatten_cell leaves plain text untouched', _flatten_cell('Testowo') == 'Testowo')
check('_flatten_cell keeps numbers typed', _flatten_cell(3.5) == 3.5)
check('_flatten_cell keeps booleans as Yes/No', _flatten_cell(True) == 'Yes')
check('_flatten_cell keeps None as empty', _flatten_cell(None) == '')
check('_flatten_cell keeps list joining', _flatten_cell(['b', 'a']) == 'b, a')

print()
print(f'{len(PASS)} passed, {len(FAIL)} failed' + ((': ' + ', '.join(FAIL)) if FAIL else ''))
sys.exit(1 if FAIL else 0)
