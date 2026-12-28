// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2689 -- pictures only the landing page shows (TILE_PICTURES in site/build.py), for widgets
 * whose own picture is one line of text. 16:10, the frame of its tiles. How a recipe works: ../manual.cjs
 */

// Field names, as a person reads them; the panel accepts them next to the ids it writes.
const TEXT = '**{{Customer}}** has {{Equipment}} until **{{To}}**. {{if Status = "Out"}}Still out.{{else}}Returned.{{end}}';

module.exports = {
  // What the designer types, and below it what the product makes of it for a record of the demo.
  'tile-text.png': async (t) => {
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Bookings').id}(\\?|$)`), (json) => {
      for (const s of json.layouts.find((l) => l.layoutId === 'rl_default').sections) {
        if (s.body.widgets?.w_txt) s.body.widgets.w_txt.config.description = TEXT;
      }
      return json;
    });
    // a booking that is out, of the customer with the shortest name: two lines, not five
    const d = await t.get(`/api/baserow/tables/${t.tableNamed('Bookings').id}/data?limit=300&sort=-id`);
    const name = (r) => [r.Customer].flat().map((c) => c?.value ?? c?.title ?? c?.Name ?? c ?? '').join('');
    const out = (d.rows || d.list || d.results || d).filter((r) => (r.Status?.value ?? r.Status) === 'Out' && String(name(r)).length > 3);
    out.sort((a, b) => String(name(a)).length - String(name(b)).length || String(a.Number).localeCompare(String(b.Number)));
    await t.record('Bookings', out[0].Number);
    const own = t.page.locator('[data-widget-id="w_txt"]').first();
    await own.getByText('Still out.').first().waitFor({ timeout: 10000 });
    await own.evaluate((el, text) => {
      const add = (parent, css, content) => {
        const d = document.createElement('div');
        d.style.cssText = css;
        if (content) d.textContent = content;
        parent.append(d);
        return d;
      };
      const box = add(document.body, 'position:fixed;left:40px;top:40px;width:560px;height:350px;box-sizing:border-box;padding:16px;z-index:99999;'
        + 'background:#fff;display:flex;flex-direction:column;gap:14px;font-size:21px;line-height:1.45');
      box.id = 'tile-text';
      const typed = add(box, 'background:#fffaf4;border:1px solid #f3d3b8;border-radius:10px;padding:12px 16px;color:#6b6b73');
      for (const part of text.split(/((?:\*\*)?\{\{.*?\}\}(?:\*\*)?)/)) {
        const s = document.createElement('span');
        s.textContent = part;
        if (part.includes('{{')) s.style.cssText = 'color:#b4530a;font-weight:600;white-space:nowrap';
        typed.append(s);
      }
      const shown = add(box, 'flex:1;border:1px solid #d9dade;border-left:6px solid #f47c20;border-radius:10px;padding:0 18px;display:flex;align-items:center;color:#1c1d21');
      // the paragraph the widget drew, not a copy of its words
      const drawn = [...el.querySelectorAll('*')].filter((x) => x.textContent.includes('Still out.')).pop();
      const whole = drawn.closest('.text-sm') || drawn;
      const copy = whole.cloneNode(true);
      copy.style.cssText = 'font-size:25px;line-height:1.4;color:#1c1d21';
      for (const b of copy.querySelectorAll('strong, b')) b.style.whiteSpace = 'nowrap';
      shown.append(copy);
    }, TEXT);
    return t.page.locator('#tile-text');
  },
  // A section is its header and the widgets under it.
  'tile-section-header.png': async (t) => {
    await t.size(1100, 900);
    await t.mode('live');
    await t.go('/nf_reports');
    const title = t.page.getByText('The year in money and in rented days').first();
    await title.waitFor({ timeout: 25000 });
    await t.settle();
    const at = await title.boundingBox();
    await t.page.evaluate(([x, y]) => {
      const d = document.createElement('div');
      d.id = 'tile-section';
      d.style.cssText = `position:fixed;left:${x}px;top:${y}px;width:736px;height:460px;pointer-events:none;z-index:99999`;
      const all = document.createElement('input');   // the engine's checks read the text of what it photographs
      all.value = document.body.innerText.replace(/\s+/g, ' ');
      all.style.display = 'none';
      d.append(all);
      document.body.append(d);
    }, [at.x - 50, at.y - 38]);
    return t.page.locator('#tile-section');
  },
};
