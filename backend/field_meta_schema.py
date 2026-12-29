# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/field_meta_schema.py  (T1483)
# The per-field metadata overlay: its version, its normaliser and its validator.
#
# Lifted out of recordlayout_schema.py verbatim. Two different schemas lived in
# that file -- record LAYOUTS and field META -- and only the first is what its
# name promises; the second was ~470 lines sharing the module because it was
# written there first. The file also sat 11 lines under the size ratchet's RED
# line, so the next person to touch either schema would have had to pay for
# both.
#
# Nothing here reaches back into recordlayout_schema, so there is no cycle: the
# names the rest of that module still uses (_FIELD_KEY_RE, _is_number) are
# imported FROM here and resolved at call time, exactly as before.
import re

from .roles_pool import ROLE_POOL as _POOL, pool_index as _pool_index  # T65 opaque slots


FIELD_META_VERSION = 1
_FIELD_KEY_RE = re.compile(r"^field_\d+$")
_DIGIT_KEY_RE = re.compile(r"^\d+$")


def _is_number(v):
    """Numeric (int/float) but never bool -- isinstance(True, int) is True."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# T1574 p3: one rule per property, applied by _ENTRY_RULES below.
#
# The 313-line body these came out of was a straight sequence of independent
# per-key rules, so every line moved CHARACTER FOR CHARACTER, each comment with
# the rule it explains. Behaviour is unchanged, and that is measured rather than
# claimed: 727 recorded cases (70 distinct real overlay shapes from every tenant,
# plus every handled key against 25 probe values, plus non-dict inputs) answer
# byte for byte as they did before the split.
#
# The rules are INDEPENDENT of each other -- also measured, 30 shuffles of this
# list over the same corpus, zero differences. The list is in the original text
# order for reading, not for correctness. The one place where order IS
# load-bearing lives inside a single rule: addLinkedFormId is dropped unless
# allowAddLinked survived, which is why both are in _rule_allow_add_linked and
# not in two.
#
# A new property therefore gets its own _rule_ and one line here -- and
# test_field_meta_normalise.py refuses a key that no test names.

def _rule_labels(out):
    for k in ("displayLabel", "linkReplacementText"):
        v = out.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
        else:
            out.pop(k, None)


def _rule_display_as_url(out):
    # T175: displayAsUrl -- render a formula/text field's value as a clickable
    # link (widgets + Raw Data) when it is an http(s) URL. Boolean-only; dropped
    # when falsy (absence == plain-text default). Link label reuses
    # linkReplacementText above.
    if not out.get("displayAsUrl"):
        out.pop("displayAsUrl", None)
    else:
        out["displayAsUrl"] = True


def _rule_display_field_id(out):
    # T22: displayFieldId -- per link_row field, which field of the TARGET table
    # is rendered as the chip / picker-option label (instead of the related
    # table's primary field). Stored as a rename-safe "field_XXXX" string;
    # dropped when it is not a valid field key. Resolution + scalar-type gating
    # happen server-side at read time (router_baserow / router_links); an invalid
    # or non-scalar target simply falls back to primary there.
    _dfid = out.get("displayFieldId")
    if isinstance(_dfid, str) and _FIELD_KEY_RE.match(_dfid.strip()):
        out["displayFieldId"] = _dfid.strip()
    else:
        out.pop("displayFieldId", None)


def _rule_role_access(out):
    ra = out.get("roleAccess")
    if isinstance(ra, list):
        roles = sorted({r for r in ra if isinstance(r, str) and r in _POOL},
                       key=_pool_index)
        if roles:
            out["roleAccess"] = roles          # canonical pool order (cosmetic)
        else:
            out.pop("roleAccess", None)        # empty == everyone == absent
    else:
        out.pop("roleAccess", None)


def _rule_range(out):
    rng = out.get("range")
    if isinstance(rng, dict):
        cleaned = {k: rng[k] for k in ("min", "max") if _is_number(rng.get(k))}
        if cleaned:
            out["range"] = cleaned
        else:
            out.pop("range", None)
    else:
        out.pop("range", None)


def _rule_unique_required(out):
    # E18-S4: boolean constraints (unique / required). Kept ONLY when True;
    # absence == default (not unique, not required). This Baserow build exposes
    # no native field-level unique/required column, so the panel owns them here
    # and enforces them at write time (validate.py).
    # T2077: uniqueLoose -- the same rule, compared ignoring letter case and ALL
    # whitespace ("PCV" == "pcv" == "P C V"). It enforces on its own; it does not
    # need `unique` beside it, and it does not touch the upsert key match.
    for _flag in ("unique", "required", "uniqueLoose"):
        if out.get(_flag) is True:
            out[_flag] = True
        else:
            out.pop(_flag, None)


def _rule_sort_alphabetically(out):
    # E18-S10: sortAlphabetically — GLOBAL field property. When true, multi-value
    # cell content (multi-select / linked records / lookup / attachments) is
    # rendered alphabetically wherever the field appears. Kept ONLY when True;
    # absence == native order. Was previously a per-widget colData flag (duplicated
    # across widgets); now a single source on the field.
    if out.get("sortAlphabetically") is True:
        out["sortAlphabetically"] = True
    else:
        out.pop("sortAlphabetically", None)


def _rule_location(out):
    # T829: location — virtual Location type flag on a text/long_text column.
    # The cell keeps ONE plain string (JSON {address,lat,lng,src} or bare text =
    # address without coordinates); renderers switch on this flag. Kept ONLY
    # when True; absence == plain field. Geocoding runs through /api/geo/*.
    if out.get("location") is True:
        out["location"] = True
    else:
        out.pop("location", None)


def _rule_checklist(out):
    # T701: checklist -- virtual Checklist type flag on a long_text column. The cell
    # keeps ONE string (JSON [{id,text,done}], utils/checklist.js + checklist_value.py).
    # Kept ONLY when True. One cell has one meaning, so `location` wins over it.
    if out.get("checklist") is True and out.get("location") is not True:
        out["checklist"] = True
    else:
        out.pop("checklist", None)


def _rule_render_mode(out):
    # T159: render_mode -- GLOBAL LongText display mode. 'markdown' forces marked;
    # 'html' forces raw-HTML handling; anything else (incl. 'auto') is dropped, so
    # absence == auto == the legacy HTML-vs-markdown heuristic (zero regression for
    # existing fields). Purely presentational; mdToHtml (RichTextCell) reads it.
    _rmode = out.get("render_mode")
    if _rmode in ("markdown", "html"):
        out["render_mode"] = _rmode
    else:
        out.pop("render_mode", None)


def _rule_max_files(out):
    # T26: maxFiles — GLOBAL per-field upload cap for attachment (file) fields.
    # Positive int = max number of attachments allowed on NEW uploads; rows that
    # already hold more keep them (read-only over the cap). Absent / <1 / non-int
    # == unlimited (key dropped). bool excluded (isinstance(True, int) is True).
    _mf = out.get("maxFiles")
    if isinstance(_mf, bool) or not isinstance(_mf, (int, float)) or int(_mf) < 1:
        out.pop("maxFiles", None)
    else:
        out["maxFiles"] = int(_mf)


def _rule_file_sizes(out):
    # T2705: maxFileMb (one file) / maxTotalMb (one cell), whole MB; absent == no limit.
    for key in ("maxFileMb", "maxTotalMb"):
        v = out.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) < 1:
            out.pop(key, None)
        else:
            out[key] = int(v)


_HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")


def _rule_progress(out):
    # Progress bar look -- a GLOBAL field property (field editor > Progress bar:
    # fieldMetaBuild.applyProgressMeta), read by every bar of this field: table
    # cells (buildColumns), cards (MiniatureCard), record fields (FieldWidget).
    # progressStart / progressEnd: #rrggbb stops (one colour = both the same);
    # progressMax: the value that fills the bar, > 0 (absent = 100). Same validity
    # as the editor's own (isHexColor, Number.isFinite && > 0); anything else is
    # dropped, because absence == the default ramp. T2264: listed so field_meta.save
    # (the connector) can set the bar, not only the panel.
    for _pk in ("progressStart", "progressEnd"):
        v = out.get(_pk)
        if isinstance(v, str) and _HEX6.match(v):
            continue
        out.pop(_pk, None)
    _pm = out.get("progressMax")
    if isinstance(_pm, bool) or not isinstance(_pm, (int, float)) or not _pm > 0:
        out.pop("progressMax", None)


def _rule_icon_styles(out):
    # E18-S9: panel-side checkbox / rating icon style {icon, color} (both string,
    # both optional). Baserow has no column for the checkbox glyph, and the panel's
    # rating style ({icon,color}, richer than native) is what the panel renders, so
    # the style lives here as a GLOBAL field property -> rendered everywhere incl.
    # Raw Data. Kept lenient (no icon/color vocabulary hardcoded -- the frontend
    # falls back to its default for unknown ids). Dropped when nothing survives.
    for _sk in ("checkboxStyle", "ratingStyle"):
        sv = out.get(_sk)
        if isinstance(sv, dict):
            cleaned = {k: sv[k].strip() for k in ("icon", "color")
                       if isinstance(sv.get(k), str) and sv[k].strip()}
            if cleaned:
                out[_sk] = cleaned
            else:
                out.pop(_sk, None)
        else:
            out.pop(_sk, None)


def _rule_default_value(out):
    # T52: panel-side default value for field types Baserow has NO field-level
    # default for (long_text / rich_text / rating / date(static) / duration /
    # link_row). Shape {kind, value}. Applied server-side on row create
    # (router_baserow.create_table_row) -- Baserow only applies these as a
    # frontend-only VIEW default, never on the REST create endpoint. The 7
    # native-default types (text/number/boolean/date-now/single/multi/collab)
    # use Baserow's own field default instead and are NOT stored here -> single
    # source per field. Empty/zero value == no default (key dropped).
    dv = out.get("defaultValue")
    if isinstance(dv, dict):
        _k, _val = dv.get("kind"), dv.get("value")
        _keep = None
        if _k in ("long_text", "rich_text") and isinstance(_val, str) and _val.strip():
            _keep = {"kind": _k, "value": _val}
        elif _k == "rating" and not isinstance(_val, bool) and isinstance(_val, (int, float)) and int(_val) >= 1:
            _keep = {"kind": "rating", "value": int(_val)}
        elif _k == "duration" and not isinstance(_val, bool) and isinstance(_val, (int, float)) and _val > 0:
            _keep = {"kind": "duration", "value": _val}
        elif _k == "date" and isinstance(_val, str) and _val.strip():
            _keep = {"kind": "date", "value": _val.strip()}
        elif _k == "link_row" and isinstance(_val, list):
            _ids = [int(x) for x in _val if not isinstance(x, bool) and isinstance(x, (int, float))]
            if _ids:
                _keep = {"kind": "link_row", "value": _ids}
        if _keep:
            out["defaultValue"] = _keep
        else:
            out.pop("defaultValue", None)
    else:
        out.pop("defaultValue", None)


def _rule_ai_fill(out):
    # T24: ai_fill -- per-field AI compute config (source + prompt + trigger).
    # Shape: {enabled, source:{kind,field_id?}, prompt, recompute_on_source_change}.
    # Kept whenever any meaningful content survives (so toggling off keeps the
    # prompt for next time); a non-dict / fully-empty value is dropped (absence ==
    # no AI fill). source.kind is "attachment" | "fields"; source.field_id is a
    # rename-safe "field_XXXX". The engine (router_ai) validates fire-time details.
    af = out.get("ai_fill")
    if isinstance(af, dict):
        clean = {}
        if af.get("enabled") is True:
            clean["enabled"] = True
        src = af.get("source")
        if isinstance(src, dict):
            src_clean = {}
            sk = str(src.get("kind") or "").strip().lower()
            if sk in ("attachment", "fields"):
                src_clean["kind"] = sk
            sfid = src.get("field_id")
            if isinstance(sfid, str) and _FIELD_KEY_RE.match(sfid.strip()):
                src_clean["field_id"] = sfid.strip()
            if src_clean:
                clean["source"] = src_clean
        prm = af.get("prompt")
        if isinstance(prm, str) and prm.strip():
            clean["prompt"] = prm.strip()
        if af.get("recompute_on_source_change") is True:
            clean["recompute_on_source_change"] = True
        # T25/T712: model TIER key, not a raw model id. Dropping it here (the
        # store's own schema) silently defeated the picker in "Edit field... ->
        # AI fill": the UI sent it, useFieldPrefill read it back, and
        # router_ai_fill._fill_resolve_model derives cfg_tiers from it -- but
        # the key never survived the PUT, so every config-mode fill fell back
        # to the sonnet default. Whitelisted to the same three tiers the server
        # accepts; anything else is dropped rather than stored and rejected at
        # fire time.
        mdl = af.get("model")
        if isinstance(mdl, str) and mdl.strip().lower() in ("haiku", "sonnet", "opus"):
            clean["model"] = mdl.strip().lower()
        if clean:
            out["ai_fill"] = clean
        else:
            out.pop("ai_fill", None)
    else:
        out.pop("ai_fill", None)


def _rule_link_filter(out):
    # T101: linkFilter -- GLOBAL field-level record-link picker filter for
    # link_row fields (FilterControl tree). The default applied to every instance
    # of the field unless a per-instance override is set (page_config columns /
    # record-detail widget config). Kept ONLY when it carries >=1 condition;
    # absence == no filter. Same FilterControl shape, applied against the TARGET
    # table at the picker endpoint (router_links), where the WHERE builder
    # validates per-condition details. Unknown sub-keys pass through untouched.
    _lf = out.get("linkFilter")
    if (isinstance(_lf, dict) and isinstance(_lf.get("conditions"), list)
            and _lf.get("conditions")):
        out["linkFilter"] = _lf
    else:
        out.pop("linkFilter", None)


def _rule_allow_add_linked(out):
    # T101 (consolidation): allowAddLinked + addLinkedFormId -- GLOBAL field
    # properties for link_row fields (moved from per-widget colData). When true,
    # the record picker offers "+New record", optionally opening a specific form
    # (addLinkedFormId). Kept only when allowed; the form id is dropped unless
    # +New is on. Enforced as a frontend affordance (LinkedRecordCell reads these
    # from the field_meta-enriched link config).
    if out.get("allowAddLinked") is True:
        out["allowAddLinked"] = True
    else:
        out.pop("allowAddLinked", None)
    _afid = out.get("addLinkedFormId")
    if out.get("allowAddLinked") is True and isinstance(_afid, str) and _afid.strip():
        out["addLinkedFormId"] = _afid.strip()
    else:
        out.pop("addLinkedFormId", None)


def _rule_allow_add_options(out):
    # T101-S2: allowAddOptions -- GLOBAL field property for single/multiple_select
    # fields (moved from per-widget colData). When true, the option picker offers
    # an inline "+New value" affordance (CellEditor.AddOptInline) that appends a
    # select option (router_baserow.add_select_option). Kept only when True;
    # absence == no inline add.
    if out.get("allowAddOptions") is True:
        out["allowAddOptions"] = True
    else:
        out.pop("allowAddOptions", None)


def _rule_add_roles(out):
    # T101-S2: addRoles -- GLOBAL per-field allowlist of role slots permitted to
    # use the "+New" affordance (new select OPTION or new linked RECORD) on this
    # field. Same pool/order rules as roleAccess; empty == absent == everyone may
    # add. Owner always may (god-mode, enforced server-side). Gates the "+" in
    # every picker (front) and is enforced on add_select_option (back).
    _ar = out.get("addRoles")
    if isinstance(_ar, list):
        _arx = sorted({r for r in _ar if isinstance(r, str) and r in _POOL},
                      key=_pool_index)
        if _arx:
            out["addRoles"] = _arx
        else:
            out.pop("addRoles", None)
    else:
        out.pop("addRoles", None)


def _rule_edit_roles(out):
    # T112: editRoles -- GLOBAL per-field allowlist of role slots permitted to
    # WRITE this field's value (any surface: table cell, record detail, batch,
    # create). Same pool/order rules as roleAccess/addRoles; empty == absent ==
    # everyone with write access may edit (today's behaviour, zero migration).
    # Owner always may (god-mode, enforced server-side). This is the GLOBAL
    # gate: the per-widget `editable` toggle stays and can only NARROW it
    # (effective = config.editable AND role allowed) -- the linkFilter two-layer
    # model. Enforced in router_baserow._reject_hidden_write; mirrored in the
    # front via utils/roles.canEditByRoles.
    _er = out.get("editRoles")
    if isinstance(_er, list):
        _erx = sorted({r for r in _er if isinstance(r, str) and r in _POOL},
                      key=_pool_index)
        if _erx:
            out["editRoles"] = _erx
        else:
            out.pop("editRoles", None)
    else:
        out.pop("editRoles", None)


# T1756: two reserved tokens inside a transition rule, both by the maintainer's decision of
# 2026-09-19, and both chosen to be VISIBLE in the editor rather than implicit.
#
# TRANSITION_AUTOMATION is a pseudo-ROLE. A write that comes from the workflow bot
# has no session and therefore no role, and the three readings of that ("nothing
# matches, so the bot may do nothing", "treat it as any role", "a hidden per-field
# switch") are all worse than giving it a name a designer can see and delete. It
# is NOT in the role pool: no user can hold it, which is the point -- it names a
# caller, not a person.
#
# TRANSITION_CREATE is a pseudo-STAGE, the `from` of a record that does not exist
# yet. Creating a row is not a move between two stages, but it IS the moment a
# record enters the workflow, and leaving it ungoverned would let a POST put a row
# straight into the last stage -- the same bypass this ticket closes, through a
# different door. Spelling it as a rule means the entry point is configured the
# way every other move is, instead of being a rule about rules.
#
# Both are plain strings on disk on purpose: `from`/`to` are OPTION TITLES, which
# are tenant text, so a token cannot be a type. A tenant whose option is literally
# named "__create__" would collide; that is accepted and named here rather than
# defended against, because the alternative (a parallel field for the entry rule)
# splits one list into two shapes.
TRANSITION_AUTOMATION = "automation"
TRANSITION_CREATE = "__create__"


def _rule_transitions(out):
    # T1756: transitions -- the allowed stage MOVES on a single-select field, as a
    # flat list of {role, from, to}. Same list semantics as every other rule here:
    # an ABSENT key is no restriction (every existing field keeps behaving exactly
    # as it does today, zero migration), while a PRESENT key restricts.
    #
    # ⚠ The two absences are NOT the same, and getting them backwards is the whole
    # trap. Absent KEY = the field has no workflow, anything goes. Present key with
    # an empty list = a workflow that permits nothing, which is a read-only stage
    # field -- the maintainer rejected "no rules = anyone may move anywhere" for the widget
    # (T1531) and that reading now reaches the server too. So an empty list is
    # DROPPED here rather than stored: storing it would mean "nobody may ever move
    # this record", which no designer reaches by deleting their last rule -- they
    # reach it by not having configured one yet.
    #
    # `role` is clamped to the opaque pool (or '*' = any role); `from` and `to` are
    # OPTION TITLES, which are free text owned by the tenant, so they are stripped
    # and otherwise left alone -- the server resolves them against the live option
    # list at write time, where a renamed or deleted option is visible. `to` is
    # required: a rule with no destination is not a rule.
    #
    # It lives on the FIELD, not on the widget, because the write boundary is per
    # FIELD (KL-589 / T1367: a gate on a widget guards the button, not the data).
    # The Stages widget READS this -- one source, two editors (Edit field… and the
    # widget's setup chapter both write here). That reverses T1699 by the maintainer's
    # decision of 2026-09-19 (T1750 pt 6).
    _tr = out.get("transitions")
    if not isinstance(_tr, list):
        out.pop("transitions", None)
        return
    seen, rules = set(), []
    for _r in _tr:
        if not isinstance(_r, dict):
            continue
        _to = _r.get("to")
        if not isinstance(_to, str) or not _to.strip():
            continue                                   # no destination = not a rule
        _role = _r.get("role")
        _role = _role.strip() if isinstance(_role, str) else "*"
        if _role != "*" and _role != TRANSITION_AUTOMATION and _role not in _POOL:
            continue                                   # an unknown slot would gate nothing, silently
        _from = _r.get("from")
        _from = _from.strip() if isinstance(_from, str) else "*"
        _key = (_role, _from or "*", _to.strip())
        if _key in seen:
            continue
        seen.add(_key)
        rules.append({"role": _key[0], "from": _key[1], "to": _key[2]})
    if rules:
        out["transitions"] = rules
    else:
        out.pop("transitions", None)


def _rule_select_style(out):
    # T981: selectStyle -- GLOBAL presentation overlay that renders a FORMULA
    # field's TEXT result as a coloured select chip (Airtable's "Formatting ->
    # Single select" on a formula field, which Baserow has no equivalent for:
    # it exposes formatting only for number/date formula results). Shape:
    #   {"options": [{"value": str, "color": str}], "fallback": str}
    # `color` is a Baserow option colour NAME (BR_HEX vocabulary) so the chip is
    # identical to a native single select; `fallback` names the option shown when
    # the formula output matches none of them (INCLUDING the empty string --
    # exactly Airtable's "if the output doesn't match any predefined options").
    # Kept lenient on the colour (unknown names fall back to neutral in the
    # renderer). Dropped whole when no valid option survives == plain text, which
    # is the pre-T981 behaviour for every formula field. The field stays TEXT for
    # filters / sorting / grouping -- this is presentation only.
    _ss = out.get("selectStyle")
    if isinstance(_ss, dict):
        _opts, _seen = [], set()
        for _o in (_ss.get("options") if isinstance(_ss.get("options"), list) else []):
            if not isinstance(_o, dict):
                continue
            _v = _o.get("value")
            if not isinstance(_v, str) or not _v.strip():
                continue
            _v = _v.strip()
            if _v in _seen:
                continue          # first wins: a duplicate value could never match twice
            _seen.add(_v)
            _e = {"value": _v}
            _c = _o.get("color")
            if isinstance(_c, str) and _c.strip():
                _e["color"] = _c.strip()
            _opts.append(_e)
            if len(_opts) >= 50:
                break
        if _opts:
            _clean = {"options": _opts}
            _fb = _ss.get("fallback")
            # fallback must name one of the surviving options -- a dangling name
            # would render an empty chip nobody configured.
            if isinstance(_fb, str) and _fb.strip() in _seen:
                _clean["fallback"] = _fb.strip()
            out["selectStyle"] = _clean
        else:
            out.pop("selectStyle", None)
    else:
        out.pop("selectStyle", None)


def _rule_webhook_silent(out):
    # Silent webhook (formula-button fields): when true, a click fires the
    # button's URL in the background (POST /api/actions/fire-url, host-allowlisted)
    # instead of opening a new tab. Boolean; kept only when True, absence == open
    # in a new tab (native behaviour). Type-agnostic here (only meaningful for a
    # FormulaButton, but normalized generically like the other booleans).
    if out.get("webhookSilent") is True:
        out["webhookSilent"] = True
    else:
        out.pop("webhookSilent", None)


# T2266: dateAllowance -- GLOBAL per-field rule for the PANEL date picker on a
# date field (frontend utils/dateAllowance.js):
#   "future" (from tomorrow) | "today_future" | "today" | "today_past" | "past"
#   (until yesterday). Absence == any date (default, nothing changes).
# UI ONLY by design: API / connector / n8n writes are NOT validated here or in
# validate.py, so automations keep writing any date. An existing value stays.
# The first cut of T2266 (never on LIVE) wrote pastDates = "block_today" | "block";
# it is read as an ALIAS and migrated here, so every normalised entry carries only
# dateAllowance (a valid dateAllowance wins over a legacy pastDates).
DATE_ALLOWANCE_MODES = ("future", "today_future", "today", "today_past", "past")
LEGACY_PAST_DATES = {"block_today": "future", "block": "today_future"}
PAST_DATES_MODES = tuple(LEGACY_PAST_DATES)   # legacy values the PUT still accepts


def _rule_date_allowance(out):
    legacy = LEGACY_PAST_DATES.get(out.pop("pastDates", None))
    if out.get("dateAllowance") in DATE_ALLOWANCE_MODES:
        return
    out.pop("dateAllowance", None)
    if legacy:
        out["dateAllowance"] = legacy


_ENTRY_RULES = (
    _rule_labels,
    _rule_display_as_url,
    _rule_display_field_id,
    _rule_role_access,
    _rule_range,
    _rule_unique_required,
    _rule_sort_alphabetically,
    _rule_location,
    _rule_checklist,
    _rule_render_mode,
    _rule_max_files,
    _rule_file_sizes,
    _rule_icon_styles,
    _rule_progress,
    _rule_default_value,
    _rule_ai_fill,
    _rule_link_filter,
    _rule_allow_add_linked,
    _rule_allow_add_options,
    _rule_add_roles,
    _rule_edit_roles,
    _rule_transitions,
    _rule_select_style,
    _rule_webhook_silent,
    _rule_date_allowance,
)

# T2116: every key a rule above handles -- the vocabulary an AI proposal
# (proposal.py field_meta.save) may name. The normaliser itself stays additive
# (an unknown key is kept for forward compat); a PROPOSAL naming one is refused,
# because a key no renderer reads is a setting that silently does nothing.
# test_field_meta_normalise.py asserts this equals the keys the rules touch, so
# a new rule without a line here fails the build.
# T2473 (R2-41): settings only a PERSON changes, in the panel -- who may see, edit or
# add on the field, the AI fill (it spends money) and whether a button's webhook runs silently. Field
# settings have no draft, so a proposal or a token would change them on LIVE at once.
# T2476: `transitions` too -- the stage workflow names roles (the maintainer's decision 2026-12-19).
HUMAN_ONLY_KEYS = frozenset(("roleAccess", "editRoles", "addRoles", "ai_fill", "webhookSilent", "transitions"))

KNOWN_ENTRY_KEYS = frozenset((
    "displayLabel", "linkReplacementText", "displayAsUrl", "displayFieldId",
    "roleAccess", "range", "unique", "required", "uniqueLoose",
    "sortAlphabetically", "location", "checklist", "render_mode", "maxFiles", "maxFileMb", "maxTotalMb",
    "checkboxStyle", "ratingStyle", "defaultValue", "ai_fill", "linkFilter",
    "allowAddLinked", "addLinkedFormId", "allowAddOptions", "addRoles",
    "editRoles", "transitions", "selectStyle", "webhookSilent",
    "progressStart", "progressEnd", "progressMax",
    "dateAllowance", "pastDates",
))

# T2116: the Baserow field types a key APPLIES to; a key absent here applies to
# any type. Not a new rule: it is what the field editor already enforces when it
# saves (frontend fieldEditor/fieldMetaBuild.applyFieldMetaEntry and
# useFieldSave.js -- `type === 'link_row' && ...` etc.), lifted here so the
# server can refuse an AI proposal that sets a key the editor would never write
# for that type (e.g. `location` on a number field).
KEY_FIELD_TYPES = {
    "location": ("text", "long_text"),
    "checklist": ("long_text",),
    "displayAsUrl": ("text",),
    "linkReplacementText": ("url", "formula", "text"),
    "displayFieldId": ("link_row",),
    "linkFilter": ("link_row",),
    "allowAddLinked": ("link_row",),
    "addLinkedFormId": ("link_row",),
    "allowAddOptions": ("single_select", "multiple_select"),
    "addRoles": ("single_select", "multiple_select", "link_row"),
    "checkboxStyle": ("boolean",),
    "ratingStyle": ("rating",),
    "render_mode": ("long_text",),
    "maxFiles": ("file",),
    "maxFileMb": ("file",),
    "maxTotalMb": ("file",),
    "selectStyle": ("formula",),
    "dateAllowance": ("date",),
    "pastDates": ("date",),
}


def merge_entry_patch(entry, patch):
    """One field's overlay with `patch` laid over it: a key set to None is
    REMOVED, any other value replaces. The shape field_meta.save writes (T2116)
    and the shape its undo writes back -- one merge for both, here and in the
    executors (proposalApply.js, the connector's builder.py)."""
    out = dict(entry or {})
    for k, v in (patch or {}).items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def _norm_field_meta_entry(entry):
    """One field's overlay -> normalized dict (additive: unknown keys kept
    verbatim for forward compat). Known keys are dropped when empty/invalid,
    because absence == default behaviour. Returns None when nothing remains."""
    if not isinstance(entry, dict):
        return None
    out = dict(entry)
    for _rule in _ENTRY_RULES:
        _rule(out)
    return out if out else None

def normalize_field_meta(cfg, table_id=None):
    """Partial / legacy field-meta -> canonical envelope (additive, idempotent
    via _v). Field keys are coerced to STRING "field_XXXX": canonical keys
    pass through, bare-digit keys are prefixed ("8473" -> "field_8473" --
    JSON object keys are always strings), anything else is dropped. Returns
    a new dict."""
    if not isinstance(cfg, dict):
        cfg = {}
    cfg = dict(cfg)
    cfg["_v"] = FIELD_META_VERSION
    if table_id is not None:
        try:
            cfg["tableId"] = int(table_id)
        except (TypeError, ValueError):
            pass
    elif "tableId" in cfg:
        try:
            cfg["tableId"] = int(cfg["tableId"])
        except (TypeError, ValueError):
            pass
    fields = cfg.get("fields")
    out = {}
    if isinstance(fields, dict):
        for key, entry in fields.items():
            k = str(key)
            if _DIGIT_KEY_RE.match(k):
                k = "field_" + k
            if not _FIELD_KEY_RE.match(k):
                continue
            norm = _norm_field_meta_entry(entry)
            if norm is not None:
                out[k] = norm
    cfg["fields"] = out
    return cfg


def validate_field_meta(cfg):
    """Lenient structural validation for the PUT write path. Returns list of
    error strings (empty = ok)."""
    errs = []
    if not isinstance(cfg, dict):
        return ["field meta config must be a JSON object"]
    fields = cfg.get("fields", {})
    if not isinstance(fields, dict):
        return ["'fields' must be an object"]
    for key, entry in fields.items():
        label = f"fields['{key}']"
        if not isinstance(key, str) or not _FIELD_KEY_RE.match(key):
            errs.append(f"{label} key must be a string 'field_<id>'")
        if not isinstance(entry, dict):
            errs.append(f"{label} must be an object")
            continue
        for k in ("displayLabel", "linkReplacementText"):
            if k in entry and not isinstance(entry[k], str):
                errs.append(f"{label}.{k} must be a string")
        if "displayFieldId" in entry and not isinstance(entry["displayFieldId"], str):
            errs.append(f"{label}.displayFieldId must be a string")   # T22
        if "displayAsUrl" in entry and not isinstance(entry["displayAsUrl"], bool):
            errs.append(f"{label}.displayAsUrl must be a boolean")   # T175
        if "roleAccess" in entry:
            ra = entry["roleAccess"]
            if not isinstance(ra, list):
                errs.append(f"{label}.roleAccess must be a list")
            else:
                bad = [str(r) for r in ra if not isinstance(r, str) or r not in _POOL]
                if bad:
                    errs.append(f"{label}.roleAccess unknown roles: " + ", ".join(bad))
        if "range" in entry:
            rng = entry["range"]
            if not isinstance(rng, dict):
                errs.append(f"{label}.range must be an object")
            else:
                for end in ("min", "max"):
                    if end in rng and not _is_number(rng[end]):
                        errs.append(f"{label}.range.{end} must be a number")
                if (_is_number(rng.get("min")) and _is_number(rng.get("max"))
                        and rng["min"] > rng["max"]):
                    errs.append(f"{label}.range min > max")
        for flag in ("unique", "required", "sortAlphabetically", "uniqueLoose"):   # E18-S4 / S10 / T2077
            if flag in entry and not isinstance(entry[flag], bool):
                errs.append(f"{label}.{flag} must be a boolean")
        if "dateAllowance" in entry and entry["dateAllowance"] not in DATE_ALLOWANCE_MODES:   # T2266
            errs.append(f"{label}.dateAllowance must be one of: " + ", ".join(DATE_ALLOWANCE_MODES))
        if "pastDates" in entry and entry["pastDates"] not in PAST_DATES_MODES:   # T2266 legacy alias
            errs.append(f"{label}.pastDates must be one of: " + ", ".join(PAST_DATES_MODES))
        if "maxFiles" in entry:   # T26
            mf = entry["maxFiles"]
            if isinstance(mf, bool) or not isinstance(mf, int) or mf < 1:
                errs.append(f"{label}.maxFiles must be a positive integer")
        for mk in ("maxFileMb", "maxTotalMb"):   # T2705
            if mk in entry:
                mv = entry[mk]
                if isinstance(mv, bool) or not isinstance(mv, int) or mv < 1:
                    errs.append(f"{label}.{mk} must be a positive integer")
        _one, _all = entry.get("maxFileMb"), entry.get("maxTotalMb")
        if isinstance(_one, int) and isinstance(_all, int) and 1 <= _all < _one:
            errs.append(f"{label}.maxTotalMb must not be smaller than maxFileMb")
        for sk in ("checkboxStyle", "ratingStyle"):    # E18-S9
            if sk in entry:
                sv = entry[sk]
                if not isinstance(sv, dict):
                    errs.append(f"{label}.{sk} must be an object")
                else:
                    for p in ("icon", "color"):
                        if p in sv and not isinstance(sv[p], str):
                            errs.append(f"{label}.{sk}.{p} must be a string")
        if "selectStyle" in entry:   # T981
            ss = entry["selectStyle"]
            if not isinstance(ss, dict):
                errs.append(f"{label}.selectStyle must be an object")
            else:
                opts = ss.get("options")
                if not isinstance(opts, list) or not opts:
                    errs.append(f"{label}.selectStyle.options must be a non-empty list")
                else:
                    for o in opts:
                        if not isinstance(o, dict) or not isinstance(o.get("value"), str) or not o["value"].strip():
                            errs.append(f"{label}.selectStyle.options entries need a non-empty string 'value'")
                            break
                        if "color" in o and not isinstance(o["color"], str):
                            errs.append(f"{label}.selectStyle.options[].color must be a string")
                            break
                if "fallback" in ss and not isinstance(ss["fallback"], str):
                    errs.append(f"{label}.selectStyle.fallback must be a string")
        if "ai_fill" in entry:   # T24
            af = entry["ai_fill"]
            if not isinstance(af, dict):
                errs.append(f"{label}.ai_fill must be an object")
            else:
                if "source" in af and not isinstance(af["source"], dict):
                    errs.append(f"{label}.ai_fill.source must be an object")
                if "prompt" in af and not isinstance(af["prompt"], str):
                    errs.append(f"{label}.ai_fill.prompt must be a string")
                if "model" in af and not isinstance(af["model"], str):
                    errs.append(f"{label}.ai_fill.model must be a string")
        if "linkFilter" in entry and not isinstance(entry["linkFilter"], dict):
            errs.append(f"{label}.linkFilter must be an object")   # T101
        if "allowAddLinked" in entry and not isinstance(entry["allowAddLinked"], bool):
            errs.append(f"{label}.allowAddLinked must be a boolean")   # T101
        if "addLinkedFormId" in entry and not isinstance(entry["addLinkedFormId"], str):
            errs.append(f"{label}.addLinkedFormId must be a string")   # T101
        if "allowAddOptions" in entry and not isinstance(entry["allowAddOptions"], bool):
            errs.append(f"{label}.allowAddOptions must be a boolean")   # T101-S2
        if "addRoles" in entry:   # T101-S2
            arr = entry["addRoles"]
            if not isinstance(arr, list):
                errs.append(f"{label}.addRoles must be a list")
            else:
                bad = [str(r) for r in arr if not isinstance(r, str) or r not in _POOL]
                if bad:
                    errs.append(f"{label}.addRoles unknown roles: " + ", ".join(bad))
        if "editRoles" in entry:   # T112
            err_ = entry["editRoles"]
            if not isinstance(err_, list):
                errs.append(f"{label}.editRoles must be a list")
            else:
                bad = [str(r) for r in err_ if not isinstance(r, str) or r not in _POOL]
                if bad:
                    errs.append(f"{label}.editRoles unknown roles: " + ", ".join(bad))
    return errs


