// SPDX-License-Identifier: AGPL-3.0-or-later
// T2383 -- the picture of a shared link: logo, name, one line and a piece of a real screen
// of the product, in the look of the film thumbnails. Run it through
// `python3 site/build.py --share` (it passes the file and the size and makes it small).
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const [out, width, height] = process.argv.slice(2);
const root = path.join(__dirname, '..');
const data = (file, type) => `data:${type};base64,${fs.readFileSync(path.join(root, file)).toString('base64')}`;
const font = data('frontend/node_modules/@fontsource/inter/files/inter-latin-800-normal.woff2', 'font/woff2');
const screen = data('docs/screenshots/view-kanban.png', 'image/png');
const logo = fs.readFileSync(path.join(__dirname, 'img/logo.svg'), 'utf8').replace('viewBox="0 0 100 100"', 'viewBox="14 14 72 72"');
const html = `<style>
@font-face{font-family:I;src:url(${font});font-weight:800}*{box-sizing:border-box;margin:0}
body{font-family:I;font-weight:800;color:#1c1d21;width:${width}px;height:${height}px;position:relative;overflow:hidden;
  background:linear-gradient(120deg,#fffaf4 0%,#fdebdc 100%)}
body:before{content:"";position:absolute;left:0;top:0;bottom:0;width:18px;background:#f47c20}
.text{position:absolute;left:66px;top:0;bottom:0;width:500px;display:flex;flex-direction:column;justify-content:center;gap:44px}
.brand{display:flex;align-items:center;gap:22px;font-size:104px;letter-spacing:-.045em;line-height:1}
.brand svg{width:96px;height:96px}
p{font-size:54px;letter-spacing:-.03em;line-height:1.15}
.shot{position:absolute;left:606px;top:58px;right:-4px;bottom:-4px;border:3px solid #fff;border-radius:26px 0 0 0;
  background:#fff url(${screen}) -6px -36px / 1160px auto no-repeat;box-shadow:0 18px 60px rgba(80,40,10,.24)}
</style><div class="text"><div class="brand">${logo}edablo</div><p>Build your company's panel with your own AI</p></div><div class="shot"></div>`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: Number(width), height: Number(height) } });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: out });
  await browser.close();
})();
