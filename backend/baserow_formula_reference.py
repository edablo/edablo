# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_formula_reference.py
"""Canonical Baserow formula syntax reference (T10 / F22, slice S0).

Single source of truth for everything that must agree on how Baserow formulas
behave:
  - the AI prompts (formula-assist and formula-explain / S4) -> FORMULA_SYNTAX
  - the formula editor reference + autocomplete (S2)         -> FORMULA_FUNCTIONS
  - the single-row preview interpreter (S3)                  -> FORMULA_FUNCTIONS
    (the interpreter's supported scope is a subset of this list; anything it
    cannot evaluate degrades to a gentle "preview can't evaluate X" message).

Verified against the OFFICIAL Baserow docs (not model memory):
  - https://baserow.io/user-docs/formula-field-overview
  - https://baserow.io/user-docs/understanding-formulas
fetched 2026-06-14 via web_fetch. Baserow's formula language is its own thing:
it is NOT Airtable and NOT a spreadsheet dialect. Keep this terse and accurate.
"""

# --------------------------------------------------------------------------
# Prompt-facing syntax catalogue.
# Drop-in replacement for the former inline quirks string in router_ai, now
# enriched with the lookup/rollup ARRAY gotcha (the previous text only covered
# link fields, which was the #1 substantive gap for the model).
# --------------------------------------------------------------------------
FORMULA_SYNTAX = (
    "Baserow formula syntax (it is NOT Airtable - do not use Airtable functions):\n"
    "- Reference a field by its exact title: field('Field name').\n"
    "- Join text with concat(a, b, ...) or the + operator. Conditions: if(condition, when_true, when_false).\n"
    "- and(a, b) and or(a, b) are BINARY - nest for three or more, e.g. and(a, and(b, c)). not(x) negates.\n"
    "- Comparisons: = <> > < >= <=.\n"
    "- Text functions: length, trim, upper, lower, left(text, n), right(text, n), contains(text, search), "
    "search(text, part) (position of part in text), split_part(text, delimiter, n), totext(x), "
    "regex_replace(text, pattern, replacement) where pattern is a REGEX and the replace is GLOBAL. "
    "There is NO MID, FIND or SUBSTRING - emulate them with left/right/search/split_part/regex_replace.\n"
    "- Number functions: tonumber(text), round(x, places), abs(x), and the operators + - * /.\n"
    "- Date functions: today(), now(), date_diff('day'|'week'|'month'|'year', start, end) where end is AFTER start, "
    "datetime_format(date, 'YYYY-MM-DD'), todate(text, 'YYYY-MM-DD'), year(d), month(d), day(d).\n"
    "- Links: join(field('Link'), ', ') turns linked records into text; count(field('Link')) counts them; "
    "count(field('Link')) > 0 tests presence.\n"
    "- Lookup and Rollup fields (and any looked-up values) are ARRAYS, not single values. Most functions "
    "expect a single value, so AGGREGATE the array first: join(arr, ', '), sum(arr), avg(arr), count(arr), "
    "any(arr) or every(arr). E.g. isblank(field('Linked org')) is WRONG - write isblank(join(field('Linked org'), '')). "
    "Pull a field across a link with lookup('Link field', 'Target field'), then aggregate, e.g. sum(lookup('Orders', 'Total')).\n"
    "- Empty handling: isblank(x); when_empty(value, default) - both arguments must be the SAME type.\n"
    "- Strings follow PostgreSQL regex escaping: write two backslashes for one literal backslash. "
    "A literal percent sign is just %.\n"
)


# --------------------------------------------------------------------------
# AUTOMATION formulas are a DIFFERENT LANGUAGE (T1055, measured on Baserow
# 2.3.3 -- do not merge this with FORMULA_SYNTAX above).
# A field formula compiles through contrib/database/formula. An automation node
# resolves through core/formula/registries.formula_runtime_function_registry,
# a much smaller registry: no field(), no totext(), no tonumber(), no not(),
# no <>, no date_diff/todate/when_empty/isblank/lookup/join-over-links.
# Getting this wrong is not a bad answer, it is a FAILED SAVE: since 2.3.x the
# formula is validated when the service is written and an unknown function
# raises InvalidRuntimeFormula, which Baserow does not catch -> HTTP 500.
# The list below is the measured registry, nothing more.
# --------------------------------------------------------------------------
AUTOMATION_FORMULA_SYNTAX = (
    "Automation formula syntax (this is the RUNTIME language, NOT the field "
    "formula language - the two share a parser and nothing else):\n"
    "- There is NO field('...'). Read data through the node it came from, e.g. "
    "get('previous_node.<node>.field_<id>'), for the trigger row "
    "get('previous_node.<node>.0.field_<id>') (a trigger hands over a list, 0 = its first row), or inside a loop "
    "get('current_iteration.<iter>.item.<Field title>') - by TITLE there, not by id.\n"
    "- A single select is an object: read its text with .value at the end (get('...field_<id>.value')). A multiple "
    "select, a link and a lookup are lists: .*.value gives their texts, and concat() joins them with commas.\n"
    "- Comparisons: the operators = > >= < <= work. There is NO <> - write not_equal(a, b). "
    "Equality is also available as equal(a, b), and the ordering ones as greater_than, "
    "greater_than_or_equal, less_than, less_than_or_equal.\n"
    "- Logic: and(a, b) and or(a, b) are BINARY - nest for three or more. "
    "There is NO not() - negate with if(condition, false, true). if(cond, a, b) exists but is "
    "EAGER: it evaluates BOTH branches, so it cannot guard against an error.\n"
    "- Types: there is NO totext() and NO tonumber(). Coerce to text with concat(x, '') and to a "
    "number with add(x, 0). add() RAISES on '' or non-numeric text, and a raised formula aborts the "
    "whole workflow run mid-way, so never force a number out of a column that can be blank.\n"
    "- A text stands in quotes, 'Done' or \"Done\". An apostrophe inside single quotes is written with a backslash, "
    "'It\\'s ready'; a doubled one ('') cannot be saved.\n"
    "- Text: concat, upper, lower, capitalize, length, contains(text, search), replace, split, join, "
    "reverse, strip, is_empty(x).\n"
    "- Numbers: add, minus, multiply, divide, round, abs, is_even, is_odd, sum, avg, number_format, "
    "and the operators + - * /.\n"
    "- Dates: today(), now(), year/month/day/hour/minute/second, datetime_format(d, 'YYYY-MM-DD'), "
    "to_datetime(text[, format]), to_duration(x), duration_format. There is NO date_interval - to move by "
    "a period, subtract a duration, e.g. minus(<datetime>, to_duration('1d')). Note month(today()) gives "
    "'8', not '08'.\n"
    "- Lists: at(list, n), to_array(x), range(n), sum/avg over a list, is_empty(x).\n"
    "- Other: get_property, generate_uuid, random_int/random_float/random_bool, to_json, from_json, "
    "encode_uri, encode_uri_component, null().\n"
    "- Anything NOT on this list does not exist here. Do not invent functions from the field formula "
    "language; a single unknown name makes the whole node unsavable.\n"
)


# --------------------------------------------------------------------------
# Structured catalogue for the AUTOMATION editor (T1061). Same {name, signature,
# group, note} shape as FORMULA_FUNCTIONS so the same picker renders it, but the
# content is the RUNTIME registry -- every entry below was resolved against the
# live engine before being listed, because an entry that does not exist is not a
# bad suggestion, it is a node that cannot be saved (HTTP 500).
# Keep in sync with AUTOMATION_FORMULA_SYNTAX above; backend/scripts/
# test_automation_formula_catalog.py fails the build if the two drift apart.
# --------------------------------------------------------------------------
AUTOMATION_FORMULA_FUNCTIONS = [
    # ---- reading data ----
    {"name": "get", "signature": "get('previous_node.<node>.field_<id>')", "group": "reference",
     "note": "Read a value produced by an earlier step. For the trigger row add the row number: "
             "get('previous_node.<node>.0.field_<id>'), 0 = the first row. Inside a loop the current item is "
             "get('current_iteration.<iter>.item.<Field title>') -- by TITLE, not by id. The text of a "
             "single select is one step deeper: .value at the end; of a multiple select or a link: .*.value."},

    # ---- logic ----
    {"name": "equal", "signature": "equal(a, b)", "group": "logic",
     "note": "Equality. The operator a = b works too. Compare like with like: coerce first."},
    {"name": "not_equal", "signature": "not_equal(a, b)", "group": "logic",
     "note": "Inequality. There is NO <> operator in an automation formula."},
    {"name": "greater_than", "signature": "greater_than(a, b)", "group": "logic",
     "note": "Also the operator a > b."},
    {"name": "greater_than_or_equal", "signature": "greater_than_or_equal(a, b)", "group": "logic",
     "note": "Also the operator a >= b."},
    {"name": "less_than", "signature": "less_than(a, b)", "group": "logic",
     "note": "Also the operator a < b."},
    {"name": "less_than_or_equal", "signature": "less_than_or_equal(a, b)", "group": "logic",
     "note": "Also the operator a <= b."},
    {"name": "and", "signature": "and(a, b)", "group": "logic",
     "note": "BINARY -- nest for three or more: and(a, and(b, c))."},
    {"name": "or", "signature": "or(a, b)", "group": "logic",
     "note": "BINARY -- nest for three or more: or(a, or(b, c))."},
    {"name": "if", "signature": "if(condition, when_true, when_false)", "group": "logic",
     "note": "EAGER: both branches are evaluated, so if() cannot protect against an error in "
             "one of them. There is no not() -- negate with if(condition, false, true)."},
    {"name": "is_empty", "signature": "is_empty(x)", "group": "logic",
     "note": "True for an empty string or a missing value. 0 is NOT empty."},

    # ---- text ----
    {"name": "concat", "signature": "concat(a, b, ...)", "group": "text",
     "note": "Join values into text. concat(x, '') is how you coerce to text -- there is no totext()."},
    {"name": "upper", "signature": "upper(text)", "group": "text", "note": "Uppercase."},
    {"name": "lower", "signature": "lower(text)", "group": "text", "note": "Lowercase."},
    {"name": "capitalize", "signature": "capitalize(text)", "group": "text", "note": "First letter uppercase."},
    {"name": "length", "signature": "length(text)", "group": "text", "note": "Number of characters."},
    {"name": "contains", "signature": "contains(text, search)", "group": "text",
     "note": "True when `search` occurs in `text`. Case sensitive -- wrap both in lower() to ignore case."},
    {"name": "replace", "signature": "replace(text, search, replacement)", "group": "text",
     "note": "Plain text replacement (not a regex)."},
    {"name": "split", "signature": "split(text, separator)", "group": "text",
     "note": "Text -> list. Pair it with at() to take one part."},
    {"name": "join", "signature": "join(list, separator)", "group": "text", "note": "List -> text."},
    {"name": "reverse", "signature": "reverse(text)", "group": "text", "note": "Reverse the characters."},
    {"name": "strip", "signature": "strip(text)", "group": "text", "note": "Trim whitespace at both ends."},

    # ---- numbers ----
    {"name": "add", "signature": "add(a, b)", "group": "number",
     "note": "Also the operator a + b. add(x, 0) is how you coerce to a number -- there is no "
             "tonumber(). It RAISES on '' or non-numeric text, and a raised formula aborts the "
             "whole run, so never force a number out of a column that can be blank."},
    {"name": "minus", "signature": "minus(a, b)", "group": "number",
     "note": "Also a - b. Accepts datetime - duration, which is how you move a date."},
    {"name": "multiply", "signature": "multiply(a, b)", "group": "number", "note": "Also a * b."},
    {"name": "divide", "signature": "divide(a, b)", "group": "number", "note": "Also a / b."},
    {"name": "round", "signature": "round(x, places)", "group": "number", "note": "Round to `places` decimals."},
    {"name": "abs", "signature": "abs(x)", "group": "number", "note": "Absolute value."},
    {"name": "is_even", "signature": "is_even(x)", "group": "number", "note": "True for an even number."},
    {"name": "is_odd", "signature": "is_odd(x)", "group": "number", "note": "True for an odd number."},
    {"name": "number_format", "signature": "number_format(x, ...)", "group": "number",
     "note": "Format a number as text."},

    # ---- dates ----
    {"name": "today", "signature": "today()", "group": "date", "note": "Current date."},
    {"name": "now", "signature": "now()", "group": "date", "note": "Current date and time."},
    {"name": "datetime_format", "signature": "datetime_format(datetime, 'YYYY-MM-DD')", "group": "date",
     "note": "Format a date as text (moment-style tokens)."},
    {"name": "to_datetime", "signature": "to_datetime(text[, format])", "group": "date",
     "note": "Parse text into a datetime."},
    {"name": "to_duration", "signature": "to_duration('1d')", "group": "date",
     "note": "A duration, e.g. for minus(<datetime>, to_duration('1d')). There is NO date_interval()."},
    {"name": "duration_format", "signature": "duration_format(duration, ...)", "group": "date",
     "note": "Format a duration as text."},
    {"name": "year", "signature": "year(d)", "group": "date", "note": "Year as a number."},
    {"name": "month", "signature": "month(d)", "group": "date",
     "note": "Month as a number -- 8, NOT '08'. Use datetime_format for a padded month."},
    {"name": "day", "signature": "day(d)", "group": "date", "note": "Day of month as a number."},
    {"name": "hour", "signature": "hour(d)", "group": "date", "note": "Hour as a number."},
    {"name": "minute", "signature": "minute(d)", "group": "date", "note": "Minute as a number."},
    {"name": "second", "signature": "second(d)", "group": "date", "note": "Second as a number."},

    # ---- lists ----
    {"name": "at", "signature": "at(list, index)", "group": "array",
     "note": "One element of a list. Reading past the end is an ERROR, not an empty value."},
    {"name": "to_array", "signature": "to_array(x)", "group": "array", "note": "Wrap a value as a list."},
    {"name": "range", "signature": "range(n)", "group": "array", "note": "A list of numbers."},
    {"name": "sum", "signature": "sum(list)", "group": "array", "note": "Total of a list of numbers."},
    {"name": "avg", "signature": "avg(list)", "group": "array", "note": "Average of a list of numbers."},

    # ---- other ----
    {"name": "get_property", "signature": "get_property(object, 'key')", "group": "other",
     "note": "Read one key out of a structured value."},
    {"name": "to_json", "signature": "to_json(x)", "group": "other", "note": "Value -> JSON text."},
    {"name": "from_json", "signature": "from_json(text)", "group": "other", "note": "JSON text -> value."},
    {"name": "encode_uri", "signature": "encode_uri(text)", "group": "other",
     "note": "Percent-encode a whole URL (keeps / ? & = intact)."},
    {"name": "encode_uri_component", "signature": "encode_uri_component(text)", "group": "other",
     "note": "Percent-encode one URL part, e.g. a query value."},
    {"name": "generate_uuid", "signature": "generate_uuid()", "group": "other", "note": "A fresh UUID."},
    {"name": "random_int", "signature": "random_int(min, max)", "group": "other", "note": "Random whole number."},
    {"name": "random_float", "signature": "random_float(min, max)", "group": "other", "note": "Random decimal."},
    {"name": "random_bool", "signature": "random_bool()", "group": "other", "note": "Random true/false."},
    {"name": "null", "signature": "null()", "group": "other",
     "note": "An empty value. It does NOT make a required input optional."},
]


# --------------------------------------------------------------------------
# Structured function catalogue.
# Each entry: {name, signature, group, note}. group is one of:
#   reference | text | number | logic | date | array | button
# Consumed by the S2 autocomplete dropdown and the S3 preview interpreter.
# Order within a group is roughly "most common first".
# --------------------------------------------------------------------------
FORMULA_FUNCTIONS = [
    # ---- field reference ----
    {"name": "field", "signature": "field('Field name')", "group": "reference",
     "note": "Reference another field by its exact, case-sensitive title."},

    # ---- text ----
    {"name": "concat", "signature": "concat(a, b, ...)", "group": "text",
     "note": "Join text values together (same as the + operator)."},
    {"name": "length", "signature": "length(text)", "group": "text",
     "note": "Number of characters in the text."},
    {"name": "trim", "signature": "trim(text)", "group": "text",
     "note": "Remove leading and trailing whitespace."},
    {"name": "upper", "signature": "upper(text)", "group": "text",
     "note": "Convert text to upper case."},
    {"name": "lower", "signature": "lower(text)", "group": "text",
     "note": "Convert text to lower case."},
    {"name": "left", "signature": "left(text, n)", "group": "text",
     "note": "First n characters of the text."},
    {"name": "right", "signature": "right(text, n)", "group": "text",
     "note": "Last n characters of the text."},
    {"name": "contains", "signature": "contains(text, search)", "group": "text",
     "note": "True when text contains the search string."},
    {"name": "search", "signature": "search(text, part)", "group": "text",
     "note": "Position of `part` in `text`, 0 when absent. (There is no FIND, MID or SUBSTRING.)"},
    {"name": "split_part", "signature": "split_part(text, delimiter, n)", "group": "text",
     "note": "The n-th piece (1-based) after splitting text on delimiter."},
    {"name": "totext", "signature": "totext(value)", "group": "text",
     "note": "Convert any value to its text representation."},
    {"name": "regex_replace", "signature": "regex_replace(text, pattern, replacement)", "group": "text",
     "note": "Replace every match of a PostgreSQL regex pattern with replacement (global)."},

    # ---- number ----
    {"name": "tonumber", "signature": "tonumber(text)", "group": "number",
     "note": "Parse text into a number."},
    {"name": "round", "signature": "round(number, places)", "group": "number",
     "note": "Round number to the given number of decimal places."},
    {"name": "abs", "signature": "abs(number)", "group": "number",
     "note": "Absolute value."},
    {"name": "greatest", "signature": "greatest(a, b, ...)", "group": "number",
     "note": "The largest of the given values."},

    # ---- logic ----
    {"name": "if", "signature": "if(condition, when_true, when_false)", "group": "logic",
     "note": "Return when_true if the condition holds, otherwise when_false."},
    {"name": "and", "signature": "and(a, b)", "group": "logic",
     "note": "Logical AND. Binary only - nest for three or more: and(a, and(b, c))."},
    {"name": "or", "signature": "or(a, b)", "group": "logic",
     "note": "Logical OR. Binary only - nest for three or more."},
    {"name": "not", "signature": "not(x)", "group": "logic",
     "note": "Logical negation."},
    {"name": "isblank", "signature": "isblank(value)", "group": "logic",
     "note": "True when the value is empty or null."},
    {"name": "when_empty", "signature": "when_empty(value, default)", "group": "logic",
     "note": "Use default when value is empty. Both arguments must be the same type."},

    # ---- date ----
    {"name": "today", "signature": "today()", "group": "date",
     "note": "Current date, no time. Updates roughly every 10 minutes."},
    {"name": "now", "signature": "now()", "group": "date",
     "note": "Current date and time. Updates roughly every 10 minutes."},
    {"name": "date_diff", "signature": "date_diff('day'|'week'|'month'|'year', start, end)", "group": "date",
     "note": "Whole units between two dates; end must be after start."},
    {"name": "datetime_format", "signature": "datetime_format(date, 'YYYY-MM-DD')", "group": "date",
     "note": "Format a date as text using PostgreSQL codes. 'D' gives the weekday (Sunday = 1)."},
    {"name": "todate", "signature": "todate(text, 'YYYY-MM-DD')", "group": "date",
     "note": "Parse text into a date using the given format."},
    {"name": "year", "signature": "year(date)", "group": "date",
     "note": "Year number of the date."},
    {"name": "month", "signature": "month(date)", "group": "date",
     "note": "Month number (1-12) of the date."},
    {"name": "day", "signature": "day(date)", "group": "date",
     "note": "Day of the month (1-31) of the date."},

    # ---- array (links / lookups / rollups) ----
    {"name": "lookup", "signature": "lookup('Link field', 'Target field')", "group": "array",
     "note": "Array of one field's values from linked records. Aggregate before comparing."},
    {"name": "join", "signature": "join(array, separator)", "group": "array",
     "note": "Join the values of an array into one text, separated by separator."},
    {"name": "count", "signature": "count(array)", "group": "array",
     "note": "Number of items in an array / number of linked records."},
    {"name": "sum", "signature": "sum(array)", "group": "array",
     "note": "Sum of the numeric values in an array."},
    {"name": "avg", "signature": "avg(array)", "group": "array",
     "note": "Average of the numeric values in an array."},
    {"name": "any", "signature": "any(array)", "group": "array",
     "note": "True when any boolean in the array is true."},
    {"name": "every", "signature": "every(array)", "group": "array",
     "note": "True when every boolean in the array is true."},
    {"name": "filter", "signature": "filter(array, condition)", "group": "array",
     "note": "Keep array items where condition holds; wrap in sum/join/count/avg."},

    # ---- button / link ----
    {"name": "button", "signature": "button(uri, label)", "group": "button",
     "note": "A clickable button that opens uri, showing label."},
    {"name": "link", "signature": "link(uri)", "group": "button",
     "note": "A clickable link to uri, e.g. link('mailto:' + field('Email'))."},
]

# Convenience lookups for S2 (autocomplete) and S3 (interpreter scope check).
FORMULA_FUNCTION_NAMES = frozenset(f["name"] for f in FORMULA_FUNCTIONS)
