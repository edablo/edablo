#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_selfhosted_package.py -- T2342: the self-hosted package stays whole.
#
# The code also runs without Docker, where its defaults name paths of one server
# (under /srv). Dockerfile overrides each of
# them by environment variable, and .dockerignore lets in only the scripts the app uses.
# Both lists rot silently: a new default or a new import works here and breaks (or phones
# home) at a customer's. This test fails instead. Static -- no Docker, no database.
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OURS = re.compile(r"/srv/|172\.18\.0\.")

# Places where the literal is harmless in EDABLO_MODE=single, each with its reason.
HARMLESS = {
    "auth.py:_DATA_DIR": "read only when SESSION_FILE is unset; the image sets it",
    "backend/baserow_identity.py:USER_ALIAS_DOMAIN": "alias domain of technical accounts, never contacted",
    "backend/baserow_identity.py:BOT_EMAIL_DOMAIN": "alias domain of technical accounts, never contacted",
    "backend/baserow_net.py:BASEROW_URL": "bootstrap refuses to start without BASEROW_URL",
    "backend/baserow_net.py:BASEROW_HOST": "derived from BASEROW_URL",
    "backend/baserow_net.py:_BR_INTERNAL_URL_CACHE": "compose sets BASEROW_INTERNAL_URL",
    "backend/pg.py:_FALLBACK_IP": "compose sets PG_HOST",
    "backend/cad_convert_worker.py:BASEROW_MEDIA": "host-side worker, not run by the image",
    "backend/thumbnail_prewarm.py:BASEROW_MEDIA": "host-side job, not run by the image",
    "backend/webhook_url_guard.py": "a deny-list: our addresses are refused, not called",
    "backend/geo_common.py:UA": "the User-Agent names the product, as map providers require",
    "backend/recovery_manager.py:_SPOOL_DIR": "Recovery runs on host machinery the image does not have",
    "backend/demo_site.py:SITE": "words in the share tags of the public demo page (T2594), never contacted",
    "backend/telemetry_dump.py:_STATE_DIR_DEFAULT": "read only when EDABLO_STATE_DIR is unset; the image sets it",
    "backend/tenant_context.py:_ROOT_DOMAIN": "single resolves every host to its one tenant",
    "backend/main.py": "apex page of the platform; single has no apex",
    "backend/outbound_http.py:DEFAULT_WEBHOOK_HOSTS": "the image sets N8N_WEBHOOK_HOSTS",
}
# our own platform only: the files are not in the published code
HARMLESS.update({k: why for k, why in {
    "backend/router_release.py:_LIVE_DIR": "deploy routes answer 404 in single",
    "backend/release_requests.py:DIR": "release requests live behind the platform-only Release routes (404 in single)",
    "backend/router_docs_preview.py": "private preview of our docs, platform-only (404 in single)",
    **dict.fromkeys(("backend/newsletter.py", "backend/newsletter_send.py", "backend/router_newsletter.py"),
                    "T2641: the newsletter of our website, platform-only (404 in every self-hosted installation)"),
}.items() if os.path.exists(os.path.join(ROOT, k.split(":")[0]))})


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


def docker_env():
    m = re.search(r"^ENV EDABLO_MODE=single(.*?)(?<!\\)\n", read("Dockerfile"), re.S | re.M)
    assert m, "the runtime ENV block was not found in Dockerfile"
    return set(re.findall(r"([A-Z][A-Z0-9_]+)=", "EDABLO_MODE=" + m.group(1)))


def code_lines(src):
    """(line number, text) without comments and docstrings."""
    import io
    import tokenize
    drop, prev = set(), None
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.COMMENT:
            drop.add((t.start, t.end))
        elif t.type == tokenize.STRING and prev in (None, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL):
            drop.add((t.start, t.end))
        if t.type not in (tokenize.COMMENT, tokenize.NL):
            prev = t.type
    lines = src.split("\n")
    for (r1, c1), (r2, c2) in drop:
        for r in range(r1, r2 + 1):
            s = lines[r - 1]
            a, b = (c1 if r == r1 else 0), (c2 if r == r2 else len(s))
            lines[r - 1] = s[:a] + " " * (b - a) + s[b:]
    return list(enumerate(lines, 1))


def check_defaults(env):
    bad, used = [], set()
    files = ["auth.py"] + sorted(
        os.path.relpath(os.path.join(d, f), ROOT)
        for d, _, fs in os.walk(os.path.join(ROOT, "backend")) if os.sep + "scripts" not in d
        for f in fs if f.endswith(".py"))
    for p in files:
        src = read(p)
        if not OURS.search(src):
            continue
        rows = code_lines(src)
        for n, text in rows:
            if not OURS.search(text):
                continue
            around = " ".join(t for _, t in rows[max(0, n - 3):n])
            names = set(re.findall(r"[\"']([A-Z][A-Z0-9_]{3,})[\"']", around))
            if names & env:
                continue
            m = re.findall(r"^\s*([A-Za-z_]\w*)\s*=", "\n".join(t for _, t in rows[max(0, n - 3):n]), re.M)
            keys = {p} | {f"{p}:{v}" for v in m}
            hit = keys & set(HARMLESS)
            if hit:
                used |= hit
                continue
            bad.append(f"{p}:{n}: {text.strip()[:110]}")
    return bad


# Files under backend/scripts that code opens by PATH but a container never reaches.
HOST_ONLY = {
    "step_thumb_render.cjs": "host-side thumbnail job",
    "release_gate.py": "our release", "edablo-deploy-dev": "our deploy", "edablo-measuring": "our deploy",
    "recovery_open.sh": "Recovery needs host machinery",
}


def check_scripts():
    allowed = set(re.findall(r"^!backend/scripts/(\S+)$", read(".dockerignore"), re.M))
    need = set()
    for d, _, fs in os.walk(os.path.join(ROOT, "backend")):
        if os.sep + "scripts" in d:
            continue
        for f in fs:
            if f.endswith(".py"):
                src = read(os.path.relpath(os.path.join(d, f), ROOT))
                need |= set(re.findall(r"""["']scripts["'],\s*["']([\w.-]+)["']""", src)) - set(HOST_ONLY)
                need |= {m + ".py" for m in re.findall(r"^\s*from (?:backend)?\.scripts\.(\w+) import", src, re.M)}
    need |= {m + ".py" for m in re.findall(r"\bjob (\w+)(?! -m)\b", read("selfhosted/entrypoint.sh"))}
    missing = [s for s in sorted(need) if s not in allowed]
    missing += [s + " (listed, no such file)" for s in sorted(allowed)
                if not os.path.exists(os.path.join(ROOT, "backend/scripts", s))]
    return need, missing


def check_notices():
    """T2356: every third-party file we ship is named in THIRD_PARTY_NOTICES.md."""
    notices = read("THIRD_PARTY_NOTICES.md")
    fonts = os.listdir(os.path.join(ROOT, "frontend/public/fonts"))
    families = {re.sub(r"(-\d{3})?-latin(-ext)?\.woff2$", "", f) for f in fonts}
    listed = set(re.findall(r"^\| `([\w-]+)` \|", notices, re.M))
    bad = [f"font {f}: no row" for f in sorted(families - listed)] + [f"font {f}: row without a file" for f in sorted(listed - families)]
    for p in re.findall(r"`licenses/([\w.-]+)`", notices):
        if not os.path.exists(os.path.join(ROOT, "licenses", p)):
            bad.append(f"licenses/{p} does not exist")
    bad += [f"licenses/{p} is not mentioned" for p in os.listdir(os.path.join(ROOT, "licenses")) if f"`licenses/{p}`" not in notices]
    version = re.search(r'"node_modules/occt-import-js": \{\s*"version": "([^"]+)"', read("frontend/package-lock.json")).group(1)
    if f"**occt-import-js** {version} " not in notices:
        bad.append(f"occt-import-js {version} is installed, the notices name another version")
    return bad


# What must be found in a built image, and a phrase that proves it is the real text.
IN_IMAGE = {
    "/app/LICENSE": "GNU AFFERO GENERAL PUBLIC LICENSE", "/app/NOTICE": "Built on edablo by EDAB Automation",
    "/app/TRADEMARKS.md": "Trademark policy", "/app/THIRD_PARTY_NOTICES.md": "occt-import-js",
    "/app/licenses/LGPL-2.1.txt": "GNU LESSER GENERAL PUBLIC LICENSE",
    "/app/licenses/OFL-1.1.txt": "SIL OPEN FONT LICENSE",
    "/app/licenses/Apache-2.0.txt": "Apache License",
    "/app/licenses/DejaVu.txt": "Bitstream Vera", "/app/licenses/MgOpen.txt": "MAGENTA",
    "/app/licenses/OCCT-LGPL-exception-1.0.txt": "Open CASCADE exception",
    "/app/frontend/dist/THIRD_PARTY_NPM.txt": "\nreact@",
}


def check_image(image):
    """`--image <ref>`: the notices really are in a built image (needs Docker)."""
    import subprocess
    bad = []
    for path, phrase in IN_IMAGE.items():
        r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", image, path],
                           capture_output=True, text=True)
        if r.returncode or not r.stdout.strip() or phrase not in r.stdout:
            bad.append(f"{path}: {r.stderr.strip()[:120] or 'not the expected text'}")
    print("\n".join(["FAIL  " + b for b in bad]) or f"ok    {len(IN_IMAGE)} licence files are in {image}")
    return 1 if bad else 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--image":
        return check_image(sys.argv[2])
    fails = []

    def ok(label, good, detail=""):
        print(("ok    " if good else "FAIL  ") + label + (("\n      " + detail) if not good and detail else ""))
        if not good:
            fails.append(label)

    env = docker_env()
    bad = check_defaults(env)
    ok("every default naming our machines is overridden in Dockerfile or listed as harmless", not bad,
       "\n      ".join(bad))
    need, missing = check_scripts()
    ok(f"the image carries the {len(need)} scripts the app uses", bool(need) and not missing, ", ".join(missing))

    example, compose = read("selfhosted/.env.example"), read("selfhosted/docker-compose.yml")
    keys = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", example, re.M))
    boot = read("backend/bootstrap.py")
    wired = set(re.findall(r"^\s+([A-Z][A-Z0-9_]+):", compose, re.M))
    required = set(re.findall(r'^\s+\(?\(?"([A-Z_]+)", "', boot, re.M))
    ok("bootstrap's required settings were found", {"PG_PASS", "BASEROW_TOKEN_KEY"} <= required, str(required))
    ok("every required setting is in .env.example or wired by compose", required <= keys | wired,
       str(required - keys - wired))
    # init-env.sh run for real on a copy (T2388: the secrets reach it through the
    # environment, so its text no longer names each line it fills).
    import shutil, subprocess, tempfile
    gen = {}
    with tempfile.TemporaryDirectory() as t:
        for f in ("init-env.sh", ".env.example"):
            shutil.copy2(os.path.join(ROOT, "selfhosted", f), t)
        r = subprocess.run(["sh", os.path.join(t, "init-env.sh")], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True)
        if r.returncode == 0:
            with open(os.path.join(t, ".env")) as f:
                gen = dict(l.rstrip("\n").split("=", 1) for l in f if re.match(r"^[A-Z_]+=", l))
    for k in ("PG_PASS", "BASEROW_ADMIN_PASS", "BASEROW_TOKEN_KEY", "FILE_TOKEN_KEY"):
        ok(f"{k} is empty in .env.example and generated by init-env.sh",
           re.search(rf"^{k}=$", example, re.M) is not None and len(gen.get(k, "")) >= 32)
    ok("no default admin password", re.search(r"^EDABLO_ADMIN_PASSWORD=$", example, re.M) is not None)

    for p in ("selfhosted/docker-compose.yml", "selfhosted/.env.example", "selfhosted/Caddyfile",
              "selfhosted/entrypoint.sh", "selfhosted/init-env.sh", "selfhosted/backup.sh", "selfhosted/restore.sh", "selfhosted/verify.sh", "selfhosted/env-read.sh", "selfhosted/update.sh",
              "selfhosted/easy/update.sh", "selfhosted/easy/carry.py",
              "selfhosted/routes.sh",
              "selfhosted/README.md", "CHANGELOG.md"):
        ok(f"{p} names none of our machines", not OURS.search(read(p)))
    ok("compose carries no n8n", not re.search(r"image:.*n8n", compose))
    ok("Baserow publishes no port",
       "ports:" not in re.search(r"^  baserow:\n(.*?)^  panel:", compose, re.S | re.M).group(1))
    # T2363: the route server is optional, reached only by the panel, and one version everywhere.
    osrm = re.search(r"^  osrm:\n(.*?)(?=^  \w|^volumes:)", compose, re.S | re.M).group(1)
    ok("the route server is optional and publishes no port", "profiles: [routes]" in osrm and "ports:" not in osrm)
    ok("...takes as many stops as a run may have",
       int(re.search(r"--max-table-size (\d+)", osrm).group(1)) >= 2 + int(re.search(r"^MAX_STOPS = (\d+)", read("backend/route_order.py"), re.M).group(1)))
    pinned = re.search(r"\$\{OSRM_IMAGE:-([^}]+)\}", osrm).group(1)
    ok("...and its version is the one .env.example shows", f"\n# OSRM_IMAGE={pinned}\n" in example and not pinned.endswith(":latest"))
    ok("a fresh installation does not start it", "routes" not in re.search(r"^COMPOSE_PROFILES=(.*)$", example, re.M).group(1))
    # T2616: files are removed only by a service that never starts by itself.
    clean = re.search(r"^  clean-up:\n(.*?)(?=^  # |^  \w|^volumes:)", compose, re.S | re.M).group(1)
    ok("the clean-up of unused files never starts by itself and has no way out",
       "profiles: [clean-up]" in clean and 'restart: "no"' in clean and "networks: [db]" in clean and "ports:" not in clean)
    ok("...is alone with Baserow's files, and cannot change the panel's data",
       compose.count("baserow_data:/") == 2 and compose.count("EDABLO_MEDIA_DIR") == 1
       and "panel_data:/data:ro" in clean and "clean-up" not in re.search(r"^COMPOSE_PROFILES=(.*)$", example, re.M).group(1))
    ok("the browser bundle is built without telemetry", 'VITE_SENTRY_DSN=""' in read("Dockerfile")
       and "VITE_SENTRY_DSN || \"\"" in read("frontend/src/observability/sentry.js"))
    ignore = read(".dockerignore")
    ok("the build context is an allow-list", "\n*\n" in ignore)
    # T2514: selfhosted/ file by file. An installation run from a clone keeps its .env, a backup key and backups there.
    let_in = set(re.findall(r"^!selfhosted/?(\S*)$", ignore, re.M))
    # T2594: by whole path, never a folder -- `!selfhosted/easy` let a selfhosted/easy/.env back in,
    # because a later rule wins over `**/.env*`.
    tracked = {f[len("selfhosted/"):] for f in subprocess.run(["git", "ls-files", "selfhosted"], cwd=ROOT, capture_output=True,
                                                              text=True).stdout.split()}
    folders = sorted(f for f in let_in if os.path.isdir(os.path.join(ROOT, "selfhosted", f)))
    ok("no folder of selfhosted/ is let into the image as a whole (an .env, a key or a backup in it would follow)",
       not folders, ", ".join(folders))
    ok("the image carries the install files and the CHANGELOG, and nothing else from selfhosted/",
       "" not in let_in and (let_in == tracked or not tracked) and "\n!CHANGELOG.md\n" in ignore
       and ignore.index("\n**/.env*\n") < ignore.index("\n!selfhosted/.env.example\n")
       and "COPY selfhosted ./selfhosted" in read("Dockerfile"), "\n      ".join(sorted(let_in ^ tracked)))
    # T2380: without the manual the Help button has nothing to answer from.
    ok("the image carries the user manual, without pictures",
       "\n!docs/manual/en\ndocs/manual/en/images\n" in ignore
       and "COPY docs/manual/en ./docs/manual/en" in read("Dockerfile"))
    ok("the CHANGELOG has an entry for this VERSION",
       f"\n## [{read('VERSION').strip()}]" in read("CHANGELOG.md"))
    # T2356
    bad = check_notices()
    ok("THIRD_PARTY_NOTICES.md matches the files we ship", not bad, "\n      ".join(bad))
    docker = read("Dockerfile")
    ok("the image carries the notices, the licence texts and the npm list made in the build",
       all(x in ignore for x in ("\n!THIRD_PARTY_NOTICES.md\n", "\n!licenses\n", "\n!frontend/scripts/third_party_npm.cjs\n"))
       and "THIRD_PARTY_NOTICES.md" in docker and "COPY licenses ./licenses" in docker
       and "node scripts/third_party_npm.cjs dist/THIRD_PARTY_NPM.txt" in docker)
    # T2647 added a script to `npm run build` and the image could not be built: only the image build sees it.
    npm = json.loads(read("frontend/package.json"))["scripts"]
    steps = " ".join(npm.get(k, "") for k in ("prebuild", "build", "postbuild")) + " " + docker
    needed = set(re.findall(r"\bnode (scripts/\S+\.c?js)", steps))
    missing = sorted(f for f in needed if f"\n!frontend/{f}\n" not in ignore)
    ok("every script the build of the frontend runs is let into the image's build", needed and not missing, ", ".join(missing))
    image = re.search(r"^EDABLO_IMAGE=(\S+)$", example, re.M)
    ok("the image has a name in .env.example", bool(image) and ":" not in image.group(1))
    if image:
        again = [p for p in ("selfhosted/docker-compose.yml", "selfhosted/README.md", "backend/update_check.py",
                             "Dockerfile", "CHANGELOG.md", ".github/workflows/release-image.yml")
                 # T2711: the line that updates the one-file installation is pasted as it is, on a server
                 # without any .env, so it names the image itself (test_selfhosted_easy_update.py).
                 if image.group(1).lower() in re.sub(r"(?m)^ +\$\(command -v sudo\) sh -c .*$", "", read(p)).lower()]
        ok("...and only there, so a new name is one edit", not again, ", ".join(again))
    ok("compose refuses to start without FILE_TOKEN_KEY", "${FILE_TOKEN_KEY:?" in compose)
    # T2451: the panel is not a Postgres superuser.
    xpanel = re.search(r"^x-panel:.*?(?=^services:)", compose, re.S | re.M).group(0)
    ok("the panel connects as its own role, and the superuser's password is emptied for it",
       "PG_USER: edablo_panel" in xpanel and 'PG_PASS: ""' in xpanel
       and "PG_PASS_FILE: /run/edablo-db/panel-password" in xpanel and "db_secret:/run/edablo-db:ro" in xpanel)
    dbs = re.search(r"^  db-setup:\n(.*?)(?=^  \w)", compose, re.S | re.M)
    ok("db-setup makes that role with the superuser's password and publishes nothing",
       bool(dbs) and "PGPASSWORD: ${PG_PASS:?" in dbs.group(1) and "./db-setup.sh:/db-setup.sh:ro" in dbs.group(1)
       and "ports:" not in dbs.group(1) and 'restart: "no"' in dbs.group(1))
    for svc in ("baserow", "panel", "jobs"):
        block = re.search(rf"^  {svc}:\n(.*?)(?=^  \w|^networks:)", compose, re.S | re.M).group(1)
        ok(f"{svc} starts only after db-setup succeeded",
           "db-setup: { condition: service_completed_successfully }" in block)
    setup = read("selfhosted/db-setup.sh")
    ok("db-setup.sh keeps the role without server-wide rights and checks it",
       "NOSUPERUSER NOCREATEDB NOCREATEROLE" in setup and "NOREPLICATION NOBYPASSRLS" in setup
       and "RAISE EXCEPTION 'edablo_panel has a server-wide right" in setup
       and "REVOKE %s FROM edablo_panel" in setup)
    ok("...gives it no CREATE in Baserow's schema", not re.search(r"GRANT[^;]*CREATE[^;]*ON SCHEMA public", setup))
    ok("...and never puts the password on a command line", "`cat /secret/panel-password`" in setup
       and not re.search(r"psql[^\n]*-v pw", setup))
    ok("the image's bases are named to the patch version, and its program can be started whatever the checkout's modes",
       all(re.search(r":\d+\.\d+\.\d+", b) for b in re.findall(r"^FROM (\S+)", docker, re.M))
       and "RUN chmod 0755 /usr/local/bin/edablo" in docker)
    # T2531: the converter image: what it copies is there, in the context, and pinned like the rest.
    cad = read("selfhosted/cad/Dockerfile")
    lists = {f: read("selfhosted/cad/" + f) for f in ("requirements.lock", "package-lock.json")}
    # The install script of our own servers is not public; there is nothing to compare with there.
    ours = read("backend/scripts/edablo-cad-setup") if os.path.exists(os.path.join(ROOT, "INSTRUKCJA.md")) else None
    ok("the converter's bases are the panel's", set(re.findall(r"^FROM (\S+)", cad, re.M)) <= set(re.findall(r"^FROM (\S+)", docker, re.M)))
    if ours is not None:
        ok("...its programs are the versions of our servers",
           all(v in ours for v in re.findall(r"^[\w-]+==[\d.]+", lists["requirements.lock"], re.M) + ["gltfpack@1.3.0"]))
    ok("...its programs are pinned, with hashes",
       lists["requirements.lock"].count("--hash=sha256:") == 2 and "--require-hashes" in cad
       and "gltfpack-1.3.0.tgz" in lists["package-lock.json"])
    ok("...and it carries the notices", "THIRD_PARTY_NOTICES.md" in cad and "COPY licenses" in cad)
    ok("a new .env has an AI ceiling", re.search(r"^AI_MONTHLY_LIMIT_USD=\d+$", example, re.M) is not None)
    ok("the image reads the password file", 'PG_PASS=$(cat "$PG_PASS_FILE")' in read("selfhosted/entrypoint.sh"))

    print(f"\n{'FAIL' if fails else 'PASS'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
