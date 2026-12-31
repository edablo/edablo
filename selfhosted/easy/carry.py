#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps the settings of a one-file installation across an update (easy/update.sh).

The variables of the compose file may come from a page of the server provider and be in no
file at all. They are read back from the containers, and what compose then makes of the file
is compared with those containers. Run inside the edablo image, on a folder with:
  compose.yml    the compose file as it is (recover)
  env            the project's .env, may be empty (recover)
  inspect.json   `docker inspect` of the project's containers
  rendered.json  `docker compose config --format json` (check, override)

  carry.py recover DIR    prints NAME='value' lines: what is in force and in no .env
  carry.py check DIR      prints "service setting" for each difference; exit 3 when any
  carry.py override DIR   prints a compose file that keeps those values; exit 3 when it cannot
No value is ever printed by `check`.
"""
import json
import os
import re
import sys

# variable -> (service, where, name in the container)
ENV = {v: ("panel", v) for v in (
    "EDABLO_ADDRESS", "EDABLO_TLS", "EDABLO_SETUP_CODE", "ANTHROPIC_API_KEY",
    "AI_MONTHLY_LIMIT_USD", "N8N_WEBHOOK_HOSTS",
    "N8N_WEBHOOK_SECRET", "EDABLO_SMTP_HOST", "EDABLO_SMTP_PORT", "EDABLO_SMTP_SECURITY",
    "EDABLO_SMTP_USER", "EDABLO_SMTP_PASSWORD", "EDABLO_SMTP_FROM", "BASEROW_TRASH_HOURS")}
ENV.update({
    "BASEROW_WORKERS": ("baserow", "BASEROW_AMOUNT_OF_GUNICORN_WORKERS"),
    "BASEROW_FILE_UPLOAD_SIZE_LIMIT_MB": ("baserow", "BASEROW_FILE_UPLOAD_SIZE_LIMIT_MB"),
    "EDABLO_MCP_PANEL_URL": ("mcp", "EDABLO_URL"),
    "EDABLO_PUBLIC_URL": ("mcp", "EDABLO_PUBLIC_URL"),
    "EDABLO_MCP_TOKEN": ("mcp", "EDABLO_TOKEN"),
    "EDABLO_MCP_SECRET": ("mcp", "EDABLO_MCP_SECRET"),
    "EDABLO_MCP_SCOPE": ("mcp", "EDABLO_MCP_SCOPE"),
    "EDABLO_MCP_READ_ONLY": ("mcp", "EDABLO_MCP_READ_ONLY"),
    "EDABLO_MCP_CONFIRM": ("mcp", "EDABLO_MCP_CONFIRM"),
    "EDABLO_MCP_ALLOWED_HOSTS": ("mcp", "EDABLO_MCP_ALLOWED_HOSTS"),
    "CAD_DERIVATIVE_MAX_MB": ("cad", "CAD_DERIVATIVE_MAX_MB"),
    "CAD_DERIVATIVE_TIMEOUT_S": ("cad", "CAD_DERIVATIVE_TIMEOUT_S"),
    "CAD_CACHE_MAX_MB": ("cad", "CAD_CACHE_MAX_MB"),
})
IMAGES = {"POSTGRES_IMAGE": "postgres", "BASEROW_IMAGE": "baserow", "GOTENBERG_IMAGE": "gotenberg",
          "CADDY_IMAGE": "caddy"}
MEMORY = {"PANEL_MEMORY": "panel", "PDF_MEMORY": "gotenberg", "OFFICE_MEMORY": "office", "CAD_MEMORY": "cad"}
PORTS = {"EDABLO_HTTP_PORT": "80/tcp", "EDABLO_HTTPS_PORT": "443/tcp"}
PROFILES = {"mcp": "mcp", "office": "office", "office-gate": "office", "cad": "cad", "cad-gate": "cad"}


def size(text):
    m = re.fullmatch(r"(\d+)\s*([kmg]?)b?", str(text or "0").strip().lower())
    return int(m[1]) * 1024 ** " kmg".index(m[2] or " ") if m else None


def containers(inspected):
    """service -> what its container was made with (one-off `compose run` containers left out)."""
    out = {}
    for c in inspected:
        labels = c["Config"].get("Labels") or {}
        if labels.get("com.docker.compose.oneoff") == "True":
            continue
        host = c.get("HostConfig") or {}
        out[labels.get("com.docker.compose.service")] = {
            "image": c["Config"].get("Image", ""),
            "env": dict(e.split("=", 1) for e in c["Config"].get("Env") or [] if "=" in e),
            "memory": int(host.get("Memory") or 0),
            "ports": {(str(b.get("HostPort")), port) for port, binds in (host.get("PortBindings") or {}).items()
                      for b in binds or []},
        }
    return out


def recover(compose, have, seen):
    """{variable: value} that the containers run with, that differ from the file's own default
    and that the .env (`have`: the names in it) does not give."""
    used = set(re.findall(r"(?<!\$)\$\{([A-Za-z_][A-Za-z0-9_]*)", compose))
    default = dict(re.findall(r"(?<!\$)\$\{([A-Za-z_][A-Za-z0-9_]*):-([^${}]*)\}", compose))
    found = {}

    def put(name, value, usual=None):
        if name in used and name not in have and value is not None \
                and value != (default.get(name, "") if usual is None else usual):
            found[name] = value

    panel = seen.get("panel", {})
    repo, _, tag = panel.get("image", "").rpartition("/")
    name, _, version = tag.partition(":")
    repo = (repo + "/" if repo else "") + name
    put("EDABLO_IMAGE", repo or None, "ghcr.io/edablo/edablo")
    put("EDABLO_VERSION", version or None, "stable")
    for var, (service, key) in ENV.items():
        if service in seen:
            value = seen[service]["env"].get(key)
            if var == "EDABLO_MCP_ALLOWED_HOSTS":
                put(var, value, found.get("EDABLO_ADDRESS", seen.get("panel", {}).get("env", {}).get("EDABLO_ADDRESS", "")))
            elif var == "EDABLO_TLS" and "EDABLO_TLS: ${" not in compose:
                continue
            else:
                put(var, value)
    for var, service in IMAGES.items():
        if service in seen:
            put(var, seen[service]["image"])
    for var, service in MEMORY.items():
        if service in seen and seen[service]["memory"] and seen[service]["memory"] != size(default.get(var)):
            put(var, str(seen[service]["memory"]))
    for var, port in PORTS.items():
        for published, inside in seen.get("caddy", {}).get("ports", ()):
            if inside == port:
                put(var, published)
    if "cad" in seen and seen["cad"]["image"] != f"{repo}:{version.split('@')[0]}-cad":
        put("EDABLO_CAD_IMAGE", seen["cad"]["image"], "")
    return found


def profiles(seen):
    return sorted({PROFILES[s] for s in seen if s in PROFILES})


def differences(rendered, seen):
    """[(service, kind, name, value in the container)] where compose would now do otherwise."""
    out = []
    for service, c in sorted(seen.items()):
        want = (rendered.get("services") or {}).get(service)
        if want is None:
            continue
        if want.get("image") != c["image"]:
            out.append((service, "image", "image", c["image"]))
        for key, value in (want.get("environment") or {}).items():
            if value is not None and value.replace("$$", "$") != c["env"].get(key):
                out.append((service, "environment", key, c["env"].get(key, "")))
        if size(want.get("mem_limit")) != c["memory"]:
            out.append((service, "mem_limit", "memory", str(c["memory"])))
        ports = {(str(p.get("published")), f"{p.get('target')}/{p.get('protocol', 'tcp')}")
                 for p in want.get("ports") or []}
        if ports != c["ports"]:
            out.append((service, "ports", "ports", None))
    return out


def override(found):
    services = {}
    for service, kind, name, value in found:
        entry = services.setdefault(service, {})
        value = value.replace("$", "$$")
        if kind == "environment":
            entry.setdefault("environment", {})[name] = value
        else:
            entry[kind] = value
    return {"services": services}


def main(mode, folder):
    def read(name):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return f.read()

    seen = containers(json.loads(read("inspect.json")))
    if mode == "recover":
        have = set(re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", read("env")))
        found = recover(read("compose.yml"), have, seen)
        for name, value in found.items():
            if "\n" not in value and "\r" not in value and not value.endswith("\\"):
                print(f"{name}='" + value.replace("'", "\\'") + "'")
        # A profile that runs stays on, also when it was chosen on a page or a command line.
        now = re.findall(r"(?m)^\s*(?:export\s+)?COMPOSE_PROFILES\s*=\s*[\"']?([^\"'#\r\n]*)", read("env"))
        chosen = {p.strip() for p in (now[-1] if now else "").split(",") if p.strip()}
        if set(profiles(seen)) - chosen:
            print("COMPOSE_PROFILES='" + ",".join(sorted(chosen | set(profiles(seen)))) + "'")
        return 0
    found = differences(json.loads(read("rendered.json")), seen)
    # The edablo image is what an update changes.
    found = [f for f in found if not (f[1] == "image" and f[0] in ("panel", "jobs", "db-setup", "mcp", "cad", "clean-up"))]
    if mode == "check":
        for service, _, name, _ in found:
            print(service, name)
        return 3 if found else 0
    if any(f[1] == "ports" for f in found):
        return 3
    print(json.dumps(override(found)))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
