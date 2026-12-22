// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/usePdfText.js -- T2491: the text of a PDF, read only once somebody searches.
// Reading every page at load cost a long document its whole text for nothing.
import { useState, useEffect } from 'react';

const SHOW_EVERY = 25;   // pages between two partial answers in a long document

/** { pageNumber: text } of `pdf`; empty until `wanted`. */
export default function usePdfText(pdf, wanted) {
  const [pagesText, setPagesText] = useState({});
  useEffect(() => {
    if (!pdf || !wanted) return undefined;
    let on = true;
    (async () => {
      const texts = {};
      for (let i = 1; i <= pdf.numPages && on; i += 1) {
        try {
          const tc = await (await pdf.getPage(i)).getTextContent();
          texts[i] = tc.items.map((it) => it.str).join(' ');
        } catch { texts[i] = ''; }   // an unreadable page has no text to find
        if (on && i % SHOW_EVERY === 0) setPagesText({ ...texts });
      }
      if (on) setPagesText(texts);
    })();
    return () => { on = false; };
  }, [pdf, wanted]);
  return pagesText;
}
