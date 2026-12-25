#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 E3: pictures of an app template, in rows and on a page: validator, preview,
apply, undo, and the file route that answers the preview.
    python3 backend/scripts/test_template_files.py"""
import copy, json, os, shutil, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2593f_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from backend import app_templates as at, app_template_apply as ap, template_files as tf
    from backend import router_files, router_thumbnail
    from backend.tenant_paths import page_configs_dir, sidebar_config_dir
    from backend.scripts.app_template_fake import FakeBaserow
except Exception as e:   # noqa: BLE001
    skip_import("test_template_files", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(('PASS  ' if cond else 'FAIL  ') + label + (f'  {extra}' if extra and not cond else ''))


tf.FILES_DIR = os.path.join(_TMP, 'files')
os.makedirs(os.path.join(tf.FILES_DIR, 'boats'))
PIXEL = b'\x89PNG\r\n\x1a\n' + b'\0' * 100
for n in ('red.png', 'plan.png'):
    open(os.path.join(tf.FILES_DIR, 'boats', n), 'wb').write(PIXEL)
open(os.path.join(tf.FILES_DIR, 'secret.txt'), 'w').write('no')

TPL = {'id': 'boats', 'label': 'Boats', 'description': 'Boats', 'category': 'rental', 'icon': 'Ship',
       'tables': [{'key': 'boats', 'name': 'Boats', 'primary': {'key': 'name', 'name': 'Boat'},
                   'fields': [{'key': 'photo', 'name': 'Photo', 'type': 'file'}],
                   'rows': [{'name': 'Red', 'photo': 'red.png'}, {'name': 'Both', 'photo': ['red.png', 'later.jpg']},
                            {'name': 'None'}, {'name': 'Later', 'photo': 'later.jpg'}]}],
       'menu': {'label': 'Boats', 'icon': 'Ship'},
       'pages': [{'label': 'Harbour', 'icon': 'Ship', 'pageConfig': {'_v': 3, 'views': [{'id': 'v', 'label': 'Harbour', 'sections': [
           {'id': 's', 'header': {}, 'body': {'kind': 'composer', 'layout': [
               {'id': 'i', 'type': 'image', 'x': 0, 'y': 0, 'w': 24, 'h': 20,
                'config': {'srcMode': 'upload', 'fileName': '{{file:plan.png}}', 'mimeType': 'image/png'}}]}}]}]}}]}
index = at._field_index(TPL)
ok('the template is valid although one picture is not there yet', at.validate_template(TPL) == [], at.validate_template(TPL))
ok('the missing one can be listed', tf.missing(TPL, index) == ['later.jpg'])

for label, words, change in [
        ('a path is not a file name', 'is not a file name', lambda t: t['tables'][0]['rows'][0].update(photo='../secret.txt')),
        ('a capital letter is refused', 'is not a file name', lambda t: t['tables'][0]['rows'][0].update(photo='Red.png')),
        ('a script is refused', 'is not a file name', lambda t: t['tables'][0]['rows'][0].update(photo='a.svg')),
        ('too many files are refused', 'the limits are', lambda t: t['tables'][0]['rows'][0].update(photo=[f'p-{i}.jpg' for i in range(99)]))]:
    t = copy.deepcopy(TPL)
    change(t)
    ok(label, any(words in p for p in at.validate_template(t)), at.validate_template(t))
big = os.path.join(tf.FILES_DIR, 'boats', 'big.jpg')
open(big, 'wb').write(b'x' * (tf.MAX_ONE + 1))
t = copy.deepcopy(TPL); t['tables'][0]['rows'][0]['photo'] = 'big.jpg'
ok('a heavy picture is refused', any('kB, the limit' in p for p in at.validate_template(t)))

pre = at.preview(TPL)
cells = [r.get('Photo') for r in pre['tables'][0]['rows']]
ok('the preview shows a picture as the panel does', cells[0] == [{'name': 'tplfile.boats.red.png', 'visible_name': 'red.png',
                                                                  'size': len(PIXEL), 'mime_type': 'image/png', 'is_image': True}], cells[0])
ok('a missing picture is left out', len(cells[1]) == 1 and cells[3] == [] and cells[2] is None, cells)
ok('the field is an attachment', [f['uidt'] for f in pre['tables'][0]['fields']] == ['SingleLineText', 'Attachment'])
ok('the image widget has its picture', 'tplfile.boats.plan.png' in json.dumps(pre['pages'][0]['pageConfig']))


def route(name, thumb=False):
    try:
        if thumb:
            return router_thumbnail.get_thumbnail(name=name, mime_type='image/png', sig='', exp='', current={'tenant_id': 'x'})
        return router_files.proxy_file(name=name, current={'tenant_id': 'x'})
    except HTTPException as e:
        return e.status_code


for thumb in (False, True):
    r = route('tplfile.boats.red.png', thumb)
    ok(f'the {"thumbnail" if thumb else "file"} route answers it', getattr(r, 'media_type', None) == 'image/png'
       and r.path == os.path.join(tf.FILES_DIR, 'boats', 'red.png'), r)
for bad in ('tplfile.boats.later.jpg', 'tplfile.boats.secret.txt', 'tplfile..secret.txt', 'tplfile.boats.../secret.txt', 'tplfile.boats./etc/passwd'):
    ok(f'not answered: {bad}', route(bad) == 404, route(bad))
ok('an ordinary name goes the ordinary way', tf.answer('abcdefghijkl.jpg') is None)

T = 'harbour'


def fresh():
    shutil.rmtree(os.path.join(_TMP, T), ignore_errors=True)
    os.makedirs(sidebar_config_dir(T, 'draft'), exist_ok=True)
    with open(os.path.join(sidebar_config_dir(T, 'draft'), 'full_config.json'), 'w') as f:
        json.dump({'sections': []}, f)
    return FakeBaserow()


fb = fresh()
rec = ap.apply(T, 7, TPL, fb, lang='en')
ok('each file is uploaded once', sorted(fb.files) == ['plan.png', 'red.png'], fb.files)
table = next(iter(fb.tables.values()))
photo = next(i for i, f in table['fields'].items() if f['name'] == 'Photo')
ok('rows carry the stored files', [r.get(f'field_{photo}') for r in table['rows'].values()]
   == [[{'name': 'stored_red.png', 'visible_name': 'red.png'}]] * 2 + [None, []], list(table['rows'].values()))
ok('the page shows the stored file', 'stored_plan.png' in open(os.path.join(page_configs_dir(T, 'draft'), rec['pages'][0] + '.json')).read())
fb = fresh()
ap.apply(T, 7, TPL, fb, lang='en', sample_rows=False)
ok('without sample data only the pictures of the pages go up', fb.files == ['plan.png'], fb.files)
fb = fresh()
fb.fail_on = lambda op, a: (_ for _ in ()).throw(RuntimeError('no room')) if op == 'upload_file' else None
try:
    ap.apply(T, 7, TPL, fb, lang='en')
    ok('a refused upload stops the apply', False)
except ap.ApplyFailed:
    ok('a refused upload undoes everything', all(x['trashed'] for x in fb.tables.values()) and not os.listdir(page_configs_dir(T, 'draft')))

shutil.rmtree(_TMP, ignore_errors=True)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
