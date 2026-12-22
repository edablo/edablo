// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PdfNameField.jsx
// A text input for a PDF file name, with a dropdown that INSERTS values at the
// cursor. T763 S1.
//
// The point is that nobody types a format string and nobody sees an id. You pick
// "Year" and a year lands where the caret was; you type whatever separators you
// like around it. What the INPUT shows is the field's NAME -- "{OfferNumber}" --
// while what gets STORED is "{field_9161}", keyed by id so renaming the column in
// Baserow never breaks a template (Key learnings: field-ID keying). The two are
// mapped on the way in and on the way out, right here.
//
// The resolver that renders these for real lives on the server
// (backend/pdf_name_tokens.py); this component only writes the template and
// previews it.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import SmartPortal from './SmartPortal';
// T1331: the standard search stack -- the same matcher and the same menu
// primitives SearchableSelect uses, rather than a fourth private dropdown.
import { MenuSurface, MenuItem, MenuLabel, MenuNote, MenuSeparator } from './MenuPrimitives';
import { matches } from '../utils/textFold';
import { SEARCH_MIN } from './FieldPrimitives';
import useEscapeKey from '../hooks/useEscapeKey';
import { getBrFields, getBrRow } from '../api/baserow';
import { getPageActions } from '../state/pageActions';
import { cellText } from '../utils/cellText';

// Presets, so a designer never writes a format by hand. Values mirror the closed
// format set the server accepts (pdf_name_tokens._FORMATS).
const DATE_TOKENS = [
  { token: '{today}', label: 'Date stamp', hint: '2026-07-31' },
  { token: '{now}', label: 'Date + time stamp', hint: '2026-07-31 16-09' },
  { token: '{today:YYYY}', label: 'Year', hint: '2026' },
  { token: '{today:MM}', label: 'Month', hint: '07' },
  { token: '{today:MMM}', label: 'Month, short name', hint: 'Jul' },
  { token: '{today:DD}', label: 'Day', hint: '31' },
  { token: '{now:HH}', label: 'Hour', hint: '16' },
  { token: '{now:mm}', label: 'Minute', hint: '09' },
  { token: '{now:ss}', label: 'Second', hint: '04' },
];

// A date FIELD narrows the same way, offered as chips so the colon stays hidden.
const FIELD_DATE_PARTS = [
  { suffix: '', label: 'full' },
  { suffix: ':YYYY', label: 'year' },
  { suffix: ':MM', label: 'month' },
  { suffix: ':DD', label: 'day' },
];

const RESERVED = new Set(['today', 'now', 'record', 'section', 'view']);
const ANY_TOKEN = /\{([^{}:]+)(?::([^{}]*))?\}/g;

const isDateField = (f) => /date/i.test(String(f?.uidt || f?.type || f?.model || ''));
const fieldLabel = (f) => String(f?.title || f?.name || f?.column_name || f?.id || '');
// The endpoint returns ids ALREADY prefixed ("field_9161"). Composing
// '{field_' + f.id + '}' produced "{field_field_9161}", which matched nothing
// server-side and printed literally. Normalise once, here.
const fieldNum = (f) => String(f?.id ?? '').replace(/^field_/, '');

function two(n) { return String(n).padStart(2, '0'); }

function dateParts(d) {
  return {
    YYYY: String(d.getFullYear()), YY: String(d.getFullYear()).slice(2),
    MM: two(d.getMonth() + 1), MMM: d.toLocaleString('en', { month: 'short' }),
    DD: two(d.getDate()), HH: two(d.getHours()), mm: two(d.getMinutes()), ss: two(d.getSeconds()),
  };
}

function renderDate(name, fmt) {
  const d = new Date();
  const map = dateParts(d);
  if (!fmt) {
    const date = d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate());
    return name === 'now' ? date + ' ' + two(d.getHours()) + '-' + two(d.getMinutes()) : date;
  }
  return fmt.split(/([^A-Za-z]+)/).map(p => (map[p] !== undefined ? map[p] : (/^[A-Za-z]+$/.test(p) ? '' : p))).join('');
}

export default function PdfNameField({
  value, onChange, label, placeholder, extension = '.pdf',   // T2385: preview suffix (CSV/XLSX is no PDF)
  tableId = null,          // record scopes only -> the Fields group
  rowId = null,            // T763 S3: the record on screen -> a REAL preview
  names = null,            // {record, section, view} for the preview
  inheritName = null,      // what an EMPTY field falls back to (section / view name)
  inheritsRecord = false,  // ...or the record's own name, read off the row below
  // T839: which name tokens this scope can actually RESOLVE. null = the full set
  // (every scope that existed before). A widget-scope export is N rows, so
  // {record} has no value there and offering it would promise a name the file
  // never gets -- an empty token disappears together with its separator.
  allowTokens = null,
  dense = false,
}) {
  const inputRef = useRef(null);
  const btnRef = useRef(null);
  const caret = useRef(null);
  const [open, setOpen] = useState(false);
  const [fields, setFields] = useState([]);
  const [expanded, setExpanded] = useState(null);
  const [query, setQuery] = useState('');
  const searchRef = useRef(null);
  const [text, setText] = useState('');      // DISPLAY form (names, not ids)
  const [row, setRow] = useState(null);     // the record the preview samples
  useEscapeKey(() => setOpen(false), open);
  // Same open-behaviour as SearchableSelect: the query never survives a reopen,
  // and the caret lands in the search box so typing filters immediately.
  useEffect(() => {
    if (!open) { setQuery(''); setExpanded(null); return; }
    const t = setTimeout(() => searchRef.current?.focus(), 50);
    return () => clearTimeout(t);
  }, [open]);

  // Fetched on mount, not on menu-open: the input has to render names from the
  // first paint, otherwise a saved template shows raw ids until someone happens
  // to open the dropdown. getBrFields is schema-cached, so this is nearly free.
  useEffect(() => {
    if (!tableId) { setFields([]); return; }
    let alive = true;
    getBrFields(tableId)
      .then(r => { if (alive) setFields(Array.isArray(r?.fields) ? r.fields : []); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);

  // T763 S3: these settings are configured WHILE a record is open -- the toolbar
  // popover, a section of the record being viewed, a master-detail with a row
  // selected. So the preview can show what the name will really be, for that
  // record, instead of echoing field names back. It is an EXAMPLE, not the name:
  // the setting applies to every record, which the caption under the input says.
  // Fetched only when a field token is actually present.
  useEffect(() => {
    if (!tableId || rowId == null) { setRow(null); return; }
    let alive = true;
    getBrRow(tableId, rowId)
      // getBrRow is a limit=1 read of the ROWS endpoint, so the answer is the
      // usual {list:[row]} envelope -- unwrapping it as `.row` silently handed
      // the envelope itself to the preview, where every field lookup missed and
      // came out empty. Which looked exactly like "field tokens don't resolve".
      .then(r => { if (alive) setRow((r && Array.isArray(r.list) ? r.list[0] : (r && r.row) || null) || null); })
      .catch(() => { if (alive) setRow(null); });
    return () => { alive = false; };
  }, [tableId, rowId]);

  // id -> field and lowercased name -> field, the two directions of the mapping.
  const byId = {};
  const byName = {};
  fields.forEach(f => {
    byId[fieldNum(f)] = f;
    const n = fieldLabel(f).trim().toLowerCase();
    if (n && !(n in byName)) byName[n] = f;      // first wins on a duplicate name
  });

  const toDisplay = useCallback((stored) => String(stored || '').replace(ANY_TOKEN, (m, name, fmt) => {
    const key = String(name).trim();
    if (!key.startsWith('field_')) return m;
    const f = byId[key.slice(6)];
    return f ? '{' + fieldLabel(f) + (fmt ? ':' + fmt : '') + '}' : m;
  }), [fields]);   // eslint-disable-line react-hooks/exhaustive-deps

  const toStored = useCallback((shown) => String(shown || '').replace(ANY_TOKEN, (m, name, fmt) => {
    const key = String(name).trim();
    if (RESERVED.has(key) || key.startsWith('field_')) return m;
    const f = byName[key.toLowerCase()];
    return f ? '{field_' + fieldNum(f) + (fmt ? ':' + fmt : '') + '}' : m;
  }), [fields]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the display in step with the stored value -- on first render, on a
  // layout switch, and (the case that bit) once the field names ARRIVE. The old
  // guard compared toStored(display) with the stored value and skipped when they
  // matched -- but "{field_8605}" round-trips to itself, so a template rendered
  // before the schema landed stayed as raw ids forever. Re-derive whenever the
  // value or the schema changes, and never while the user is typing into it.
  const fieldSig = fields.map(f => f.id).join(',');
  useEffect(() => {
    if (document.activeElement === inputRef.current) return;
    setText(toDisplay(value));
  }, [value, fieldSig]);   // eslint-disable-line react-hooks/exhaustive-deps

  const push = (shown) => { setText(shown); onChange?.(toStored(shown)); };

  const insert = (displayToken) => {
    const el = inputRef.current;
    const pos = caret.current == null ? text.length : caret.current;
    const next = text.slice(0, pos) + displayToken + text.slice(pos);
    push(next);
    setOpen(false);
    setExpanded(null);
    // Caret lands after what was inserted, so several values can be placed in a
    // row without reaching for the mouse in between.
    requestAnimationFrame(() => {
      if (!el) return;
      el.focus();
      const at = pos + displayToken.length;
      caret.current = at;
      try { el.setSelectionRange(at, at); } catch { /* ignore */ }
    });
  };

  const rememberCaret = (e) => { caret.current = e.target.selectionStart; };

  // The record's own name: its primary field -- the same rule the server uses
  // for {record} and for an inherited file name. Shared by the token below and
  // by the empty-field preview.
  // T1290: read the `primary` flag instead of assuming position 0. The schema
  // list is no longer Baserow's raw field order but the table's own (its default
  // Raw Data view), so "first in the list" stopped being a synonym for "primary"
  // the moment an owner could drag columns. Same guard the other consumers of
  // this list already use (RowPickerPopover, Chart, Pivot).
  const recordStem = () => {
    if (!row || !fields.length) return '';
    const pf = fields.find(f => f.primary) || fields[0];
    return cellText(row[fieldLabel(pf)]).trim();
  };

  // T825: {record} / {section} / {view} used to be read from `names` ALONE -- a
  // prop no host ever passed (the section inspector and Page actions never had
  // one; OverlayToolbarSettings declared `pdfNames` and RecordLayoutModal never
  // filled it). All three rendered empty, which emptied the whole preview and
  // made the line below disappear. Resolve them the way the EXPORT resolves
  // them instead: the host's names first, then the scope's own name (composed by
  // PdfSettingsBlock), then the same page-actions store PdfButton reads viewLabel
  // from -- so the preview and the body sent to /api/pdf cannot drift apart.
  const nameFor = (key) => {
    const given = String(names?.[key] || '').trim();
    if (given) return given;
    if (key === 'view') {
      try { return String(getPageActions()?.viewLabel || '').trim(); } catch { return ''; }
    }
    if (key === 'record') return recordStem();
    return '';
  };

  // T825: the preview has to be the FILE NAME, not a loose rendering of the
  // template -- "Wrona Tomasz Rejestr czasu pracy View 1" under a field that
  // produced "Wrona_Tomasz.pdf" is a preview nobody can trust. Two server
  // rules are mirrored below and BOTH have to stay in step with their originals:
  //   collapseHoles -- pdf_name_tokens._collapse_holes: a value-less token goes
  //     away together with ONE adjacent separator (the one before it wins), so
  //     "Oferta_{empty}-2026" reads "Oferta_2026", never "Oferta_-2026".
  //   toFileName -- router_export._safe_filename: unsafe characters and every run
  //     of whitespace become underscores, the stem is capped at 80, extension
  //     appended. Diacritics survive (the endpoint sends RFC 5987 filename*).
  const HOLE = '\u0000';
  const collapseHoles = (raw) => {
    let out = String(raw);
    const pat = /([\s_.\-]*)\u0000([\s_.\-]*)/;
    while (out.indexOf(HOLE) !== -1) {
      const m = pat.exec(out);
      if (!m) { out = out.split(HOLE).join(''); break; }
      const atEdge = m.index === 0 || (m.index + m[0].length) === out.length;
      const keep = atEdge ? '' : (m[1].slice(0, 1) || m[2].slice(0, 1) || '');
      out = out.slice(0, m.index) + keep + out.slice(m.index + m[0].length);
    }
    return out.trim();
  };
  const toFileName = (stem) => {
    const s = String(stem || '')
      .replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '_')
      .replace(/\s+/g, '_')
      .replace(/^_+|_+$/g, '')
      .slice(0, 80) || 'export';
    return s + extension;
  };

  // The line under the input: dates against the real clock, names as the export
  // will resolve them, and a field sampled off the record on screen (its NAME
  // when there is no record to sample). A name that resolves to nothing renders
  // as NOTHING rather than as itself: pdf_name_tokens drops an empty token along
  // with one separator, so echoing "{view}" back would promise a file name that
  // will never exist.
  let sampled = false;
  const previewStem = collapseHoles(String(text || '').replace(ANY_TOKEN, (m, name, fmt) => {
    const key = String(name).trim();
    if (key === 'today' || key === 'now') return renderDate(key, fmt);
    if (RESERVED.has(key)) {
      const val = nameFor(key);
      if (val && key === 'record' && !String(names?.record || '').trim()) sampled = true;
      return val || HOLE;
    }
    const f = byName[key.toLowerCase()] || byId[key.replace(/^field_/, '')];
    // A FIELD token whose column is gone (deleted after the template was saved)
    // is a hole, not literal text -- pdf_name_tokens matches `field_<id>` and
    // treats an unresolvable one as empty, "so a typo does not end up in a file
    // name a customer receives". Anything that is not a token the server knows
    // (`{draft}`, a stray brace) it never matches at all, so that stays as typed.
    if (!f) return key.startsWith('field_') ? HOLE : m;
    if (row) {
      // Empty on THIS record disappears with its separator, exactly as the file
      // name will -- so the rule is visible here rather than a surprise later.
      const raw = cellText(row[fieldLabel(f)]);
      if (raw) { sampled = true; return String(raw); }
      return HOLE;
    }
    return fieldLabel(f);
  }));
  const preview = previewStem ? toFileName(previewStem) : '';

  // T763: an EMPTY field is not "nothing to preview" -- it promises "<name> +
  // timestamp", and a promise is exactly what is worth showing. Composed the way
  // the server composes it (router_pdf._inherited_base): the record's own name --
  // its primary field, which is the first one the schema lists -- in a record
  // scope, otherwise the section's or the view's name from the host.
  // T825: a template that resolves to NOTHING lands here too, because the server
  // reads an empty result as "inherit" -- so this IS the name the file will get,
  // and showing it beats the old behaviour, where the line vanished and looked
  // like the preview itself had broken.
  const inheritedName = (() => {
    let stem = String(inheritName || '').trim();
    if (inheritsRecord) stem = recordStem() || stem;
    const d = new Date();
    const stamp = d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate())
      + '_' + two(d.getHours()) + '-' + two(d.getMinutes());
    return toFileName((stem ? stem + '_' : '') + stamp);
  })();

  // Typed something, got nothing back: say so, instead of quietly showing the
  // inherited name as if the tokens had worked.
  const wroteNothing = !!String(text || '').trim() && !preview;

  // T1331: one query filters all three groups. A group whose matches are all
  // gone hides its own header too, so the menu never shows an empty heading.
  const NAME_TOKENS = [['{record}', 'Record name'], ['{section}', 'Section name'], ['{view}', 'View name'], ['{widget}', 'Widget name']]
    .filter(([tok]) => !allowTokens || allowTokens.includes(tok));
  const q            = query.trim();
  const shownFields  = tableId != null ? fields.filter(f => matches(fieldLabel(f), q)) : [];
  const shownDates   = DATE_TOKENS.filter(t => matches(`${t.label} ${t.hint || ''}`, q));
  const shownNames   = NAME_TOKENS.filter(([, lab]) => matches(lab, q));
  // Count what the menu WOULD show unfiltered: the threshold is a property of
  // the list, not of the current query, or the field would vanish mid-search.
  const totalItems   = (tableId != null ? fields.length : 0) + DATE_TOKENS.length + NAME_TOKENS.length;
  const showSearch   = totalItems >= SEARCH_MIN;
  const nothingShown = !!q && !shownFields.length && !shownDates.length && !shownNames.length;

  return (
    <div className={dense ? 'px-3 py-1 space-y-1' : 'py-1 space-y-1'}>
      {label && <span className="text-2xs text-fg-faint">{label}</span>}
      <div className="flex items-center gap-1">
        <input
          ref={inputRef}
          type="text"
          value={text}
          placeholder={placeholder}
          onChange={(e) => { caret.current = e.target.selectionStart; push(e.target.value); }}
          onKeyUp={rememberCaret}
          onClick={rememberCaret}
          onBlur={rememberCaret}
          className="flex-1 min-w-0 text-xs px-2.5 py-1.5 border border-line rounded-lg focus:outline-none focus:border-accent"
        />
        <button ref={btnRef} type="button" title="Insert a value"
          onClick={() => setOpen(o => !o)}
          className="shrink-0 p-1.5 rounded-lg border border-line text-fg-muted hover:bg-surface-2 hover:text-fg transition-colors">
          <Plus size={14} />
        </button>
      </div>

      <p className="text-2xs text-fg-faint leading-snug break-all">
        {preview || inheritedName}
        {sampled && <span className="opacity-70"> · for the record on screen</span>}
        {wroteNothing && <span className="opacity-70"> · nothing to substitute, so the name is inherited</span>}
      </p>

      {open && (
        <SmartPortal anchor={btnRef.current} placement="bottom-end" onClose={() => setOpen(false)} zIndex={10000}>
          <MenuSurface style={{ minWidth: 240 }}>
            {/* T1331: the app's standard search, not a fourth hand-rolled one.
                `matches` folds diacritics and splits the query on spaces, which
                matters because these labels are the tenant's own ("Imie i
                nazwisko") and a reader typing without Polish marks is not making
                a typo. SEARCH_MIN is the same threshold the rest of the app uses
                to decide a list needs searching at all -- below it the field
                would be furniture. The input sits OUTSIDE the scrolling area so
                it stays put while the list moves under it. */}
            {showSearch && (
              <div className="px-2 pb-1">
                <input
                  ref={searchRef}
                  type="text"
                  value={query}
                  placeholder="Search values…"
                  onChange={(e) => setQuery(e.target.value)}
                  className="w-full text-xs px-2 h-7 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"
                />
              </div>
            )}
            <div style={{ maxHeight: 320, overflowY: 'auto' }}>
            {tableId != null && !!shownFields.length && (
              <>
                <MenuLabel>Record fields</MenuLabel>
                {shownFields.map(f => (
                  <div key={f.id}>
                    <MenuItem
                      active={expanded === f.id}
                      right={isDateField(f) ? 'date' : undefined}
                      onClick={() => (isDateField(f) ? setExpanded(e => (e === f.id ? null : f.id)) : insert('{' + fieldLabel(f) + '}'))}
                    >
                      {fieldLabel(f)}
                    </MenuItem>
                    {expanded === f.id && (
                      <div className="flex flex-wrap gap-1 px-3 pb-1.5">
                        {FIELD_DATE_PARTS.map(p => (
                          <button key={p.label} type="button"
                            onClick={() => insert('{' + fieldLabel(f) + p.suffix + '}')}
                            className="px-2 py-0.5 rounded-lg border border-line text-2xs text-fg-muted hover:bg-surface-2 hover:text-fg">
                            {p.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
            {tableId != null && !fields.length && !query.trim() && <MenuNote>No fields</MenuNote>}

            {!!shownDates.length && (
              <>
                {tableId != null && !!shownFields.length && <MenuSeparator />}
                <MenuLabel>Date &amp; time</MenuLabel>
                {shownDates.map(t => (
                  <MenuItem key={t.token} right={t.hint} onClick={() => insert(t.token)}>{t.label}</MenuItem>
                ))}
              </>
            )}

            {!!shownNames.length && (
              <>
                {(!!shownFields.length || !!shownDates.length) && <MenuSeparator />}
                <MenuLabel>Names</MenuLabel>
                {shownNames.map(([tok, lab]) => (
                  <MenuItem key={tok} onClick={() => insert(tok)}>{lab}</MenuItem>
                ))}
              </>
            )}

            {nothingShown && <MenuNote>Nothing matches “{query.trim()}”</MenuNote>}
            </div>
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
