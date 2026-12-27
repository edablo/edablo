// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/CommonFields.jsx
// T81 S7 (AUD-13 finish): FRow + CommonFields relocated 1:1 from DisplayTabs.jsx
// into their own module so FieldWidgetDisplayCfg (split alongside) can import
// them without an import cycle through DisplayTabs. DisplayTabs re-exports
// CommonFields, so every existing importer keeps working unchanged.
// (One dead local dropped on the way: `aNO` in CommonFields was computed and
// never read.)
// i18n (T34 S2): builder-tenant chrome, namespace 'wcp'. FRow's `label` stays a
// free-form prop (callers pass their own, some already translated elsewhere).
import { useTranslation } from 'react-i18next';
import { F, FTA, IcoBtn, Ico, MiniSelect } from './PanelPrimitives';
import IconPickerButton from '../IconPicker';
import InlineMdInput from '../InlineMdInput';
import InlineMd from '../InlineMd';   // T2385: the preview shows the text as the widget will, not raw **bold**
import { useMemo, useRef, useState } from 'react';
import { tokenRefs, SUPPORTED_FNS, FN_HELP, lastValueTokenEnd, addFnToLastValue } from '../../utils/composeText';
import { collatorCompare } from '../../utils/sortingFns';
import { Trash2, CircleHelp } from 'lucide-react';
import { HEADING_OPTS } from '../../utils/textSizes';
import { useRecordTextAi, RecordTextAiHeader, RecordTextAiPanel } from './RecordTextAi';   // T2651

// Inline labelled row: uppercase label (fixed width, left) + control (right).
// Keeps single-choice pill groups compact and uniform -- 2-option rows share one
// pill width, 3-option rows split the same area into three, all right-aligned.
// Pills fill the remaining width (flex-1) so they never overflow the panel.
function FRow({label,children,labelW='w-24'}){
  return(
    <div className="flex items-center gap-2">
      <label className={'flex-shrink-0 text-xs font-medium text-fg-muted uppercase tracking-wide '+labelW}>{label}</label>
      <div className="flex-1 min-w-0">{children}</div>
    </div>
  );
}

// T1317: `tokenFields` = [{key:'field_N', title}] from the host that has a row
// (the record designer). When given, the description gets a field picker that
// inserts `{{field_N}}` at the caret plus a one-line function hint; page hosts
// pass nothing and see exactly what they saw before.
// T1329: `tokenPreview(text) -> composed text` from a host that has a sample
// record (the record designer); null elsewhere. Powers the live "Preview" line.
// T2651: `aiTableId` = the table of that row. With it (and tokenFields) the
// description gets "AI assist" and "Explain"; the answer is a proposal, composed
// for the open record by the same tokenPreview before anything is changed.
function CommonFields({c,ch,showLabelLayout=false,titlePlaceholder,tokenFields=null,tokenPreview=null,aiTableId=null,sizeOpts=HEADING_OPTS,titleModeDefault='visible'}){   // T2312: what the VIEW does with no stored key (utils/titleModeDefaults)   // T1946: sizeOpts -- the stat tile passes XS
  const [tokenHelp, setTokenHelp] = useState(false);
  // "Add function" appends to the LAST token that shows a value -- deterministic,
  // no caret arithmetic inside contentEditable. Disabled until there is one.
  // T2650: never to {{if}}, {{else}} or {{end}}; after a condition the last }} is {{end}}.
  const lastTokenAt = useMemo(() => lastValueTokenEnd(c.description), [c.description]);
  const addFn = (name) => {
    const meta = FN_HELP[name]; if (!meta || lastTokenAt < 0) return;
    ch({ description: addFnToLastValue(c.description, meta.insert) });
  };
  const preview = useMemo(() => {
    if (!tokenPreview) return null;
    const d = String(c.description ?? '');
    return d.includes('{{') ? tokenPreview(d) : null;
  }, [tokenPreview, c.description]);
  const descRef = useRef(null);
  const ai = useRecordTextAi({ tableId: aiTableId, text: c.description, onAccept: v => ch({ description: v }) });
  const aiOn = !!(tokenFields && aiTableId);
  const tokenOpts = useMemo(() => (tokenFields ?? [])
    .slice().sort((a,b)=>collatorCompare(a.title,b.title))
    .map(f=>({value:f.key,label:f.title})), [tokenFields]);
  // Refs the copy names that no field answers to -- by id or by title.
  const unknownRefs = useMemo(() => {
    if (!tokenFields) return [];
    const keys = new Set(tokenFields.map(f=>f.key));
    const titles = new Set(tokenFields.map(f=>f.title.toLowerCase()));
    return tokenRefs(`${c.title??''}\n${c.description??''}`)
      .filter(r => !keys.has(r) && !titles.has(r.toLowerCase()));
  }, [tokenFields, c.title, c.description]);
  const {t}=useTranslation('wcp');
  const sizes=sizeOpts;
  const aligns=[{v:'left',ico:Ico.alignL,t:t('commonFields.alignLeft')},{v:'center',ico:Ico.alignC,t:t('commonFields.alignCenter')},{v:'right',ico:Ico.alignR,t:t('commonFields.alignRight')}];
  const vis=[{v:'visible',ico:Ico.eye,t:t('commonFields.visible')},{v:'tooltip',ico:Ico.info,t:t('commonFields.tooltip')},{v:'off',ico:Ico.off,t:t('commonFields.hidden')}];
  // T269: the manual textarea autosize is gone -- the description control is a
  // contentEditable now (InlineMdInput) and grows with its content by itself.
  return(
    <div className="space-y-3">
      <F label={t('commonFields.title')}>
        <div className="flex items-start gap-1">
          <div className="flex items-center gap-0.5 flex-shrink-0 pt-1">
            <IconPickerButton currentIcon={c.titleIcon??null} onSelect={n=>ch({titleIcon:n})}/>
            {c.titleIcon&&<button onClick={()=>ch({titleIcon:null})} title={t('commonFields.removeIcon')} className="flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
          </div>
          <div className="flex-1 min-w-0">
            {/* `titlePlaceholder` (field widgets pass the live column name) turns an
                empty title into a GREY preview of what will actually render, so the
                three states read straight off the control: grey = inheriting the
                column name, black = a typed override, and clearing the box IS the
                reset back to inheriting. Falls back to the generic placeholder for
                widget types that have no upstream name to inherit. */}
            <FTA value={c.title} onChange={v=>ch({title:v})} placeholder={titlePlaceholder||t('commonFields.titlePlaceholder')} rows={2}/>
          </div>
        </div>
        <div className="flex items-center gap-1 mt-1">
          {sizes.map(s=>(<button key={s.value} onClick={()=>ch({headingSize:s.value})} className={'w-8 h-8 text-xs font-semibold rounded-lg border transition-colors '+((c.headingSize ?? 'sm')=== s.value?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.label}</button>))}
          <div className="w-px h-5 bg-surface-2 mx-0.5"/>
          {aligns.map(a=>(<IcoBtn key={a.v} ico={a.ico} active={(c.align ?? 'left')=== a.v} onClick={()=>ch({align:a.v})} title={a.t} sq/>))}
          <div className="w-px h-5 bg-surface-2 mx-0.5"/>
          {vis.map(v=>(<IcoBtn key={v.v} ico={v.ico} active={(c.titleMode ?? titleModeDefault)=== v.v} onClick={()=>ch({titleMode:v.v})} title={v.t} sq/>))}
        </div>
        {/* T2304: Top / Side is OPT-IN. Only the record field widget lays its label
            beside the value (FieldWidget reads labelLayout); every other host showed
            the two buttons and nothing read the key -- "position never worked in any
            widget" (tester #50). Offered where it does something, nowhere else. */}
        {showLabelLayout && (c.titleMode??titleModeDefault)!=='off' && (
          <div className="flex items-center gap-1 mt-1">
            {[{v:'stacked',l:t('commonFields.labelTop')},{v:'inline',l:t('commonFields.labelSide')}].map(({v,l})=>(
              <button key={v} onClick={()=>ch({labelLayout:v})}
                className={'h-8 px-2 text-xs font-semibold rounded-lg border transition-colors '+((c.labelLayout??'stacked')===v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}
              >{l}</button>
            ))}
          </div>
        )}
      </F>
      <F label={t('commonFields.description')} aux={aiOn ? <RecordTextAiHeader ai={ai}/> : null}>
        <div className="flex items-start gap-1">
          <div className="flex items-center gap-0.5 flex-shrink-0 pt-1">
            <IconPickerButton currentIcon={c.descriptionIcon??null} onSelect={n=>ch({descriptionIcon:n})}/>
            {c.descriptionIcon&&<button onClick={()=>ch({descriptionIcon:null})} title={t('commonFields.removeIcon')} className="flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
          </div>
          <div className="flex-1 min-w-0">
            {/* T269: WYSIWYG -- bold/italic show as bold/italic here and on the
                canvas; the stored value stays markdown (see utils/inlineMd.js). */}
            <InlineMdInput ref={descRef} value={c.description??''} onChange={v=>ch({description:v})}
              placeholder={t('commonFields.descriptionPlaceholder')} minHeight={72}/>
          </div>
        </div>
        {aiOn && <RecordTextAiPanel ai={ai} tokenPreview={tokenPreview}/>}
        {tokenFields && (
          <div className="mt-1 space-y-1">
            <div className="flex items-center gap-1">
              <MiniSelect value="" title={t('commonFields.insertField')}
                options={[{value:'',label:t('commonFields.insertField')}, ...tokenOpts]}
                onChange={v=>{ if (v) descRef.current?.insertText(`{{${v}}}`); }}/>
              <MiniSelect value="" title={lastTokenAt < 0 ? t('commonFields.addFunctionNeedsField') : t('commonFields.addFunction')} disabled={lastTokenAt < 0}
                options={[{value:'',label:t('commonFields.addFunction')}, ...SUPPORTED_FNS.map(n=>({value:n,label:n}))]}
                onChange={v=>{ if (v) addFn(v); }}/>
              <button type="button" onClick={()=>setTokenHelp(h=>!h)} title={t('commonFields.tokenHelp')}
                className={'flex items-center justify-center w-7 h-7 rounded-lg transition-colors '+(tokenHelp?'text-accent bg-accent-tint/10':'text-fg-faint hover:text-fg-muted hover:bg-surface-2')}>
                <CircleHelp size={14}/>
              </button>
            </div>
            {preview !== null && (
              <div className="text-2xs leading-snug rounded-lg border border-line bg-surface px-2 py-1">
                <span className="text-fg-faint">{t('commonFields.tokenPreview')} </span>
                <span className="text-fg-2 whitespace-pre-wrap break-words">{preview ? <InlineMd value={preview} /> : '—'}</span>
              </div>
            )}
            {tokenHelp && (
              <div className="text-2xs text-fg-muted leading-snug rounded-lg border border-line bg-surface px-2 py-1.5 space-y-1">
                <div>{t('commonFields.tokenHint', { example: '{{field_1 | unique | sort | join(", ")}}' })}</div>
                <div>{t('commonFields.tokenFormatNote')}</div>
                <div>{t('commonFields.tokenBlockHint', { example: '{{if field_1}} … {{else}} … {{end}}', forms: '{{if not field_1}}, {{if field_1 = "x"}}, {{if field_1 != "x"}}' })}</div>{/* T1989 */}
                <ul className="space-y-0.5">
                  {SUPPORTED_FNS.map(n => (
                    <li key={n}><code className="text-fg">{FN_HELP[n].insert}</code> <span className="text-fg-faint">— {FN_HELP[n].desc}</span></li>
                  ))}
                </ul>
              </div>
            )}
            {unknownRefs.length > 0 && (
              <div className="text-2xs text-danger leading-snug">
                {t('commonFields.tokenUnknown', { refs: unknownRefs.join(', ') })}
              </div>
            )}
          </div>
        )}
        <div className="flex items-center gap-1 mt-1">
          {vis.map(v=>(<IcoBtn key={v.v} ico={v.ico} active={(c.descriptionMode ?? 'visible')=== v.v} onClick={()=>ch({descriptionMode:v.v})} title={v.t} sq/>))}
        </div>
      </F>
    </div>
  );
}

export { FRow, CommonFields };
