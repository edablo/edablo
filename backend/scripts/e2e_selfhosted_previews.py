#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2531: end-to-end proof of the profiles `office` and `cad` on a RUNNING installation, made
from the files a customer gets. Run by release-image.yml; it needs Docker and changes the
installation it is pointed at, so use a throwaway one.

  E2E_INSTALL_DIR=/path/to/install  E2E_ADMIN_PASSWORD=...  E2E_OUT=/path/for/screenshots \\
  python3 backend/scripts/e2e_selfhosted_previews.py

Needs: requests, python-docx, openpyxl, python-pptx, playwright (with the system's Chrome).
Order: profiles off -> both on -> cad with too little memory. Prints what each service took."""
import io
import os
import re
import subprocess
import sys
import time

import requests

PANEL = os.environ.get("E2E_PANEL", "http://localhost:8080").rstrip("/")
ADMIN = os.environ.get("E2E_ADMIN_EMAIL", "admin@example.com")
PASSWORD = os.environ["E2E_ADMIN_PASSWORD"]
INSTALL = os.environ["E2E_INSTALL_DIR"]
OUT = os.environ.get("E2E_OUT", INSTALL)
MB = 1024 * 1024
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  -> " + str(detail)[:700]), flush=True)
    return bool(ok)


def sh(*args, timeout=600, stdin=None):
    r = subprocess.run(args, cwd=INSTALL, capture_output=True, text=True, timeout=timeout, input=stdin)
    return r.returncode, (r.stdout + r.stderr).strip()


def dc(*args, **kw):
    return sh("docker", "compose", *args, **kw)


def env_set(**kw):
    path = os.path.join(INSTALL, ".env")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for k, v in kw.items():
        text = re.sub(rf"^#? ?{k}=.*\n", "", text, flags=re.M) + f"{k}={v}\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def up():
    code, out = dc("up", "-d", timeout=1200)
    if code:
        sys.exit("docker compose up failed:\n" + out[-3000:])
    wait("the panel answers", lambda: requests.get(PANEL + "/api/health", timeout=5).ok, 1200)


def wait(what, fn, seconds, every=3):
    end = time.time() + seconds
    while time.time() < end:
        try:
            got = fn()
        except requests.RequestException:
            got = None
        if got:
            return got
        time.sleep(every)
    check(what, False, f"not within {seconds} s")
    return None


def owner():
    s = requests.Session()
    r = s.post(PANEL + "/api/auth/login", data={"username": ADMIN, "password": PASSWORD}, timeout=60)
    if r.status_code != 200:
        sys.exit(f"sign-in: {r.status_code} {r.text[:300]}")
    # The session cookie is Secure; requests does not send it over plain http.
    s.headers["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in s.cookies)
    s.headers["Origin"] = PANEL
    s.cookies.clear()
    return s


def memory(service):
    """(now, peak) of a container in MB, from its cgroup."""
    code, out = dc("exec", "-T", service, "sh", "-c", "cat /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.peak")
    n = [int(x) // MB for x in out.split() if x.isdigit()]
    return tuple(n) if code == 0 and len(n) == 2 else (0, 0)


def running():
    return set(dc("ps", "--services", "--status", "running")[1].split())


def container(service, fmt):
    return sh("docker", "inspect", "-f", fmt, dc("ps", "-q", service)[1])[1]


# ── the files ─────────────────────────────────────────────────────────────────
def office_files():
    import docx
    import openpyxl
    import pptx
    out = {}
    d = docx.Document()
    d.add_heading("Quotation 17", 0)
    d.add_paragraph("Zażółć gęślą jaźń")
    out["offer.docx"] = d
    w = openpyxl.Workbook()
    for i in range(1, 30):
        w.active.append(["Item %d" % i, i, i * 2.5])
    out["prices.xlsx"] = w
    p = pptx.Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "Machine overview"
    out["slides.pptx"] = p
    data = {}
    for name, doc in out.items():
        b = io.BytesIO()
        doc.save(b)
        data[name] = b.getvalue()
    data["note.rtf"] = rb"{\rtf1\ansi Hello from RTF\par}"
    return data


MAKE_STEP = r"""
import sys
from OCP.gp import gp_Pnt
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Compound, TopoDS
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_EDGE
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
n, side = int(sys.argv[1]), float(sys.argv[2])
b, c = BRep_Builder(), TopoDS_Compound()
b.MakeCompound(c)
for i in range(n):
    s = BRepPrimAPI_MakeBox(gp_Pnt(30 * (i % 40), 30 * (i // 40), 0), side, side, 5 + i % 17).Shape()
    f, e = BRepFilletAPI_MakeFillet(s), TopExp_Explorer(s, TopAbs_EDGE)
    while e.More():
        f.Add(1.0, TopoDS.Edge_s(e.Current()))
        e.Next()
    b.Add(c, f.Shape())
w = STEPControl_Writer()
w.Transfer(c, STEPControl_AsIs)
w.Write("/cad/work/made.step")
"""


def step_file(parts, side):
    """A STEP assembly of rounded blocks, made by the converter's own OpenCascade."""
    code, out = dc("exec", "-T", "-e", "PYTHONPATH=/opt/cad/py", "cad", "python3", "-", str(parts), str(side),
                   stdin=MAKE_STEP, timeout=900)
    if code:
        sys.exit("making a STEP file failed: " + out[-1500:])
    local = os.path.join(OUT, "made.step")
    code, out = dc("cp", "cad:/cad/work/made.step", local)
    if code:
        sys.exit("copying the STEP file failed: " + out)
    dc("exec", "-T", "cad", "rm", "/cad/work/made.step")
    with open(local, "rb") as f:
        data = f.read()
    os.remove(local)
    return data


def upload(s, name, data):
    r = s.post(PANEL + "/api/upload-file", files={"file": (name, data)}, timeout=300)
    if r.status_code != 200:
        sys.exit(f"upload of {name}: {r.status_code} {r.text[:300]}")
    return r.json()


def signed(f):
    return {"name": f["name"], "sig": f.get("sig", ""), "exp": f.get("exp", "")}


def cad_status(s, f):
    return s.get(PANEL + "/api/cad/derivative/status", params=signed(f), timeout=60).json()


def cad_done(s, f, seconds=900):
    return wait("the conversion ends", lambda: (lambda st: st if st.get("status") in ("ready", "failed") else None)(
        cad_status(s, f)), seconds) or {}


def previews(s, files):
    """{file: (preview status, is a PDF, thumbnail status, thumbnail type)}"""
    out = {}
    for label, f in files.items():
        p = s.get(PANEL + "/api/preview", params={**signed(f), "mime_type": f.get("mime_type", "")}, timeout=180)
        # As the frontend asks: the visible name decides when the mime says nothing.
        t = s.get(PANEL + "/api/thumbnail", params={**signed(f), "mime_type": f.get("mime_type", ""), "label": label}, timeout=180)
        out[label] = (p.status_code, p.content[:5] == b"%PDF-", t.status_code, t.headers.get("content-type", ""))
    return out


# ── the network ───────────────────────────────────────────────────────────────
BASH = "timeout 6 bash -c 'exec 3<>/dev/tcp/{0}/{1}' 2>/dev/null && echo open || echo shut"
PY = ("python3 -c \"import socket; socket.create_connection(('{0}',{1}),5)\" 2>/dev/null && echo open || echo shut")
TARGETS = (("1.1.1.1", 443), ("postgres", 5432), ("baserow", 80), ("panel", 8080))


def reaches(service, how, targets=TARGETS):
    return {h: dc("exec", "-T", service, "sh", "-c", how.format(h, p))[1].split()[-1] for h, p in targets}


# ── the browser ───────────────────────────────────────────────────────────────
def in_browser(table_id, expect, shot):
    """Opens each file of the table in the panel. expect: {label: function(page) -> bool}"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = b.new_page(viewport={"width": 1400, "height": 900})
        page.goto(PANEL + "/panel/login")
        page.evaluate("""async ([u, p]) => { const f = new URLSearchParams({username: u, password: p});
            const r = await fetch('/api/auth/login', {method: 'POST', body: f}); if (!r.ok) throw new Error('login ' + r.status); }""",
                      [ADMIN, PASSWORD])
        for label, ok in expect.items():
            try:
                page.goto(f"{PANEL}/panel/workspace/databases/{table_id}")
                tile = page.locator(f'.edablo-thumb-box[title^="{label}"]').first
                tile.wait_for(timeout=60000)
                skip = page.get_by_role("button", name="Skip the tour").last   # the welcome tour covers the page
                try:
                    skip.click(timeout=6000)
                except Exception:   # silent-ok: the tour is shown once per person, so mostly it is not there
                    pass
                time.sleep(3)   # the small pictures
                page.screenshot(path=f"{OUT}/{shot}-table.png")
                tile.click()
                good, why = ok(page), ""
            except Exception as e:   # noqa: BLE001 -- the report goes on with the next file
                good, why = False, repr(e)[:400]
            page.screenshot(path=f"{OUT}/{shot}-{label}.png")
            check(f"browser, {shot}: {label}", good, why)
        b.close()


def sees(text, timeout=60000):
    def go(page):
        page.get_by_text(text).first.wait_for(timeout=timeout)
        return True
    return go


def sees_pdf(page):
    page.locator(".pdfv-doc canvas").first.wait_for(timeout=120000)
    return True


def draws(page):
    page.locator('button[title="Measure distance"]').wait_for(timeout=120000)
    return True


def measures(page):
    """The model is drawn and two clicks on it give a distance."""
    page.locator('button[title="Measure distance"]').click(timeout=120000)
    c = page.locator("canvas").last
    c.wait_for(timeout=60000)
    time.sleep(6)
    box = c.bounding_box()
    for dx, dy in ((0.45, 0.5), (0.56, 0.52)):
        page.mouse.move(box["x"] + box["width"] * dx, box["y"] + box["height"] * dy)
        time.sleep(1)
        page.mouse.click(box["x"] + box["width"] * dx, box["y"] + box["height"] * dy)
        time.sleep(1)
    page.get_by_text(re.compile(r"\d[\d.,\s]*\s*mm")).first.wait_for(timeout=30000)
    return True


def main():
    # ── 1. a new installation, without the profiles ───────────────────────────
    env_set(COMPOSE_PROFILES="")
    up()
    s = owner()
    names = running()
    check("off: no new container runs", not names & {"office", "office-gate", "cad", "cad-gate"} and "panel" in names, names)
    print("MEASURED  off: panel %d MB now, %d MB peak" % memory("panel"))
    me = s.get(PANEL + "/api/auth/me", timeout=60).json()
    check("off: the panel knows what is off", me.get("previews_off") == ["office", "cad"], me.get("previews_off"))
    docs = {n: upload(s, n, d) for n, d in office_files().items()}
    got = previews(s, docs)
    check("off: no preview, no picture, no error of the server", all(v[0] == 404 and v[2] == 404 for v in got.values()), got)

    # ── 2. both profiles ──────────────────────────────────────────────────────
    env_set(COMPOSE_PROFILES="office,cad")
    up()
    s = owner()
    wait("the converter reports", lambda: s.post(PANEL + "/api/integrations/cad/test", timeout=60).json().get("ok"), 120)
    wait("office answers", lambda: s.post(PANEL + "/api/integrations/office/test", timeout=60).json().get("ok"), 120)
    items = {i["id"]: i["state"] for i in s.get(PANEL + "/api/integrations", timeout=60).json()["items"]}
    check("on: Integrations shows both", items.get("office") == items.get("cad") == "on", items)
    t0 = time.time()
    got = previews(s, docs)
    check("on: DOCX, XLSX, PPTX and RTF open as PDF and have a picture",
          all(v[0] == 200 and v[1] and v[2] == 200 and v[3].startswith("image/") for v in got.values()), got)
    print("MEASURED  office: 4 documents in %.0f s; container %d MB now, %d MB peak" % ((time.time() - t0,) + tuple(memory("office"))))
    bad = upload(s, "broken.docx", b"PK\x03\x04 this is not a document" * 50)
    r = s.get(PANEL + "/api/preview", params={**signed(bad), "mime_type": bad.get("mime_type", "")}, timeout=180)
    print("      a broken document answers", r.status_code, r.text[:120] if r.status_code != 200 else "PDF")

    big = step_file(900, 21.0)
    print("MEASURED  the STEP file: %.0f MB" % (len(big) / MB))
    check("the STEP file is over the browser's limit", len(big) > 20 * MB, len(big))
    model = upload(s, "assembly.step", big)
    st = cad_status(s, model)
    check("on: a large STEP is taken", st.get("status") in ("queued", "running"), st)
    st = cad_done(s, model)
    check("on: it is converted", st.get("status") == "ready", st)
    code, out = dc("exec", "-T", "cad", "sh", "-c", "cat /cad/cache/*.json")
    print("MEASURED  cad job:", out[:600])
    print("MEASURED  cad: container %d MB now, %d MB peak" % tuple(memory("cad")))
    r = s.get(PANEL + "/api/cad/derivative", params=signed(model), timeout=120)
    check("on: the panel hands out the model", r.status_code == 200 and r.content[:4] == b"glTF", r.status_code)

    # ── 3. who can reach whom ─────────────────────────────────────────────────
    control = reaches("panel", PY)
    check("CONTROL the panel reaches the internet, Postgres and Baserow", all(control[h] == "open" for h in ("1.1.1.1", "postgres", "baserow")), control)
    gate = reaches("office", BASH, (("localhost", 3000),))
    check("CONTROL the probe works inside office", gate == {"localhost": "open"}, gate)
    for svc, how in (("office", BASH), ("cad", PY)):
        got = reaches(svc, how)
        check(f"{svc} reaches neither the internet, nor Postgres, nor Baserow, nor the panel", set(got.values()) == {"shut"}, got)
    ask = "python3 -c \"import http.client as h; c=h.HTTPConnection('cad-gate',3000,timeout=9); c.request('{0}','{1}'); print(c.getresponse().status)\""
    media = "/media/user_files/" + model["name"]
    want = {("GET", media): "200", ("POST", media): "404", ("GET", "/api/settings/"): "404",
            ("GET", "/media/user_files/../../api/settings/"): "404", ("GET", "/media/user_files/%2e%2e/%2e%2e/api/settings/"): "404",
            ("GET", "/media/thumbnails/tiny/" + model["name"]): "404"}
    got = {k: dc("exec", "-T", "cad", "sh", "-c", ask.format(*k))[1].split()[-1] for k in want}
    check("cad-gate hands out uploaded files by name and nothing else", got == want, got)
    code, out = dc("exec", "-T", "cad", "sh", "-c", "env | cut -d= -f1; ls /data 2>&1")
    # GPG_KEY: the public name of the key Python is signed with, from the base image
    secret = [n for n in out.split("\n") if re.fullmatch(r"\w*(PASS|SECRET|TOKEN|KEY)\w*", n) and n != "GPG_KEY"]
    check("cad holds no secret and no data of the panel", not secret and "No such file" in out, out)

    # ── 4. in the browser, then the same with the profiles off ────────────────
    r = s.post(PANEL + "/api/raw/tables", json={"name": "Files", "fields": ["Name"]}, timeout=180)
    table = r.json().get("id") if r.status_code == 200 else sys.exit(f"table: {r.status_code} {r.text[:300]}")
    r = s.post(f"{PANEL}/api/raw/tables/{table}/fields", json={"name": "Attachment", "type": "file"}, timeout=180)
    if r.status_code != 200:
        sys.exit(f"field: {r.status_code} {r.text[:300]}")
    second = upload(s, "another.step", step_file(800, 19.0))
    never = upload(s, "new.step", step_file(800, 17.0))   # nobody opens it while the profile is on
    for label, f in {**docs, "assembly.step": model, "another.step": second, "new.step": never}.items():
        r = s.post(f"{PANEL}/api/baserow/tables/{table}/rows", params={"pageId": "__raw", "widgetId": f"raw_{table}"},
                   json={"Name": label, "Attachment": [{"name": f["name"], "visible_name": label}]}, timeout=60)
        if r.status_code >= 300:
            sys.exit(f"row: {r.status_code} {r.text[:300]}")
    in_browser(table, {"offer.docx": sees_pdf, "prices.xlsx": sees_pdf, "slides.pptx": sees_pdf, "assembly.step": measures}, "on")

    # ── 5. too little memory: one job ends, nothing else ──────────────────────
    env_set(CAD_MEMORY="300m")
    up()
    s = owner()
    wait("the converter reports again", lambda: s.post(PANEL + "/api/integrations/cad/test", timeout=60).json().get("ok"), 120)
    before = container("cad", "{{.State.StartedAt}} {{.RestartCount}}"), container("panel", "{{.State.StartedAt}} {{.RestartCount}}")
    third = upload(s, "third.step", big + b"\n/* another file */\n")
    cad_status(s, third)
    st = cad_done(s, third)
    check("a model that needs more memory fails with that reason", st.get("status") == "failed" and "memory" in st.get("error", ""), st)
    after = container("cad", "{{.State.StartedAt}} {{.RestartCount}}"), container("panel", "{{.State.StartedAt}} {{.RestartCount}}")
    check("...and neither the service nor the panel restarted", before == after, (before, after))
    # The panel allows this test once per few seconds (429 in between), and the wait above has just
    # used it: a job that ends quickly would meet the 429, not the converter (T2591).
    check("...and the converter still answers", bool(wait("the converter answers after the failed job",
          lambda: s.post(PANEL + "/api/integrations/cad/test", timeout=60).json().get("ok"), 60)))
    env_set(CAD_MEMORY="2g")
    up()
    s = owner()
    wait("the converter reports with 2 GB", lambda: s.post(PANEL + "/api/integrations/cad/test", timeout=60).json().get("ok"), 120)
    cad_status(s, second)
    check("the next model is converted", cad_done(s, second).get("status") == "ready")

    # ── 6. off again ──────────────────────────────────────────────────────────
    env_set(COMPOSE_PROFILES="")
    code, out = dc("--profile", "office", "--profile", "cad", "rm", "-sf", "office", "office-gate", "cad", "cad-gate")
    up()
    in_browser(table, {"offer.docx": sees("switched off in this installation"),
                       "new.step": sees("Large 3D models are switched off"),
                       "assembly.step": draws}, "off")   # prepared earlier: still opens

    for img in dict.fromkeys(container(x, "{{.Config.Image}}") for x in ("panel",)):
        for ref in (img, img + "-cad"):
            code, out = sh("docker", "image", "inspect", "-f", "{{.Size}}", ref)
            print("MEASURED  image %s: %s MB" % (ref.rsplit(":", 1)[1], int(out) // MB if out.isdigit() else out))
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
