#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2357: selfhosted/.env.example and the code name the same environment variables.

  * every variable the code reads is in the template, or in EXEMPT with the reason why an
    installer has no use for it;
  * every variable in the template is read by something;
  * a commented-out line (# NAME=value) shows the default the code really uses;
  * every integration of the Integrations screen names variables the template describes.

Run: python3 backend/scripts/test_env_example.py"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend", "scripts"))
import env_reads  # noqa: E402
from backend import integrations  # noqa: E402

TEMPLATE = os.path.join(ROOT, "selfhosted", ".env.example")

_IMAGE = "set by the image or by docker-compose.yml; a value in .env would break the container"
_HOST = "only read by a job of our own servers that is not part of the package"
_BUILD = "read while the interface is built, not by a running installation"
_MULTI = "only read with EDABLO_MODE=multi"
EXEMPT = {
    "PGOPTIONS": "set by backend/button_list.py for itself: a read-only session",
    "EDABLO_TLS": "set by the one-file package (selfhosted/easy), where no .env is used",
    **dict.fromkeys(("EDABLO_SELF_HOSTED", "EDABLO_COMMIT", "PANEL_ENV", "PANEL_DIR", "PANEL_EDIT_DIR",
                     "PANEL_DATA_DIR", "SESSION_FILE", "THUMB_CACHE_DIR", "EDABLO_STATE_DIR", "EDABLO_COPIES_DIR",
                     "EDABLO_USAGE_STATE", "EDABLO_MAINTENANCE_FILE", "EDABLO_GEO_CACHE_ROOT",
                     "EDABLO_CAD_DIR", "EDABLO_CAD_TOOLS", "EDABLO_MEDIA_DIR", "OFFICE_CONVERT_URL", "PANEL_LIVE_ANNOUNCE_URL", "USAGE_ALERT_WEBHOOK_URL",
                     "PG_HOST", "PG_PORT", "PG_DB", "PG_USER", "PG_PASS_FILE", "BASEROW_URL", "BASEROW_INTERNAL_URL",
                     "GOTENBERG_URL", "FILE_TOKEN_ENFORCE"), _IMAGE),
    **dict.fromkeys(("EDABLO_GEO_CACHE", "EDABLO_TILE_CACHE", "EDABLO_TELEMETRY_DIR",
                     "SECURITY_ALERT_STATE_FILE", "EDABLO_PANEL_URL", "PANEL_PORT"),
                    "a path or address inside the container, derived from the ones the image sets"),
    **dict.fromkeys(("BASEROW_CONTAINER", "CAD_DERIVATIVE_ANGLE", "CAD_DERIVATIVE_DEFLECTION_COARSE",
                     "CAD_DERIVATIVE_DEFLECTION_FINE", "CAD_DERIVATIVE_FINE_MAX_MB",
                     "CAD_DERIVATIVE_PREWARM_MAX", "CAD_DERIVATIVE_RETRY_H",
                     "EDABLO_CAD_PYTHON", "NODE_BIN", "THUMB_MEDIA_DIR", "THUMB_STEP_MAX_MB",
                     "THUMB_PREWARM_MAX", "THUMB_PREWARM_RETRY_FAILED_H", "THUMB_PREWARM_SLEEP",
                     "THUMB_PREWARM_STEP_MAX", "EDABLO_ACCESS_LOG_DIR", "INVOCATION_ID",
                     "EDABLO_BROKER_SOCK", "THUMB_PREWARM_DB"), _HOST),
    **dict.fromkeys(("EDABLO_SETUP", "EDABLO_SETUP_CODE", "EDABLO_SECRETS_DIR", "EDABLO_CADDYFILE_SRC"),
                    "T2594: set by selfhosted/easy/docker-compose.yml, the installation that has no .env"),
    "UNOCONVERT_BIN": "our own servers; the package asks the service `office` over HTTP",
    **dict.fromkeys(("BUILD_OUT_DIR", "COMMIT_SHA", "GLITCHTIP_ORG", "GLITCHTIP_PROJECT",
                     "UPLOAD_SOURCEMAPS", "VITE_BASEROW_PUBLIC_URL", "VITE_SENTRY_DSN", "GLITCHTIP_URL",
                     "VITE_ERROR_TRACKER_URL", "VITE_ROOT_DOMAIN"), _BUILD),
    **dict.fromkeys(("ADMIN_API_TOKEN_HASH", "AI_DAILY_ALERT_USD", "AUTO_SNAPSHOT_FORCE", "DEPLOY_SECRET",
                     "GH_TOKEN", "PANEL_LIVE_DATA_DIR", "PANEL_ROOT_DOMAIN", "PANEL_SYSTEM_HOSTS",
                     "SECURITY_ALERT_TEST_TENANTS", "COPY_TEST_TENANTS"), _MULTI),
    **dict.fromkeys(("GEO_PROVIDER__", "GEO_API_KEY__"),
                    "the same two per organisation; an installation has one organisation"),
    **dict.fromkeys(("NEWSLETTER_TABLE_ID", "NEWSLETTER_BASEROW_TOKEN", "NEWSLETTER_KEY", "NEWSLETTER_URL",
                     "NEWSLETTER_POSTAL_ADDRESS", "NEWSLETTER_REPLY_TO", "NEWSLETTER_SMTP_HOST", "NEWSLETTER_SMTP_PORT",
                     "NEWSLETTER_SMTP_SECURITY", "NEWSLETTER_SMTP_USER", "NEWSLETTER_SMTP_PASSWORD",
                     "NEWSLETTER_SMTP_FROM"), "T2641: the newsletter of edablo.com, off in every self-hosted installation"),
    "EDABLO_RECOVERY_SPOOL": _MULTI,
    "EDABLO_DEFAULT_TENANT": "the internal name of the one organisation; a change would hide its data",
    "EDABLO_ACCOUNT_DOMAIN": "addresses of technical accounts; a change after the first start would lose them",
    "BASEROW_TOKEN": "made by the first start and kept in the database",
    "EDABLO_ADMIN_PASSWORD_HASH": "T2658: written by install.sh for the first start and removed by it afterwards",
    "EDABLO_RELEASE_REQ_DIR": _MULTI,
    "AUDIT_STRICT": "for our checks: turns a programming mistake into an error",
    "DEMO_TODAY": "for our films: pins the day of the made-up rental company when its story is run by hand",
}

_LINE = re.compile(r"^(# )?([A-Z][A-Z0-9_]{2,})=(.*)$", re.M)
_DEFAULT = re.compile(r"""(?:environ\.get|getenv)\(\s*['"]([A-Z][A-Z0-9_]+)['"]\s*(?:,\s*['"]([^'"]*)['"]\s*\)|\)\s*or\s+['"]?([^'")\s]+))""")


def template(text):
    """{NAME: (commented out, value)}"""
    return {m.group(2): (bool(m.group(1)), m.group(3)) for m in _LINE.finditer(text)}


def problems(reads, listed, exempt, defaults):
    out = []
    for name, where in sorted(reads.items()):
        if name not in listed and name not in exempt:
            out.append("%s is read in %s but is not in .env.example" % (name, where))
    for name, (off, value) in sorted(listed.items()):
        if name not in reads and name not in COMPOSE_ONLY:
            out.append("%s is in .env.example but nothing reads it" % name)
        if name in exempt:
            out.append("%s is in .env.example and exempt at once" % name)
        if off and value and name in defaults and value not in defaults[name]:
            out.append("%s: .env.example shows %s, the code uses %s" % (name, value, sorted(defaults[name])))
    return out


# Read by docker compose itself, not through ${...} in the compose file, or by the scripts
# of selfhosted/ (env_get).
COMPOSE_ONLY = {"COMPOSE_PROFILES", "EDABLO_BACKUP_KEY"}


def code_defaults():
    out = {}
    for path in env_reads.shipped_python():
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            for m in _DEFAULT.finditer(f.read()):
                value = m.group(2) or m.group(3)
                if value and not re.match(r"[A-Z_]+$|_|os\.", value):   # a constant's name is not its value
                    out.setdefault(m.group(1), set()).add(value)
    return out


failed = 0


def check(what, ok, detail=""):
    global failed
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else "\n      " + str(detail)))
    failed += 0 if ok else 1


reads, unresolved = env_reads.collect()
with open(TEMPLATE, encoding="utf-8") as fh:
    text = fh.read()
listed, defaults = template(text), code_defaults()

check("the scan found the variables (%d)" % len(reads), len(reads) > 80)
check("every read has a name the scan could find", not unresolved, unresolved)
found = problems(reads, listed, EXEMPT, defaults)
check("the template and the code agree", not found, "\n      ".join(found))
wanted = {n for i in integrations.status({}) + integrations.status(
    {"GEO_PROVIDER": "geoapify", "EDABLO_MAIL_WEBHOOK_URL": "https://x.example/y", "N8N_WEBHOOK_HOSTS": "x.example"})
    + [i for bad in ({"EDABLO_SMTP_HOST": "h"}, {"EDABLO_SMTP_HOST": "h", "EDABLO_SMTP_SECURITY": "x"},
                     {"EDABLO_SMTP_HOST": "h", "EDABLO_SMTP_PORT": "x"},
                     {"EDABLO_SMTP_HOST": "h", "EDABLO_SMTP_USER": "a@example.org"}) for i in integrations.status(bad)]
    for n in i["missing"]}
check("the Integrations screen names only variables of the template", wanted <= set(listed), wanted - set(listed))
live = [n for n, (off, v) in listed.items() if not off and not v]
# An empty value reaches int("") / float("") as it is: such a variable may only be listed commented out.
numeric = {n for n, d in defaults.items() if any(re.fullmatch(r"[\d.]+", x) for x in d)} - {"AI_MONTHLY_LIMIT_USD"}
check("no number is listed with an empty value", not numeric & set(live), numeric & set(live))

# Negative controls: each rule must be able to fail.
check("control: a new variable is noticed", any("ZZ_NEW" in p for p in problems({**reads, "ZZ_NEW": "x.py:1"}, listed, EXEMPT, defaults)))
gone = {k: v for k, v in listed.items() if k != "GOOGLE_MAP_TILES_API_KEY"}
check("control: a removed line is noticed", any("GOOGLE_MAP_TILES_API_KEY" in p for p in problems(reads, gone, EXEMPT, defaults)))
check("control: a dead line is noticed", any("nothing reads" in p for p in problems(reads, {**listed, "ZZ_DEAD": (False, "")}, EXEMPT, defaults)))
check("control: a wrong default is noticed", any("PG_POOL_MAX" in p for p in problems(reads, {**listed, "PG_POOL_MAX": (True, "21")}, EXEMPT, defaults)))
src = 'import os\nKEY = "ZZ_A"\nos.environ.get(KEY)\nfor n in ("ZZ_B", "ZZ_C"):\n    os.getenv(n)\n'
names = set(env_reads.python_reads(src)[0])
check("control: a name in a constant or a loop is found", {"ZZ_A", "ZZ_B", "ZZ_C"} <= names, names)

print("\n%s" % ("%d FAILED" % failed if failed else "all passed"))
sys.exit(1 if failed else 0)
