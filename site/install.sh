#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# edablo -- install on your own server with one command:
#
#     curl -fsSL https://edablo.com/install.sh | sh
#
# What it does, in this order (read it before you run it):
#   1. checks the server: x86-64, memory, free disk; Ubuntu or Debian is what it knows best;
#   2. on Ubuntu or Debian without Docker: installs Docker Engine and the Compose plugin from
#      Docker's own apt repository (it asks first; EDABLO_INSTALL_PACKAGES=1 = yes);
#      with little memory and little or no swap: offers to add a 2 GB swap file, /swapfile
#      (it asks first; EDABLO_SWAP=1 = yes, 0 = no);
#   3. downloads the release image, prints its digest, checks its signature when it can
#      (EDABLO_VERIFY below) and only then takes the installation files out of it
#      (the folder `selfhosted` of the repository: compose files, backup, restore);
#   4. asks five questions (a password that you type is asked twice), creates .env with
#      init-env.sh and generates every secret; of your password only a hash is written;
#      with a domain it checks that the domain points here and that ports 80 and 443 are free;
#   5. starts the stack, waits until the panel says "installation ready", removes the hash
#      of your password from .env and from the running panel (it is needed only to create the
#      account) and checks that the panel answers (and, with a domain, that HTTPS answers);
#   6. prints the address to open and how the owner signs in.
#
# It sends nothing anywhere: no telemetry, no account, no sign-up. It downloads Docker
# images, and Docker's packages when it installs Docker. No secret is ever printed. Running
# it again is safe: an installation that already has a .env is only started and checked,
# never reconfigured, and no secret is ever generated twice.
#
# Without questions (all optional; a variable that is set is not asked):
#   EDABLO_DIR             where to install                       default: ~/edablo
#   EDABLO_ADMIN_EMAIL     the owner's e-mail (sign-in name)
#   EDABLO_ADMIN_PASSWORD  at least 8 characters, any of them except control characters
#                          (tab, line end); empty = a one-time link in the log
#   EDABLO_DOMAIN          a domain pointing at this server = HTTPS with Caddy;
#                          empty = http://localhost:8080 only
#   EDABLO_TENANT_NAME     your organisation                      default: My company
#   EDABLO_LANGUAGE        en, pl, de, es or it                   default: en
#   EDABLO_MODE            single (default) or multi (README, "One company or many")
#   EDABLO_PORT            the panel's port on 127.0.0.1           default: 8080
#   EDABLO_HTTP_PORT, EDABLO_HTTPS_PORT   Caddy's ports with a domain; default 80 and 443
#                          (other ports only behind a router that forwards 80 and 443)
#   EDABLO_INSTALL_PACKAGES  1 = install Docker and missing tools with apt without asking,
#                          0 = never install anything
#   EDABLO_SWAP            below 6 GB of RAM and without 2 GB of swap: 1 = add /swapfile (2 GB)
#                          without asking, 0 = do not; without a terminal the default is 0
#   EDABLO_IMAGE, EDABLO_VERSION   another image, e.g. your own build (edablo, local)
#   EDABLO_VERSION=sha256:...      exactly the image with this digest and no other (the digest
#                          is in the text of each release); also 1.2.0@sha256:...
#   EDABLO_VERIFY          the signature of the image: not set = checked when cosign 3 or newer
#                          is on this server; 1 = always checked, without cosign from cosign's
#                          own Docker image; 0 = not checked. A wrong or missing signature stops
#                          the installation before anything out of the image runs.
#   BASEROW_WORKERS        Baserow processes; default 3, or 2 below 6 GB of RAM
#   EDABLO_SKIP_CHECKS=1   go on although the server is below the minimum (memory, disk)
#   EDABLO_NO_START=1      do not start edablo. Everything before that still happens: missing
#                          packages (Docker too) are installed, swap is offered, the image is
#                          downloaded and .env is written. To only read, download this script.
#
# The same by hand, step by step: selfhosted/README.md in the repository
# (https://docs.edablo.com/install.html).

set -eu

# Everything is inside main(), called on the last line: a download cut off half-way
# runs nothing.
main() {
  IMAGE="${EDABLO_IMAGE:-ghcr.io/edablo/edablo}"
  VERSION="${EDABLO_VERSION:-stable}"
  DIR="${EDABLO_DIR:-$HOME/edablo}"

  say "edablo installer"
  # Said before anything is installed or downloaded. With an installation that is already
  # there the variable is not used, so it is not judged.
  [ -f "$DIR/.env" ] || { check_variables; read_version; }
  check_system
  install_missing
  find_docker
  check_compose
  offer_swap

  if [ -f "$DIR/.env" ]; then
    FIRST_START=0
    say "There is already an installation in $DIR (it has a .env). Starting it;"
    say "your settings in .env and your files do not change."
    cd "$DIR"
    clean_up_on_exit
    load_env_reader
    clean_old_password
  else
    check_disk
    fetch_files
    cd "$DIR"
    clean_up_on_exit
    load_env_reader
    configure
  fi

  if [ "${EDABLO_NO_START:-}" = 1 ]; then
    say "Prepared in $DIR. Start it with:  cd $DIR && $DOCKER compose up -d"
    if [ -n "$(env_val EDABLO_ADMIN_PASSWORD_HASH)" ]; then
      say "Your password works from the first start on. It is not in .env: only its hash is, in the"
      say "line EDABLO_ADMIN_PASSWORD_HASH. Delete that line once you can sign in."
    fi
    exit 0
  fi
  start
  forget_password
  check_health
  finish
}

say()  { printf '%s\n' "$*"; }
step() { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*"; }
die()  { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
# .env is replaced through .env.new, which holds the same secrets: whatever ends this script,
# that file does not stay. A Ctrl+C at the password question also gives the echo back.
ENV_NEW=""
clean_up_on_exit() {
  ENV_NEW="$PWD/.env.new"
  trap 'rm -f "$ENV_NEW"; old_password_note' EXIT
  trap 'stty echo </dev/tty 2>/dev/null || true; exit 130' INT TERM HUP
}
has()  { command -v "$1" >/dev/null 2>&1; }

# ── 1. the server ────────────────────────────────────────────────────────────
OS_ID=""; OS_CODENAME=""
check_system() {
  step "This server"
  case "$(uname -m)" in
    x86_64|amd64) ;;
    *) die "This server is $(uname -m). The edablo images are built for x86-64 (amd64) only." ;;
  esac
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    OS_NAME=$(. /etc/os-release && printf '%s' "${PRETTY_NAME:-$ID}")
    # The family decides where Docker's packages come from; a derivative (Mint, Pop!_OS)
    # uses the codename of the Ubuntu or Debian release it is built on.
    OS_ID=$(. /etc/os-release && case " $ID ${ID_LIKE:-} " in
      *" ubuntu "*) echo ubuntu ;; *" debian "*) echo debian ;; *) echo "$ID" ;; esac)
    OS_CODENAME=$(. /etc/os-release && printf '%s' "${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}")
    [ "$OS_ID" = debian ] && OS_CODENAME=$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")
  else
    OS_NAME=$(uname -s)
  fi
  case "$OS_ID" in
    ubuntu|debian) say "System    $OS_NAME" ;;
    *) say "System    $OS_NAME (not Ubuntu or Debian: it works where Docker works, but this"
       say "          installer cannot install Docker for you here)" ;;
  esac
  cpus=$(nproc 2>/dev/null || echo 1)
  kb=$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo 2>/dev/null || echo 0)
  MEM_KB=${kb:-0}
  say "CPU       $cpus core(s)"
  say "Memory    $((MEM_KB / 1024)) MB"
  # Empty when it cannot be read: then nothing is said about swap.
  SWAP_KB=$(awk '/^SwapTotal:/ { print $2 }' /proc/meminfo 2>/dev/null || true)
  [ -z "$SWAP_KB" ] || say "Swap      $((SWAP_KB / 1024)) MB"
  [ "$cpus" -ge 2 ] || warn "2 CPU cores are the minimum; with 1 the first start takes very long."
  # A "4 GB" server reports a little less than 4 GB: the line is drawn below that.
  if [ "$MEM_KB" -gt 0 ] && [ "$MEM_KB" -lt 3400000 ]; then
    below_minimum "Memory: $((MEM_KB / 1024)) MB. edablo needs 4 GB (it uses about 2.4 GB at rest)."
  fi
}

# below_minimum "why" -- stops, unless EDABLO_SKIP_CHECKS=1
below_minimum() {
  if [ "${EDABLO_SKIP_CHECKS:-}" = 1 ]; then warn "$1 Going on (EDABLO_SKIP_CHECKS=1)."; return 0; fi
  die "$1
    To try anyway: EDABLO_SKIP_CHECKS=1 (it may run out of memory or disk)."
}

# Free space where the images and the data go (Docker's data folder) and where the
# installation folder goes. The images alone take several GB.
check_disk() {
  root=$($DOCKER info --format '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)
  for where in "$root" "$DIR"; do
    p=$where
    while [ ! -d "$p" ] && [ "$p" != / ]; do p=$(dirname "$p"); done
    free=$(df -Pk "$p" 2>/dev/null | awk 'NR == 2 { print $4 }')
    [ -n "$free" ] || continue
    say "Disk      $((free / 1048576)) GB free for $where"
    if [ "$free" -lt 10485760 ]; then
      below_minimum "Only $((free / 1048576)) GB free for $where. The images need several GB and your data more: at least 10 GB free, 30 GB of disk in all."
    fi
  done
}

# ── 2. Docker and the tools ──────────────────────────────────────────────────
SUDO=""
need_root() {
  if [ "$(id -u)" = 0 ]; then SUDO=""
  elif has sudo; then SUDO="sudo"
  else die "Installing packages needs root. Run this as root, or install sudo."
  fi
}

# ask_yes VAR "question" -- yes when VAR is 1/yes, no when 0/no, else asks (Enter = yes).
# Without a terminal and without VAR the answer is no.
ask_yes() {
  eval "v=\${$1:-}"
  case "$v" in 1|y|yes|Y|YES) return 0 ;; 0|n|no|N|NO) return 1 ;; esac
  open_tty
  [ "$TTY" = none ] && return 1
  printf '%s [Y/n]: ' "$2" >/dev/tty
  read -r answer </dev/tty || answer=""
  case "$answer" in ""|y|Y|yes|Yes|YES) return 0 ;; *) return 1 ;; esac
}

# What is missing, installed in one go with apt (asks once). Docker comes from Docker's own
# repository (docs.docker.com/engine/install/ubuntu and /debian, "Install using the apt
# repository"), not from the distribution, whose packages are older.
install_missing() {
  tools=""
  for t in openssl tar awk sed grep; do has "$t" || tools="$tools $t"; done
  # Without either of them the health check at the end cannot ask the panel from outside.
  has curl || has wget || tools="$tools curl"
  need_docker=0; has docker || need_docker=1
  need_compose=0
  [ "$need_docker" = 0 ] && ! docker compose version >/dev/null 2>&1 \
    && ! sudo_docker compose version >/dev/null 2>&1 && need_compose=1
  [ -z "$tools" ] && [ "$need_docker" = 0 ] && [ "$need_compose" = 0 ] && return 0

  step "Missing on this server"
  [ -n "$tools" ] && say "Tools:    $tools"
  [ "$need_docker" = 1 ] && say "Docker Engine and the Compose plugin"
  [ "$need_compose" = 1 ] && say "The Docker Compose plugin"
  case "$OS_ID" in ubuntu|debian) ;; *)
    die "Install them and run this again. Docker: https://docs.docker.com/engine/install/" ;;
  esac
  has apt-get || die "apt-get is missing; install the above by hand and run this again."
  if ! ask_yes EDABLO_INSTALL_PACKAGES "Install them now with apt (Docker from download.docker.com)?"; then
    die "Nothing was installed. On $OS_NAME, Docker:
    https://docs.docker.com/engine/install/$OS_ID/
then run this again. Or let this installer do it: EDABLO_INSTALL_PACKAGES=1"
  fi
  need_root
  export DEBIAN_FRONTEND=noninteractive
  say "apt-get update..."
  apt_q update || die "apt-get update failed. Is the network up?"
  pkgs=""
  for t in $tools; do
    case "$t" in awk) pkgs="$pkgs mawk" ;; *) pkgs="$pkgs $t" ;; esac
  done
  if [ "$need_docker" = 1 ] || [ "$need_compose" = 1 ]; then
    pkgs="$pkgs ca-certificates curl"
  fi
  if [ -n "$pkgs" ]; then
    say "Installing:$pkgs"
    # shellcheck disable=SC2086
    apt_q install --no-install-recommends $pkgs || die "Installing$pkgs failed."
  fi
  if [ "$need_docker" = 1 ] || [ "$need_compose" = 1 ]; then
    if [ ! -f /etc/apt/sources.list.d/docker.list ]; then
      [ -n "$OS_CODENAME" ] || die "Cannot tell the release of $OS_NAME (VERSION_CODENAME in /etc/os-release)."
      say "Adding Docker's apt repository (download.docker.com/linux/$OS_ID $OS_CODENAME)"
      $SUDO install -m 0755 -d /etc/apt/keyrings
      $SUDO curl -fsSL "https://download.docker.com/linux/$OS_ID/gpg" -o /etc/apt/keyrings/docker.asc \
        || die "Could not download Docker's signing key."
      $SUDO chmod a+r /etc/apt/keyrings/docker.asc
      printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
        "$(dpkg --print-architecture)" "$OS_ID" "$OS_CODENAME" \
        | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
      apt_q update || die "apt-get update with Docker's repository failed."
    fi
    if [ "$need_docker" = 1 ]; then
      say "Installing Docker Engine and the Compose plugin (a minute or two)..."
      apt_q install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin \
        || die "Installing Docker failed."
    else
      apt_q install docker-compose-plugin || die "Installing the Compose plugin failed."
    fi
    start_docker_service
  fi
}

# apt_q ARGS -- apt-get without questions; its output goes to a temporary file that is shown
# only when it fails (apt writes warnings to stderr that mean nothing here).
apt_q() {
  log=$(mktemp)
  # shellcheck disable=SC2086
  if $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -y -q -o Dpkg::Use-Pty=0 "$@" >"$log" 2>&1; then
    rm -f "$log"; return 0
  fi
  tail -n 20 "$log" >&2; rm -f "$log"; return 1
}

start_docker_service() {
  if [ -d /run/systemd/system ]; then
    $SUDO systemctl enable --now docker >/dev/null 2>&1 || true
  else
    $SUDO service docker start >/dev/null 2>&1 || true
  fi
  i=0
  while ! sudo_docker info >/dev/null 2>&1 && ! docker info >/dev/null 2>&1; do
    i=$((i + 1)); [ $i -gt 30 ] && die "Docker was installed but does not start. See: sudo journalctl -u docker"
    sleep 1
  done
}

# docker through sudo, without asking for a password (only to look)
sudo_docker() { [ "$(id -u)" != 0 ] && has sudo && sudo -n docker "$@"; }

# DOCKER is "docker", or "sudo docker" for a user who may not use Docker. This installer never
# puts anybody into the group docker: that is as good as root, so it only says how (T2656).
find_docker() {
  step "Docker"
  has docker || die "Docker is not installed. On Ubuntu or Debian run this again and answer yes,
or follow https://docs.docker.com/engine/install/"
  if docker info >/dev/null 2>&1; then
    DOCKER=docker
  elif [ "$(id -u)" != 0 ] && has sudo && sudo docker info >/dev/null 2>&1; then
    DOCKER="sudo docker"
    say "Docker needs root here, so this installer uses sudo, and so do the commands it prints."
    say "Only if you want docker without sudo: sudo usermod -aG docker \$USER, then sign in again."
    say "Whoever is in the group docker has full control of the server."
  else
    die "Docker is installed but does not answer (docker info failed). Is the service running?
    sudo systemctl start docker"
  fi
  say "Docker $($DOCKER version --format '{{.Server.Version}}' 2>/dev/null || echo '?')"
}

# The compose file needs Compose 2.20 or newer (include of profiles, `name:`).
check_compose() {
  v=$($DOCKER compose version --short 2>/dev/null) || die "The Docker Compose plugin is missing.
    Ubuntu/Debian: sudo apt-get install docker-compose-plugin"
  v=${v#v}
  major=${v%%.*}; rest=${v#*.}; minor=${rest%%.*}
  case "$major$minor" in *[!0-9]*|"") die "Cannot read the Compose version ($v)." ;; esac
  if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 20 ]; }; then
    die "Docker Compose $v is too old; 2.20 or newer is needed (sudo apt-get install docker-compose-plugin)."
  fi
  say "Compose $v"
}

# ── swap ─────────────────────────────────────────────────────────────────────
# A server with 4 GB of RAM and no swap can stop answering altogether, SSH included, when
# several things need memory at once. This adds /swapfile (2 GB) after a yes. A swap or a
# /swapfile that is already there is never changed. All or nothing: when a step fails, what
# was made is removed again and the installation goes on without it.
swap_by_hand() {
  say "To add it yourself, now or later:"
  say "    sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile"
  say "    sudo mkswap /swapfile && sudo swapon /swapfile"
  say "    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab"
}

offer_swap() {
  [ "$MEM_KB" -gt 0 ] && [ "$MEM_KB" -lt 6000000 ] || return 0
  # 2 GB of swap reports a little less than 2 GB: the line is drawn below that.
  [ -n "$SWAP_KB" ] && [ "$SWAP_KB" -lt 1900000 ] || return 0
  step "Swap"
  say "This server has $((MEM_KB / 1024)) MB of memory and $((SWAP_KB / 1024)) MB of swap. With less than 2 GB of swap"
  say "it can stop answering when edablo needs more memory for a moment."
  if [ -e /swapfile ] || [ -L /swapfile ]; then
    warn "/swapfile is already there, so this installer leaves it alone and adds no swap."
    say  "         What is in use: swapon --show"
    return 0
  fi
  # On a new installation the images still have to fit (check_disk asks for 10 GB).
  need=4194304
  [ -f "$DIR/.env" ] || [ "${EDABLO_SKIP_CHECKS:-}" = 1 ] || need=12582912
  free=$(df -Pk / 2>/dev/null | awk 'NR == 2 { print $4 }')
  if [ "${free:-0}" -lt "$need" ]; then
    warn "no swap added: $((${free:-0} / 1048576)) GB free on /, and it takes $((need / 1048576)) GB (2 GB for the file, the rest to work)."
    return 0
  fi
  if [ "$(id -u)" = 0 ]; then SUDO=""
  elif has sudo; then SUDO="sudo"
  else
    warn "no swap added: that needs root, and there is no sudo here."
    swap_by_hand
    return 0
  fi
  if ! ask_yes EDABLO_SWAP "Add a 2 GB swap file (/swapfile, also after a restart)?"; then
    warn "no swap added."
    swap_by_hand
    return 0
  fi
  if make_swap; then
    say "Swap      2 GB added in /swapfile and written to /etc/fstab"
  else
    warn "no swap added: $SWAP_ERR"
    say  "         Some file systems (btrfs, zfs) and containers (LXC, OpenVZ) do not allow a swap"
    say  "         file; there, add swap the way your system or provider describes."
    say  "         What was made has been removed. The installation goes on."
  fi
}

# as_root COMMAND... -- its output is kept in SWAP_ERR, for the message when it fails
as_root() { SWAP_ERR=$($SUDO "$@" 2>&1); }

make_swap() {
  # mkswap and swapon live in sbin, which `su` and some users do not have in PATH.
  PATH="$PATH:/usr/sbin:/sbin"
  # noclobber: the file is made here or not at all, so undo_swap removes only our own.
  as_root sh -c 'umask 077; set -C; : >/swapfile' || { SWAP_ERR="cannot create /swapfile (${SWAP_ERR:-no permission})"; return 1; }
  trap 'undo_swap; exit 130' INT TERM HUP
  if as_root fallocate -l 2G /swapfile && as_root chmod 600 /swapfile \
    && as_root mkswap /swapfile && as_root swapon /swapfile && swap_is_on && swap_in_fstab; then
    trap - INT TERM HUP
    return 0
  fi
  undo_swap
  trap - INT TERM HUP
  return 1
}

swap_is_on() {
  awk '$1 == "/swapfile" { on = 1 } END { exit !on }' /proc/swaps 2>/dev/null && return 0
  SWAP_ERR="the system does not list /swapfile as swap"; return 1
}

# One line in /etc/fstab, unless there is one. A last line without a line end is closed first:
# otherwise ours would be glued to it and break both.
swap_in_fstab() {
  if awk '$1 == "/swapfile" { on = 1 } END { exit !on }' /etc/fstab 2>/dev/null; then return 0; fi
  as_root sh -c '[ ! -s /etc/fstab ] || [ -z "$(tail -c 1 /etc/fstab)" ] || echo >>/etc/fstab
    echo "/swapfile none swap sw 0 0" >>/etc/fstab'
}

undo_swap() {
  $SUDO swapoff /swapfile >/dev/null 2>&1 || true
  $SUDO rm -f /swapfile || true
}

# ── 3. the installation files ────────────────────────────────────────────────
# The installation files travel inside the image (/app/selfhosted), so the files always
# match the version that runs them, and there is nothing else to download.
fetch_files() {
  ref="$IMAGE:$VERSION"; [ -z "$DIGEST" ] || ref="$IMAGE@$DIGEST"
  step "Downloading $ref (several minutes the first time)"
  if ! $DOCKER pull "$ref"; then
    if $DOCKER image inspect "$ref" >/dev/null 2>&1; then
      say "Could not download it; using the copy already on this server."
    else
      die "Could not download $ref. Check the network, or the name in EDABLO_IMAGE / EDABLO_VERSION."
    fi
  fi
  check_image
  mkdir -p "$DIR"
  # The files belong to whoever installs, with ordinary modes whatever the archive or this
  # user's umask says: containers read some of them (Caddyfile, db-setup.sh). None is secret.
  (umask 022
   $DOCKER run --rm --no-healthcheck --network none --entrypoint tar "$ref" -C /app/selfhosted -cf - . \
     | tar -xf - --no-same-owner --no-same-permissions -C "$DIR") || die "Could not take the installation files out of the image."
  [ -f "$DIR/docker-compose.yml" ] && [ -f "$DIR/init-env.sh" ] \
    || die "The image has no installation files in /app/selfhosted."
  for f in init-env.sh backup.sh update.sh restore.sh verify.sh routes.sh recovery.sh db-setup.sh; do
    [ ! -f "$DIR/$f" ] || chmod 755 "$DIR/$f"
  done
  say "Installation files in $DIR"
}

# ── which image, and who built it ────────────────────────────────────────────
# read_version -- splits a digest off EDABLO_VERSION: "sha256:..." or "1.2.0@sha256:...".
# With a digest, Docker itself refuses an image with any other content.
DIGEST=""
read_version() {
  case "${EDABLO_VERIFY:-}" in ""|0|1) ;; *) die "EDABLO_VERIFY must be 1 or 0." ;; esac
  case "$VERSION" in
    sha256:*) DIGEST=$VERSION; VERSION="" ;;
    ?*@*) DIGEST=${VERSION#*@}; VERSION=${VERSION%%@*} ;;
    *) return 0 ;;
  esac
  hex=${DIGEST#sha256:}
  [ "$hex" != "$DIGEST" ] && [ "${#hex}" = 64 ] || hex=x
  case "$hex" in *[!0-9a-f]*)
    die "EDABLO_VERSION: a digest is sha256: and 64 characters 0-9 a-f, like in the text of the release." ;;
  esac
}

# check_image -- says which image was downloaded and checks who built it. From here on $ref is
# that image by its digest, so nothing can be exchanged between the check and its use. A
# version with a digest goes into .env as tag@digest: compose needs the tag in front.
check_image() {
  got=$DIGEST
  [ -n "$got" ] || got=$($DOCKER image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$ref" 2>/dev/null \
    | awk -v name="$IMAGE@" 'index($0, name) == 1 { print substr($0, length(name) + 1); exit }')
  if [ -n "$got" ]; then
    ref="$IMAGE@$got"
    say "Digest    $got"
  else
    say "Digest    none: this image was built or loaded on this server, not downloaded"
  fi
  if [ -n "$DIGEST" ]; then
    if [ -z "$VERSION" ]; then
      VERSION=$($DOCKER image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$ref" 2>/dev/null || true)
      case "$VERSION" in ""|[!A-Za-z0-9_]*|*[!A-Za-z0-9_.-]*) VERSION=pinned ;; esac
    fi
    check_signature
    VERSION="$VERSION@$DIGEST"
  else
    check_signature
  fi
}

# check_signature -- was the image $got built by the release workflow of the public repository?
# The signature is GitHub's build provenance, stored next to the image; nobody holds a key.
# selfhosted/verify.sh asks the same question about an update.
SIGNED_IMAGE=ghcr.io/edablo/edablo
SIGNED_BY='^https://github\.com/edablo/edablo/\.github/workflows/release-image\.yml@refs/tags/v'
COSIGN_IMAGE=ghcr.io/sigstore/cosign/cosign:v3.1.7@sha256:14c59b6bf8c81a92558aef3628978860e0ca4997797cff8d1bb363d61266134d
check_signature() {
  verify=${EDABLO_VERIFY:-}
  case "$verify" in
    0) say "Signature not checked (EDABLO_VERIFY=0)"; return 0 ;;
  esac
  if [ "$IMAGE" != "$SIGNED_IMAGE" ]; then
    [ "$verify" != 1 ] || die "EDABLO_VERIFY=1: only $SIGNED_IMAGE is signed by edablo, not $IMAGE."
    say "Signature not checked: $IMAGE is not the image that edablo publishes"
    return 0
  fi
  major=0
  if has cosign; then
    major=$(cosign version 2>&1 | sed -n 's/^GitVersion: *v\{0,1\}\([0-9][0-9]*\)\..*/\1/p')
  fi
  if [ "${major:-0}" -ge 3 ]; then cosign=cosign
  elif [ "$verify" = 1 ]; then cosign="$DOCKER run --rm $COSIGN_IMAGE"
  else
    say "Signature not checked: no cosign 3 or newer here (EDABLO_VERIFY=1 checks it without installing anything)"
    return 0
  fi
  [ -n "$got" ] || die "The signature of $IMAGE cannot be checked: this copy was not downloaded from the registry.
    If you put it on this server yourself: EDABLO_VERIFY=0"
  # A version number must have been built from the tag of exactly that version.
  by=$SIGNED_BY
  case "$VERSION" in [0-9]*.*) by="$by$(printf '%s' "$VERSION" | sed 's/[.+]/\\&/g')\$" ;; esac
  # shellcheck disable=SC2086
  if why=$($cosign verify-attestation --type slsaprovenance1 --certificate-identity-regexp "$by" \
      --certificate-oidc-issuer https://token.actions.githubusercontent.com "$ref" 2>&1 >/dev/null); then
    say "Signature valid: built by the release workflow of github.com/edablo/edablo"
    return 0
  fi
  printf '%s\n' "$why" | tail -n 5 >&2
  die "The signature of this image could not be confirmed, so nothing out of it was run:
    $ref
    What cosign says is above. Versions up to 1.1.0 have no signature; a server that cannot reach
    the internet cannot check one. To install without the check: EDABLO_VERIFY=0"
}

# env_get NAME -- the value in .env, read the way compose reads it (env-read.sh, which
# came with the installation files). Older installations without it: a plain read.
load_env_reader() {
  if [ -f ./env-read.sh ]; then
    # shellcheck disable=SC1091
    . ./env-read.sh
  else
    env_get() { sed -n "s/^$1=//p" "${2:-.env}" | tail -1 | tr -d "'\""; }
  fi
}
env_val() { env_get "$1" 2>/dev/null || true; }

# ── 4. settings ──────────────────────────────────────────────────────────────
# Questions go to the terminal even when this script arrives through a pipe.
TTY=""
open_tty() {
  if [ -z "$TTY" ]; then
    if (exec </dev/tty) 2>/dev/null; then TTY=/dev/tty; else TTY=none; fi
  fi
}
# ask VAR "question" default   -- keeps a value already set in the environment
ask() {
  eval "isset=\${$1+x}"
  [ -n "$isset" ] && return 0
  open_tty
  if [ "$TTY" = none ]; then eval "$1=\$3"; return 0; fi
  if [ -n "$3" ]; then printf '%s [%s]: ' "$2" "$3" >/dev/tty; else printf '%s: ' "$2" >/dev/tty; fi
  read -r answer </dev/tty || answer=""
  [ -n "$answer" ] || answer=$3
  eval "$1=\$answer"
}
ask_secret() {
  eval "isset=\${$1+x}"
  [ -n "$isset" ] && return 0
  open_tty
  if [ "$TTY" = none ]; then eval "$1="; return 0; fi
  stty -echo </dev/tty 2>/dev/null || true
  printf '%s: ' "$2" >/dev/tty
  IFS= read -r answer </dev/tty || answer=""     # spaces at either end are part of it
  stty echo </dev/tty 2>/dev/null || true
  printf '\n' >/dev/tty
  eval "$1=\$answer"
}

# *_problem VALUE -- prints why VALUE cannot be used; nothing = it can. Every printable
# character can be saved (env_quoted). Characters are counted, not bytes: the panel counts
# them, and a letter like the Polish "z" with a dot is two bytes.
chars() { printf '%s' "$1" | LC_ALL=C tr -d '\200-\277' | wc -c; }
CONTROL="it has a tab, a line end or another control character in it (arrow keys add them)"
password_problem() {
  case "$1" in *[[:cntrl:]]*) echo "$CONTROL"; return 0 ;; esac
  [ "$(chars "$1")" -ge 8 ] || echo "it is too short (at least 8 characters)"
}
email_problem() {
  case "$1" in
    *[[:cntrl:]]*) echo "$CONTROL" ;;
    *[[:space:]]*) echo "it has a space in it" ;;
    *@*@*) echo "it has more than one @" ;;
    ?*@?*.?*) ;;
    *) echo "it is not an e-mail address (like name@example.com)" ;;
  esac
}
# Empty is allowed (the panel then takes its own default).
name_problem() {
  case "$1" in *[[:cntrl:]]*) echo "$CONTROL"; return 0 ;; esac
  t=$(printf '%s' "$1" | sed 's/^ *//; s/ *$//')
  [ -z "$t" ] || [ "$(chars "$t")" -ge 2 ] || echo "it is too short (at least 2 characters)"
}
# check_variable NAME CHECK -- a variable that is set and cannot be used stops the installer
check_variable() {
  eval "v=\${$1:-}"
  [ -n "$v" ] || return 0
  why=$($2 "$v")
  [ -z "$why" ] || die "$1 cannot be used: $why."
}
check_variables() {
  check_variable EDABLO_ADMIN_EMAIL email_problem
  check_variable EDABLO_ADMIN_PASSWORD password_problem
  check_variable EDABLO_TENANT_NAME name_problem
}

# The owner's password. Typed here, it is typed twice: nobody sees what was typed, and with
# a typo in it the owner could not sign in. A value from the environment is taken as it is
# (main() has already checked it).
ask_password() {
  while :; do
    typed=1; [ -z "${EDABLO_ADMIN_PASSWORD+x}" ] || typed=0
    ask_secret EDABLO_ADMIN_PASSWORD "Password, at least 8 characters (Enter = a one-time link instead)"
    [ -n "$EDABLO_ADMIN_PASSWORD" ] || return 0
    [ "$typed" = 1 ] && [ "$TTY" != none ] || return 0
    why=$(password_problem "$EDABLO_ADMIN_PASSWORD")
    if [ -n "$why" ]; then
      say "That password cannot be used: $why."; unset EDABLO_ADMIN_PASSWORD; continue
    fi
    unset PASSWORD_AGAIN
    ask_secret PASSWORD_AGAIN "The same password again"
    [ "$PASSWORD_AGAIN" != "$EDABLO_ADMIN_PASSWORD" ] || { unset PASSWORD_AGAIN; return 0; }
    say "The two passwords are not the same. Once more."
    unset EDABLO_ADMIN_PASSWORD
  done
}

# env_quoted VALUE -- VALUE as it is written in .env, so that docker compose and env-read.sh
# read back exactly VALUE (checked against the real compose: e2e_env_password.py). Single
# quotes, where everything stands for itself; but they cannot say a quote (Compose 2.20 keeps
# the backslash of \', newer ones drop it) or an odd number of backslashes at the end. Such a
# value goes in double quotes, with \ " and $ escaped. The value goes through pipes, never on
# a command line.
env_quoted() {
  case "$1" in *[!A-Za-z0-9@._:/,+=-]*) ;; *) printf '%s' "$1"; return 0 ;; esac
  if printf '%s\n' "$1" | awk '/\047/ || /(^|[^\\])(\\\\)*\\$/ { no = 1 } END { exit no }'; then
    printf "'%s'" "$1"
  else
    printf '"%s"' "$(printf '%s' "$1" | sed 's/[\\"$]/\\&/g')"
  fi
}

# setenv KEY VALUE -- replaces the line KEY=... of .env, or adds it. A value with any
# character outside the plain set is written in single quotes (.env.example, line 3); the
# owner's e-mail and password and the organisation's name may hold quotes and backslashes too
# (env_quoted). The value travels in the environment, never on a command line (ps would show it).
# Every form of the line that env-read.sh reads is replaced (`export NAME=`, spaces).
setenv() {
  case "$1" in
    EDABLO_ADMIN_EMAIL|EDABLO_ADMIN_PASSWORD|EDABLO_TENANT_NAME)
      case "$2" in *[[:cntrl:]]*) die "$1 cannot be used: $CONTROL." ;; esac ;;
    *) one_line "$1" "$2" ;;
  esac
  val=$(env_quoted "$2")
  (umask 077 && K=$1 V=$val awk 'BEGIN { k = ENVIRON["K"]; v = ENVIRON["V"] }
    { line = $0; sub(/^[ \t]+/, "", line); sub(/^export[ \t]+/, "", line)
      name = substr(line, 1, index(line, "=") - 1); sub(/[ \t]+$/, "", name) }
    name == k { if (!done) print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }' .env > .env.new && chmod 600 .env.new) && mv .env.new .env \
    || die "Could not write $1 to .env (is the disk full?)."
}

# one_line NAME VALUE -- a value with a line end in it would write a second setting into .env
one_line() {
  case "$2" in
    *"
"*|*"$(printf '\r')"*) die "$1 must be one line of text." ;;
    *"'"*) die "$1 cannot contain a single quote (')." ;;
    *\\) die "$1 cannot end with a backslash." ;;      # in .env it would swallow the closing quote
  esac
}

configure() {
  step "Settings"
  say "Press Enter to take the value in [brackets]."
  while :; do
    ask EDABLO_ADMIN_EMAIL "Your e-mail (you sign in with it)" ""
    why=$(email_problem "$EDABLO_ADMIN_EMAIL")
    [ -n "$why" ] || break
    [ "$TTY" = none ] && die "Set EDABLO_ADMIN_EMAIL to your e-mail address (there is no terminal to ask on)."
    say "That e-mail cannot be used: $why."; unset EDABLO_ADMIN_EMAIL
  done
  ask_password
  while :; do
    ask EDABLO_DOMAIN "Domain pointing at this server, for HTTPS (Enter = localhost only, for now)" ""
    d=$(printf '%s' "$EDABLO_DOMAIN" | tr 'A-Z' 'a-z')
    d=${d#https://}; d=${d#http://}; d=${d%/}
    EDABLO_DOMAIN=$d
    valid_domain "$d" && break
    [ "$TTY" = none ] && die "EDABLO_DOMAIN \"$d\" is not a domain name (like panel.example.com)."
    say "That is not a domain name (like panel.example.com)."; unset EDABLO_DOMAIN
  done
  while :; do
    ask EDABLO_TENANT_NAME "Name of your organisation" "My company"
    why=$(name_problem "$EDABLO_TENANT_NAME")
    [ -n "$why" ] || break
    say "That name cannot be used: $why."; unset EDABLO_TENANT_NAME
  done
  ask EDABLO_LANGUAGE "Language of the first pages: en, pl, de, es, it" "en"
  case "$EDABLO_LANGUAGE" in en|pl|de|es|it) ;; *) die "EDABLO_LANGUAGE must be en, pl, de, es or it." ;; esac
  # Everything is checked before .env exists: one made halfway would count as an installation.
  one_line EDABLO_IMAGE "$IMAGE"
  one_line EDABLO_VERSION "$VERSION"
  for k in EDABLO_PORT EDABLO_HTTP_PORT EDABLO_HTTPS_PORT; do
    eval "v=\${$k:-}"
    case "$v" in *[!0-9]*|??????*) die "$k must be a port number." ;; esac
  done
  case "${BASEROW_WORKERS:-}" in
    "") ;;
    *[!0-9]*|0*|???*) die "BASEROW_WORKERS must be a number from 1 to 99." ;;
  esac
  mode=${EDABLO_MODE:-single}
  case "$mode" in single|multi) ;; *) die "EDABLO_MODE must be single or multi." ;; esac
  [ "$mode" = multi ] && [ -z "$EDABLO_DOMAIN" ] \
    && say "Many companies without a domain: they work at <name>.localhost on this computer only."

  step "Ports"
  port_free "${EDABLO_PORT:-8080}" "the panel (127.0.0.1:${EDABLO_PORT:-8080})"
  if [ -n "$EDABLO_DOMAIN" ]; then
    port_free "${EDABLO_HTTP_PORT:-80}" "HTTP (the certificate is requested over it)"
    port_free "${EDABLO_HTTPS_PORT:-443}" "HTTPS"
    check_dns "$EDABLO_DOMAIN"
  fi

  PASSWORD_HASH=""
  if [ -n "$EDABLO_ADMIN_PASSWORD" ] && ! hash_password "$EDABLO_ADMIN_PASSWORD" "$IMAGE:$VERSION"; then
    warn "this version of edablo cannot take your password without writing it to .env in clear"
    say  "         text, so it is not used. You set it with a one-time link instead, shown at the end."
  fi
  unset EDABLO_ADMIN_PASSWORD

  # init-env.sh creates .env from .env.example and generates the secrets; its question
  # (one company or many) is answered by EDABLO_MODE. Its output names no secret, and it
  # is not shown anyway.
  EDABLO_MODE=$mode ./init-env.sh </dev/null >/dev/null
  setenv EDABLO_ADMIN_EMAIL "$EDABLO_ADMIN_EMAIL"
  [ -z "$PASSWORD_HASH" ] || setenv EDABLO_ADMIN_PASSWORD_HASH "$PASSWORD_HASH"
  setenv EDABLO_TENANT_NAME "$EDABLO_TENANT_NAME"
  setenv EDABLO_LANGUAGE "$EDABLO_LANGUAGE"
  setenv EDABLO_IMAGE "$IMAGE"
  setenv EDABLO_VERSION "$VERSION"
  for k in EDABLO_PORT EDABLO_HTTP_PORT EDABLO_HTTPS_PORT; do
    eval "v=\${$k:-}"
    [ -n "$v" ] || continue
    setenv "$k" "$v"
  done
  [ -n "${EDABLO_PORT:-}" ] && [ -z "$EDABLO_DOMAIN" ] && setenv EDABLO_PUBLIC_URL "http://localhost:$EDABLO_PORT"
  if [ -n "$EDABLO_DOMAIN" ]; then
    setenv EDABLO_DOMAIN "$EDABLO_DOMAIN"
    setenv COMPOSE_PROFILES "pdf,https"
    setenv EDABLO_PUBLIC_URL "https://$EDABLO_DOMAIN"
  fi
  if [ -z "${BASEROW_WORKERS:-}" ]; then
    BASEROW_WORKERS=3; [ "$MEM_KB" -gt 0 ] && [ "$MEM_KB" -lt 6000000 ] && BASEROW_WORKERS=2
  fi
  setenv BASEROW_WORKERS "$BASEROW_WORKERS"
  say "Created $DIR/.env with generated secrets (keep it private, back it up with the data)."
}

# valid_domain NAME -- empty (no domain) or labels of a-z 0-9 - separated by dots
valid_domain() {
  [ -z "$1" ] && return 0
  case "$1" in *..*|.*|*.|-*|*-.*|*.-*|*-) return 1 ;; *.*) ;; *) return 1 ;; esac
  case "$1" in *[!a-z0-9.-]*) return 1 ;; esac
  [ "${#1}" -le 253 ]
}

# port_free PORT "what" -- stops when something already listens on it. Without `ss` it
# cannot tell and says so.
port_free() {
  if ! has ss; then printf 'Port %-5s cannot check (no ss); it must be free for %s\n' "$1" "$2"; return 0; fi
  if ss -Hltn "sport = :$1" 2>/dev/null | grep -q .; then
    die "Port $1 is taken on this server, and edablo needs it for $2.
    What holds it: sudo ss -ltnp 'sport = :$1'"
  fi
  printf 'Port %-5s free\n' "$1"
}

# check_dns NAME -- does the domain point at this server? A warning, not a stop: behind a
# NAT (some clouds) the server does not see its public address, and DNS can be set later.
check_dns() {
  addrs=$(getent ahosts "$1" 2>/dev/null | awk '{ print $1 }' | sort -u | tr '\n' ' ')
  if [ -z "$addrs" ]; then
    warn "$1 does not resolve yet. Point it at this server (an A record); HTTPS works from"
    say  "         the moment it does: the certificate is requested by itself."
    return 0
  fi
  mine=$(ip -o addr show 2>/dev/null | awk '{ sub(/\/.*/, "", $4); print $4 }' | tr '\n' ' ')
  for a in $addrs; do
    case " $mine " in *" $a "*) say "DNS       $1 -> $a (this server)"; return 0 ;; esac
  done
  warn "$1 points at $addrs, and this server's own addresses are: ${mine:-unknown}."
  say  "         Fine if this server is behind a NAT that forwards ports 80 and 443 to it;"
  say  "         otherwise fix the A record: no certificate can be issued before it is right."
}

# ── 5. start and check ───────────────────────────────────────────────────────
FIRST_START=1
start() {
  if [ "$FIRST_START" = 1 ]; then step "Starting (the first start prepares the database: several minutes)"
  else step "Starting"; fi
  $DOCKER compose up -d
  OLD_PASSWORD=0        # a container that still had it has been made anew
  say "Waiting for \"installation ready\" in the panel's log..."
  [ "$FIRST_START" != 1 ] || say "The first start usually takes about 6 minutes (4 GB of RAM, 2 CPU cores), longer on a slower server."
  wait_ready
}

# Up to 30 minutes for the panel's log to say it is ready: the first start, and again after
# forget_password has made the panel anew.
wait_ready() {
  i=0
  while [ $i -lt 180 ]; do                       # 180 x 10 s = 30 minutes
    if $DOCKER compose logs --no-color panel 2>/dev/null | grep -q "installation ready"; then
      return 0
    fi
    i=$((i + 1)); sleep 10
    [ $((i % 6)) -eq 0 ] && say "  still preparing ($((i / 6)) min)"
  done
  $DOCKER compose logs --no-color --tail 30 panel || true
  die "The panel is not ready after 30 minutes. The last lines of its log are above;
    $DIR/README.md, \"When something is wrong\", explains the usual causes."
}

# get URL [curl options] -- exit 0 when it answers 200
get() {
  url=$1; shift
  if has curl; then curl -fsS -o /dev/null --max-time 15 "$@" "$url" 2>/dev/null
  elif has wget; then wget -q -O /dev/null -T 15 "$url" 2>/dev/null
  else return 2
  fi
}

check_health() {
  step "Health check"
  # db-setup prepares the panel's database role and ends: exited with code 0 is its success.
  bad=$($DOCKER compose ps -a --format '{{.Service}} {{.State}} {{.ExitCode}}' 2>/dev/null \
    | awk '$2 != "running" && !($1 == "db-setup" && $2 == "exited" && $3 == "0") { print $1 " (" $2 ")" }')
  if [ -n "$bad" ]; then
    $DOCKER compose ps -a || true
    die "Not running: $(printf '%s' "$bad" | tr '\n' ' ')
    Its log: cd $DIR && $DOCKER compose logs <name>"
  fi
  say "Services  all running ($($DOCKER compose ps --format '{{.Service}}' | tr '\n' ' '))"

  port=$(env_val EDABLO_PORT); port=${port:-8080}
  # "installation ready" is written just before the panel starts to listen, so the first
  # question may come too early (T2344: it did, on a clean 2-core server). Ask for a minute.
  i=0
  while :; do
    rc=0; get "http://127.0.0.1:$port/api/health" || rc=$?
    i=$((i + 1))
    case $rc in 0|2) break ;; esac
    [ $i -lt "${HEALTH_TRIES:-30}" ] || break
    sleep 2
  done
  if [ "$rc" = 0 ]; then
    say "Panel     http://127.0.0.1:$port/api/health answers"
  elif [ "$rc" = 2 ]; then
    $DOCKER compose exec -T panel edablo healthcheck || die "The panel does not answer its health check."
    say "Panel     answers (checked inside its container; no curl or wget here)"
  else
    die "The panel is running but http://127.0.0.1:$port/api/health does not answer.
    Its log: cd $DIR && $DOCKER compose logs panel"
  fi

  domain=$(env_val EDABLO_DOMAIN)
  case ",$(env_val COMPOSE_PROFILES)," in *,https,*) ;; *) domain="" ;; esac
  [ -n "$domain" ] || return 0
  if ! has curl; then
    say "HTTPS     not checked (it needs curl); open https://$domain/api/health yourself"
    return 0
  fi
  # Asked of this server directly, so the answer does not depend on DNS; the certificate
  # must be a real one (no -k): Caddy gets it within a minute when DNS and ports are right.
  hp=$(env_val EDABLO_HTTPS_PORT); hp=${hp:-443}
  i=0
  while [ $i -lt 12 ]; do
    if get "https://$domain:$hp/api/health" --resolve "$domain:$hp:127.0.0.1"; then
      say "HTTPS     https://$domain/api/health answers, certificate valid"
      return 0
    fi
    i=$((i + 1)); sleep 10
  done
  warn "https://$domain does not answer with a valid certificate yet (waited 2 minutes)."
  say  "         Caddy keeps trying. It needs $domain to point at this server and ports 80"
  say  "         and 443 open from the internet. What it says: cd $DIR && $DOCKER compose logs caddy"
  HTTPS_PENDING=1
}
HTTPS_PENDING=0

# The owner's password is never written down in clear text. The panel's image turns it into
# the hash that the panel keeps anyway; only that goes into .env, for the first start to create
# the account with. So whatever ends this script, no password stays behind.
#
# hash_password PASSWORD IMAGE -- sets PASSWORD_HASH; fails when the image cannot do it (older
# than this way). The password goes in through a pipe, never on a command line.
PASSWORD_HASH=""
hash_password() {
  PASSWORD_HASH=$(printf '%s' "$1" | $DOCKER run --rm -i --no-healthcheck --network none --log-driver none \
    --entrypoint edablo "$2" hash-password 2>/dev/null) || PASSWORD_HASH=""
  case "$PASSWORD_HASH" in '$2'*) ;; *) PASSWORD_HASH=""; return 1 ;; esac
}

# An earlier version of this script, or somebody by hand, may have left the password in .env in
# clear text. It is replaced by its hash (the account may not exist yet) before anything else.
OLD_PASSWORD=0
clean_old_password() {
  rc=0; old=$(env_get EDABLO_ADMIN_PASSWORD 2>/dev/null) || rc=$?
  [ -n "$old" ] || [ "$rc" = 2 ] || return 0
  [ -z "$($DOCKER compose ps -aq panel 2>/dev/null)" ] || OLD_PASSWORD=1
  image=$(env_val EDABLO_IMAGE); version=$(env_val EDABLO_VERSION)
  if [ -n "$old" ] && hash_password "$old" "$image:${version:-stable}"; then
    setenv EDABLO_ADMIN_PASSWORD_HASH "$PASSWORD_HASH"
  fi
  unset old
  setenv EDABLO_ADMIN_PASSWORD ""
  say "The start password was still in .env in clear text. It has been removed."
}

# Said on every way out before the panel was made anew.
old_password_note() {
  [ "$OLD_PASSWORD" = 1 ] || return 0
  warn "the start password is no longer in .env, but the panel's container still has it (docker inspect"
  say  "         shows it). To remove it there too: cd $DIR && $DOCKER compose up -d"
}

# The account exists once the panel says "installation ready" (backend/bootstrap.py reads the
# hash only on an empty registry). The running panel got it from .env (docker inspect shows
# it), so the panel is made again without it; the health check comes after that.
PASSWORD_WAS_SET=0
forget_password() {
  [ -n "$(env_val EDABLO_ADMIN_PASSWORD_HASH)" ] || return 0
  PASSWORD_WAS_SET=1
  setenv EDABLO_ADMIN_PASSWORD_HASH ""
  if $DOCKER compose up -d --no-deps panel >/dev/null 2>&1; then
    say "Waiting for the panel again: it was made anew, without the hash of your password."
    wait_ready
  else
    warn "the panel did not restart without the hash of your password. Do it with: cd $DIR && $DOCKER compose up -d"
  fi
}

finish() {
  url=$(env_val EDABLO_PUBLIC_URL)
  email=$(env_val EDABLO_ADMIN_EMAIL)
  step "edablo is running"
  say "Open:      $url"
  [ "$HTTPS_PENDING" = 1 ] && say "           (as soon as HTTPS answers, see the warning above)"
  case "$url" in
    http://localhost*)
      say "           Sign-in works over HTTPS or on localhost only. From your own computer:"
      say "           ssh -L 8080:localhost:8080 $(id -un)@<this server>, then open http://localhost:8080"
      say "           For HTTPS later: set EDABLO_DOMAIN in .env ($DIR/README.md, section 4)." ;;
  esac
  if [ "$PASSWORD_WAS_SET" = 1 ]; then
    say "Sign in:   $email with the password you chose. It was not written to .env"
    say "           in clear text. Turn on two-factor authentication in the panel."
    say "           Cannot sign in? A one-time link to set a new password, no old one needed:"
    say "           cd $DIR && $DOCKER compose exec panel edablo admin-link"
  elif $DOCKER compose logs --no-color panel 2>/dev/null | grep -q "SET THE PASSWORD"; then
    say "Sign in:   open the one-time link below and set the password of $email:"
    $DOCKER compose logs --no-color panel 2>/dev/null | grep -A1 "SET THE PASSWORD" | tail -2 | sed 's/^[^|]*| */           /'
    say "           A new link any time:  cd $DIR && $DOCKER compose exec panel edablo admin-link"
  else
    say "Sign in:   $email as before. Lost the password? A one-time link to set a new one:"
    say "           cd $DIR && $DOCKER compose exec panel edablo admin-link"
  fi
  say ""
  backup=./backup.sh; [ "$DOCKER" = docker ] || backup="sudo ./backup.sh"
  say "Folder:    $DIR   (back up with $backup, update: $DIR/README.md section 6)"
  say "Manual:    https://docs.edablo.com"
}

main "$@"
