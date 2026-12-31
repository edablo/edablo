# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_images.py  (T45 / T1179 S2)
# Everything that turns a stored attachment into bytes inside the document:
# unwrapping the file value, shrinking, inlining as a data URI, PDF thumbnails,
# and the per-cell attachment list.
#
# The render limits here are the document's budget, not a preference: a page of
# 400 cards with four thumbnails each is a hundred megabytes of base64 if nothing
# stops it, and Gotenberg holds the whole HTML in memory.
import base64
import logging
import os
import re
import contextvars as _cv

from .image_limits import MAX_DECODE_PIXELS, decode_formats
from .pdf_limits import doc_note, reset_doc_notes   # T2493
from .baserow_client import br_host_headers   # T1347
from .observability.swallow import swallowed
from .pdf_common import _esc, _placeholder, widget_config, _IMG_CACHE   # T1481: _render_image moved here

# T1340: WARNING here is a journal line plus a Sentry breadcrumb; ERROR (which is
# what swallow() emits) is a GlitchTip issue. The split below follows CAUSE: a URL
# or a file a user put in a cell is theirs to fix, our own Baserow media URL is ours.
_log = logging.getLogger('edablo.pdf_images')

# T2431: same rule as router_thumbnail / cad_derivative -- a Baserow media name.
# Checked wherever a name becomes a path on the internal Baserow host.
_VALID_MEDIA_NAME = re.compile(r'^[A-Za-z0-9_.-]{10,300}$')

# T2458 (R2-19): the most bytes one picture may bring into this process. A typed address
# gets the image proxy's limit, our own attachments the thumbnail route's.
_REMOTE_MAX_BYTES = 15 * 1024 * 1024
_MEDIA_MAX_BYTES = 30 * 1024 * 1024

# The workspace this document is printed for (set by _reset_doc_images).
_DOC_TENANT = _cv.ContextVar('pdf_doc_tenant', default=None)

_PHOTO_LIMIT = 80          # inlined images per document (each is a fetch + base64)
_PHOTO_NOTE = 'Some pictures are not printed — one document holds at most %d different ones' % _PHOTO_LIMIT

# T2493 (R2-64): WHOSE file is it? The media host answers any name it knows, whatever
# workspace the file belongs to, so the name alone must earn the picture. Two ways to:
#   * it arrived in a ROW the server read for this document (tenant guard, role strip
#     and row rule already applied) -- trust_row_files() writes it down, per document;
#   * it is in the workspace's file ledger (uploads through the panel).
# The ledger alone is not enough: Baserow files that came with the data are not in it
# (measured on northwind: 17 of 24 775). Everything else -- a form draft naming a file it
# never uploaded, a hand-made state -- is refused inside _inline_image / _inline_thumb.
_ROW_FILES = _cv.ContextVar('pdf_row_files', default=None)

# What may follow `data:`. Anything else a cell claims about its file is not believed.
_IMAGE_MIMES = frozenset(('image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/bmp',
                          'image/tiff', 'image/avif', 'image/svg+xml'))


def _image_mime(v):
    m = str(v or '').split(';')[0].strip().lower()
    return m if m in _IMAGE_MIMES else 'image/jpeg'


def _media_name(v):
    """`v` when it is a Baserow media file name, else None."""
    n = str(v or '')
    return n if _VALID_MEDIA_NAME.fullmatch(n) and '..' not in n else None


def trust_row_files(value):
    """Remember every file inside values the SERVER fetched (a row, a list of rows, one
    cell). Never call it with anything out of a request. A file is told from a person
    or an option by what only a file carries: a display name is free text, and a user
    may call themselves like somebody else's file."""
    seen = _ROW_FILES.get()
    if seen is None:
        seen = set()
        _ROW_FILES.set(seen)
    stack = [value]
    while stack:
        x = stack.pop()
        if isinstance(x, list):
            stack.extend(x)
        elif isinstance(x, dict):
            if isinstance(x.get('name'), str) and any(k in x for k in ('mime_type', 'is_image', 'visible_name')):
                seen.add(x['name'])
            else:
                stack.extend(v for v in x.values() if isinstance(v, (dict, list)))
    return value


def _may_print_file(name):
    return name in (_ROW_FILES.get() or ()) or _tenant_owns({'tenant_id': _DOC_TENANT.get()}, name)

def _unwrap_file(v):
    """T291: mirror the widget's resolveImageSrc value shapes -- a native attachment
    list, a Lookup/Formula envelope ({'value': …}, possibly nested/listed) around
    one, or a URL string. Returns an attachment dict, a URL string, or None."""
    for _ in range(4):
        if isinstance(v, list):
            v = v[0] if v else None
        elif isinstance(v, dict) and 'value' in v and not v.get('name'):
            v = v.get('value')
        else:
            break
    return v

def _open_picture(data):
    """Image.open, also for a JPEG above Pillow's own limit: a JPEG is read at a reduced
    scale (draft), so its full size is never decoded (T2734)."""
    import io
    from PIL import Image, JpegImagePlugin
    try:
        return Image.open(io.BytesIO(data), formats=decode_formats(data))
    except Image.DecompressionBombError:
        if data[:3] != b'\xff\xd8\xff':
            raise
        return JpegImagePlugin.JpegImageFile(io.BytesIO(data))


def _shrink_image(data, mime, box=128):
    """T298: printed thumbs are tiny, so inlining multi-hundred-KB originals per
    occurrence blew one month grid to a 25 MB document. Downscale to <=`box` px
    longest edge, JPEG q80 (~5 KB); any Pillow failure falls back to the original
    bytes.

    T1440: `box` is a parameter because 128 is the CARD budget, not a universal
    one. It exists because a month grid can hold hundreds of thumbnails; a
    signature is one image on a sheet that is printed BECAUSE of it, and 128 px
    put it on paper 27.7 mm wide and 5.3 mm tall -- present, and too small to be
    what a signature is for. The default is unchanged, so every existing caller
    keeps the budget it was tuned for."""
    import io
    from PIL import Image
    try:
        im = _open_picture(data)
        # T1340: Image.open is lazy -- thumbnail() is what decodes, and the only
        # ceiling here used to be Pillow's own bomb guard at 2x MAX_IMAGE_PIXELS
        # (~178 Mpx), so a 150-Mpx PNG in an attachment field decoded to roughly
        # 600 MB inside this process the moment somebody pressed Print. The
        # thumbnail ROUTE has refused that since T1297; printing did not, on the
        # very same file. Shared ceiling now (image_limits).
        # T2493 (R2-68): over it the picture is REFUSED. Handing on the original bytes
        # only moved the same decode into the print service. A JPEG first gets the
        # decoder's own reduced scale (draft: up to 1/8 per side, nothing is decoded),
        # so a phone's 48-200 Mpx photo still prints; the ceiling then judges what
        # would really be decoded.
        if im.format == 'JPEG':
            im.draft('RGB', (box, box))
        _w, _h = im.size
        if _w * _h > MAX_DECODE_PIXELS:
            _log.warning('[pdf_images] over the decode ceiling: %d px > %d, not printed',
                         _w * _h, MAX_DECODE_PIXELS)
            doc_note('A picture is not printed — it has too many pixels')
            return b'', mime
        im.thumbnail((box, box))
        if im.mode not in ('RGB', 'L'):
            from PIL import Image as _I
            bg = _I.new('RGB', im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel('A') if 'A' in im.getbands() else None)
            im = bg
        buf = io.BytesIO()
        im.save(buf, format='JPEG', quality=80)
        return buf.getvalue(), 'image/jpeg'
    except Image.DecompressionBombError:      # T2734: the largest ones are not handed on either
        doc_note('A picture is not printed — it has too many pixels')
        return b'', mime
    except (OSError, ValueError):
        # T1300: every "Pillow cannot process this" surfaces as UnidentifiedImageError
        # (an OSError), a ValueError, or the bomb guard. A NameError/TypeError in
        # THIS code must not be laundered into "original bytes" -- that shape hid
        # T1297 for three weeks.
        if data[:4] == b'\x00\x00\x01\x00':     # T2695: a big icon is not handed on either
            doc_note('A picture is not printed — it has too many pixels')
            return b'', mime
        return data, _image_mime(mime)

def _inline_image(val, box=128):
    """T731: ONE image resolver for every print path -- card photos, calendar label
    thumbs, record `field` widgets and table cells. -> data URI or None.

    The per-document cache is keyed by FILE, not by row: a record layout repeats the
    same avatar in a header widget, a table column and a calendar chip, and each is
    downloaded once. _PHOTO_LIMIT caps DISTINCT downloads (fetch + base64), never the
    number of places an already-inlined image may appear.

    T1440: the cache key carries `box` too. The same file legitimately appears at
    two sizes in one document -- a signature at its own size and the same PNG as a
    thumbnail in an attachment column -- and a key that ignored the size would hand
    the second caller the first one's raster: correct-looking, wrong size, and
    silent."""
    f = _unwrap_file(val)
    key = src = mime = None
    if isinstance(f, dict):
        fn = f.get('name')
        if fn and not _media_name(fn):
            _log.warning('[pdf_images] refused a media name that is not a Baserow file name')   # T2431
            return None
        if fn and _is_image_file(f):
            from .router_baserow import _br_internal_url
            key, mime = ('%s@%d' % (fn, box)), _image_mime(f.get('mime_type'))
            src = '%s/media/user_files/%s' % (_br_internal_url().rstrip('/'), fn)
    elif isinstance(f, str) and f.startswith(('http://', 'https://')):
        # T1340: this URL is a FIELD VALUE, so it is whatever a user typed -- a
        # lookup or formula over a text/URL column reaches here through the record
        # PDF's `field` widget. The fetch runs in the FastAPI process ON THE HOST,
        # which can see 127.0.0.1:3200 (GlitchTip), our own :8082/:8083 and every
        # container on the bridge, where an n8n GET webhook is an unauthenticated
        # workflow trigger. Same guard the upload-from-url path already uses
        # (router_files), which until now had it as its ONLY consumer.
        from .ssrf_guard import check_public_url
        _why = check_public_url(f)
        if _why:
            _log.warning('[pdf_images] refused a field-supplied url: %s (%s)', f[:120], _why)
            return None
        from . import public_demo
        if public_demo.is_public(_DOC_TENANT.get()):      # T2458: the demo calls nothing outside
            return None
        key, src = ('%s@%d' % (f, box)), f
    if not key:
        # T799: not a plain image -- but a PDF / Office / DXF attachment still HAS a
        # picture (the page-1 raster the cell shows on screen). Resolve it through the
        # shared thumbnail cache instead of leaving the caller with the file NAME.
        return _inline_thumb(f) if isinstance(f, dict) else None

    cache = _IMG_CACHE.get()
    if cache is None:
        cache = {}
        _IMG_CACHE.set(cache)
    if key in cache:
        return cache[key]
    if mime is not None and not _may_print_file(fn):       # T2493: before the budget, before the fetch
        _log.warning('[pdf_images] refused a file that is not this workspace\'s')
        cache[key] = None
        return None
    if len(cache) >= _PHOTO_LIMIT:
        doc_note(_PHOTO_NOTE)
        return None
    # T1340: computed OUTSIDE the try, because the except branch reads it and the
    # first statement in the try can itself raise.
    _ours = mime is not None
    from .outbound_http import TooBig, public_get, read_capped
    try:
        import requests
        # T293: the Baserow container vhosts on the public hostname -- without the
        # Host header the internal IP serves the SPA's HTML 404 for /media/*. Same
        # header the working /api/file proxy sends; external URLs go bare.
        # T1340: `mime` is set only on the Baserow-media branch above, so it is this
        # file's existing tell for "we built this URL ourselves". Neither branch follows
        # redirects (T2458: Baserow answers a media file directly). For a typed URL:
        # check_public_url resolved the host we approved, and a 302 after the check
        # would take us somewhere nobody checked -- 169.254.169.254, say.
        if _ours:
            rr = requests.get(src, timeout=10, headers=br_host_headers(),
                              allow_redirects=False, stream=True)   # T1347
        else:
            # T2404: connects to the address it checked (outbound_http pins the resolved
            # IP), so a name that answers differently the second time cannot reach an
            # internal host between check_public_url above and this call.
            rr = public_get(src, timeout=10, stream=True, headers={'Accept-Encoding': 'identity'})
        try:
            ct = str(rr.headers.get('Content-Type') or '').strip().lower()
            # T2458: read only what will be printed, and never more than the limit.
            raw = b''
            if rr.status_code == 200 and (_ours or (ct.startswith('image/') and 'svg' not in ct)):
                raw = read_capped(rr, _MEDIA_MAX_BYTES if _ours else _REMOTE_MAX_BYTES)
        finally:
            rr.close()
        data, m = _shrink_image(raw, mime or ct.split(';')[0], box) if raw else (b'', '')
        # A typed address whose bytes Pillow could not turn into a JPEG is not printed:
        # "the original bytes" is an escape hatch for OUR attachments only.
        if raw and data and (_ours or data is not raw):
            cache[key] = 'data:%s;base64,%s' % (m, base64.b64encode(data).decode('ascii'))
        else:
            # T1340: countable, because "the picture is missing from the printout" is
            # otherwise indistinguishable from "the row has no picture" (class T1297).
            # WARNING, not swallow(): swallow() logs through _log.exception, i.e. ERROR,
            # i.e. a GlitchTip issue -- and a dead URL a user typed into a cell is that
            # user's to fix, not a panel fault. Journal line and Sentry breadcrumb are
            # what this deserves; the internal branch below is the half that is ours.
            _log.warning('[pdf_images] not an image: status=%s content_type=%r ours=%s',
                         rr.status_code, ct[:60], _ours)
            cache[key] = None
    except TooBig as exc:                      # the file, not a panel fault
        _log.warning('[pdf_images] picture not printed: %s ours=%s', exc, _ours)
        cache[key] = None
    except Exception as exc:
        if _ours:
            # Our own Baserow media URL failing IS a panel fault -- report it.
            cache[key] = swallowed('pdf_images.media_fetch_failed', None,
                                   error=type(exc).__name__)
        else:
            _log.warning('[pdf_images] fetch failed for a field-supplied url: %s',
                         type(exc).__name__)
            cache[key] = None
    return cache[key]

# T799: on-demand thumbnail RENDERS per document. A warm cache costs a file read, but
# a miss costs pdftoppm / unoconvert per distinct file -- thumbnail_prewarm.py keeps
# misses rare, and this cap keeps a printout of a cold table from turning into a render
# queue. _THUMB_MAX_BYTES guards the doc size against a fat ezdxf SVG (JPEGs go through
# _shrink_image anyway, so the cap only ever bites vectors).
_THUMB_RENDER_LIMIT = 24

_THUMB_MAX_BYTES = 1_500_000

_THUMB_RENDERS = _cv.ContextVar('pdf_thumb_renders', default=0)

def _reset_doc_images(current=None):
    """T731/T799: the inlined-image cache and the thumbnail render budget are both per
    DOCUMENT. Reset through ONE call, so a new entry point can never remember to clear
    the first and forget the second. T2458: and whose document it is."""
    _DOC_TENANT.set((current or {}).get('tenant_id'))
    _ROW_FILES.set(set())
    reset_doc_notes()
    _IMG_CACHE.set({})
    _THUMB_RENDERS.set(0)

def _inline_thumb(f):
    """T799: page-1 thumbnail of a NON-image attachment (PDF, Office, DXF) as a data
    URI, or None. Exactly the artifact /api/thumbnail serves the cell, read from the
    same disk cache -- screen and paper show ONE picture, and anything the hourly
    prewarm already rendered costs a read.

    Shares the per-document cache with _inline_image (so _PHOTO_LIMIT counts these too)
    under a `thumb:` prefix -- the same file can legitimately be inlined as a picture
    from one path and as a thumbnail from another."""
    name = _media_name(f.get('name'))
    if not name:
        return None
    cache = _IMG_CACHE.get()
    if cache is None:
        cache = {}
        _IMG_CACHE.set(cache)
    key = 'thumb:' + name
    if key in cache:
        return cache[key]
    if not _may_print_file(name):                          # T2493
        cache[key] = None
        return None
    if len(cache) >= _PHOTO_LIMIT:
        doc_note(_PHOTO_NOTE)
        return None
    cache[key] = None                    # negative by default: ONE attempt per file
    try:
        from .router_thumbnail import ensure_thumbnail
        mime = str(f.get('mime_type') or '')
        # visible_name carries the extension the internal name often lacks (Baserow
        # stores DXF/office as octet-stream + extensionless) -- the same signal the
        # cell uses to pick a thumbnail URL, and prewarm to enumerate its queue.
        label = str(f.get('visible_name') or '')
        res = ensure_thumbnail(name, mime, label, render=False, tenant_id=_DOC_TENANT.get())   # cheap leg first
        if res is None:
            n = _THUMB_RENDERS.get()
            if n >= _THUMB_RENDER_LIMIT:
                doc_note('Some document previews are not printed — print again in a moment')
                return None
            _THUMB_RENDERS.set(n + 1)
            res = ensure_thumbnail(name, mime, label, tenant_id=_DOC_TENANT.get())
        if res is None:
            return None
        path, media, data = res
        if data is None:
            if os.path.getsize(path) > _THUMB_MAX_BYTES:
                return None
            with open(path, 'rb') as fh:
                data = fh.read()
        if media != 'image/svg+xml':
            data, media = _shrink_image(data, media)
            if not data:
                return None
        cache[key] = 'data:%s;base64,%s' % (_image_mime(media), base64.b64encode(data).decode('ascii'))
    except Exception:
        pass                             # already negative-cached above
    return cache[key]

_DRAWING_MIMES = frozenset({'image/vnd.dxf', 'image/vnd.dwg', 'image/x-dxf', 'image/x-dwg'})


def _is_image_file(f):
    """Attachment that IS a picture (vs. one that merely HAS a thumbnail). Mirrors the
    cell's own test (AttachmentCell.Thumb) so the printout picks the same box."""
    if not isinstance(f, dict):
        return False
    mime = str(f.get('mime_type') or '').lower()
    # T2536: a drawing has an image/* type on Linux (image/vnd.dxf) and is no picture.
    if mime in _DRAWING_MIMES or str(f.get('visible_name') or f.get('name') or '').lower().endswith(('.dxf', '.dwg')):
        return False
    return bool(f.get('is_image') or mime.startswith('image/'))

def _attachment_list(v):
    """Every attachment dict behind a cell value -- a native file list, or a
    Lookup/Formula envelope around one ({'value': …}, possibly nested/listed). Same
    shapes _unwrap_file walks, but keeping ALL files instead of only the first."""
    out = []

    def walk(x, depth=0):
        if depth > 4 or len(out) >= 50:
            return
        if isinstance(x, list):
            for it in x:
                walk(it, depth + 1)
        elif isinstance(x, dict):
            if x.get('name'):
                out.append(x)
            elif 'value' in x:
                walk(x.get('value'), depth + 1)

    walk(v)
    return out

_PAD_SIG = re.compile(r'^signature-\d{4}(?:-\d\d){5}-([0-9a-f]{12})\.png$')
_STORED_SHA = re.compile(r'_([0-9a-f]{64})\.[a-z0-9]+$', re.I)


def pick_signature(files):
    """T2503: the picture the signature pad shows, for paper. Twin of
    frontend/src/utils/signatureFile.js::pickSignature: the newest file whose name
    carries the mark of its own content, then the newest named like a signature
    (saved before T2503), then the newest picture."""
    imgs = [f for f in files if _is_image_file(f)][::-1]

    def sure(f):
        m = _PAD_SIG.match(str(f.get('visible_name') or ''))
        sha = _STORED_SHA.search(str(f.get('name') or ''))
        return bool(m and sha and sha.group(1).lower().startswith(m.group(1)))

    def named(f):
        return str(f.get('visible_name') or '').lower().startswith('signature-')

    return next((f for f in imgs if sure(f)), None) or next((f for f in imgs if named(f)), None) or (imgs[0] if imgs else None)

# Thumbnails drawn in one table cell before the "+N" badge -- mirrors AttachmentCell.
# _CELL_SCAN bounds the search for them: a cell whose first files are all pictureless
# keeps looking, but never walks a 50-file cell to the end.
_CELL_THUMBS = 4

_CELL_SCAN = 12

def _cell_files_html(raw):
    """A file cell as PICTURES: up to _CELL_THUMBS thumbnails + a "+N" badge, mirroring
    AttachmentCell's thumbnails mode. Returns '' when nothing resolved, and the caller
    falls back to the flattened file names (a .zip has no picture to print).

    The slots are filled with files that HAVE a picture, not with the first four files:
    on screen a pictureless attachment still shows its icon tile, on paper it shows
    nothing, so letting it hold a slot would drop a real thumbnail off the cell. The
    badge then counts every file NOT drawn -- pictureless ones included -- so drawn +
    badge always adds up to what the cell holds."""
    files = _attachment_list(raw)
    if not files:
        return ''
    parts = []
    for f in files[:_CELL_SCAN]:
        uri = _inline_image(f)
        if uri:
            parts.append('<img class="' + ('cell-im' if _is_image_file(f) else 'cell-doc')
                         + '" src="' + _esc(uri) + '"/>')
            if len(parts) >= _CELL_THUMBS:
                break
    if not parts:
        return ''
    extra = len(files) - len(parts)
    if extra > 0:
        parts.append('<span class="cell-more">+' + str(extra) + '</span>')
    return ''.join(parts)

# ── the image WIDGET ─────────────────────────────────────────────────────────
# T1481: the painter came down from pdf_render (the hub), where pdf_widget had to
# reach for it with a deferred import inside render_widget. It belongs next to the
# inlining machinery it uses anyway -- an <img> in a printed document is a data:
# URI or it is nothing, because Chromium in the Gotenberg container has no session
# and no route to /api/file.
# T2173: an image WIDGET is printed at its own size on the sheet, not as a card
# thumbnail -- 128 px would put a logo on paper blurred. A4 at 96 dpi is ~800 px
# wide, so this keeps a full-width image sharp and still bounds the document.
_WIDGET_IMAGE_BOX = 1600

def _tenant_owns(current, fn):
    tid = (current or {}).get('tenant_id')
    if not tid:
        return False
    try:
        from .file_tokens import owned_names
        return fn in owned_names(tid, {fn})
    except Exception as exc:   # owned_names raises on any DB failure; that reads as "not owned"
        _log.warning('[pdf_images] ownership ledger unavailable, image not printed: %s', type(exc).__name__)
        return False


def _render_image(w, current=None):
    """Inline the image as a data: URI -- Chromium in the Gotenberg container cannot
    reach /api/file (no session, no route).

    T2173: through _inline_image, the resolver every other print path uses. This
    function used to fetch the Baserow media URL itself WITHOUT the Host header
    (T293/T1347), so the internal container answered with the SPA's 404 page and an
    uploaded image printed as "Image unavailable" while the screen showed it (tester
    #41). T2431: a URL-mode image is inlined too (it used to be left to Chromium,
    which fetched it from inside the docker network). Trade-off, accepted: a remote
    host that answers with a redirect prints "Image unavailable", because
    _inline_image does not follow redirects on a user-supplied URL. No tenant had a
    URL-mode image widget on 2026-12-17."""
    cfg = widget_config(w)
    mode = cfg.get('srcMode') or ('url' if cfg.get('src') else 'upload')
    fit = 'cover' if (cfg.get('fit') == 'cover') else 'contain'
    align = {'left': 'flex-start', 'right': 'flex-end'}.get(cfg.get('align') or 'center', 'center')
    src = None
    # T2431: BOTH branches end as a data: URI fetched here, never as a URL handed to
    # Chromium -- Gotenberg's Chromium has network, so `src` used to be a fetch from
    # inside the docker network to whatever the config said (http://baserow/...,
    # 127.0.0.1, 169.254.169.254, file://). The url branch now goes through
    # _inline_image's string arm: http(s) only, ssrf_guard.check_public_url, no
    # redirects. The upload name is checked against the media-name rule
    # (router_thumbnail._VALID_NAME) so `../` cannot walk the internal Baserow.
    if mode == 'upload' and cfg.get('fileName'):
        fn = str(cfg['fileName'])
        # T2431/T2434: a page config's fileName is whatever a designer saved -- any
        # tenant's Baserow file name included. Print it only when the printing
        # tenant owns that name (file_tokens.owned_names, the same ledger the config
        # GET signs by). No requester, or the ledger cannot answer -> not owned.
        if _media_name(fn) and _tenant_owns(current, fn):
            src = _inline_image({'name': fn, 'is_image': True,
                                 'mime_type': cfg.get('mimeType') or 'image/png'}, box=_WIDGET_IMAGE_BOX)
    elif mode == 'url' and str(cfg.get('src') or '').strip():
        src = _inline_image(str(cfg['src']).strip(), box=_WIDGET_IMAGE_BOX)
    if not src:
        return _placeholder('Image unavailable')
    return ('<div class="img" style="justify-content:%s"><img src="%s" alt="%s" style="object-fit:%s"/></div>'
            % (align, _esc(src), _esc(cfg.get('alt') or ''), fit))
