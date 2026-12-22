// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/useOpenRecordLink.js -- T2145: a record link in an assistant
// answer ALWAYS opens the record.
//
// Before: preventDefault + the page-level open event. When the current page had no
// card for that table (no row-click pin, no widget), RecordHostStack dropped the open
// in silence -- and the browser navigation was already cancelled, so the click did
// nothing. Now: a link to ANOTHER page navigates there (the URL carries
// /r/<table>/<row>/<layout>, which the stack opens by itself); a link to THIS page, or
// one with no page, opens the card in place with the layout the link names.
import { useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import useOpenRecord from '../../hooks/useOpenRecord';
import { parseStack } from '../../utils/recordStackPath';
import { getRecordLayouts } from '../../api/builder';
import { showToast } from '../../utils/toast';
import { recordFromHref } from './assistantState';

// T2156: a link with no layout segment on a page that pins none used to be dropped
// by RecordHostStack in silence. Name the layout here (the table's click layout, else
// its default, else the first), or say the table has none.
async function openWithTableLayout(rec, openRec) {
  let env;
  try { env = await getRecordLayouts(rec.tableId); } catch { env = null; }
  const list = env?.layouts || [];
  const pick = list.find(l => l.layoutId === env?.clickLayoutId) || list.find(l => l.default) || list[0];
  if (!pick) { showToast('This table has no record layout yet.'); return; }
  openRec({ tableId: rec.tableId, rowId: rec.rowId, layoutId: pick.layoutId });
}

// Returns openLink(href) -> true when the href was a record link and has been handled.
export default function useOpenRecordLink() {
  const openRec = useOpenRecord();
  const navigate = useNavigate();
  const location = useLocation();
  return useCallback((href) => {
    const rec = recordFromHref(href);
    if (!rec) return false;
    const here = parseStack(location.pathname).basePath;
    if (rec.basePath !== '/' && rec.basePath !== here) navigate(rec.path);
    else if (rec.layoutId) openRec({ tableId: rec.tableId, rowId: rec.rowId, layoutId: rec.layoutId });
    else openWithTableLayout(rec, openRec);
    return true;
  }, [openRec, navigate, location.pathname]);
}
