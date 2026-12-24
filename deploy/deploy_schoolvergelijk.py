#!/usr/bin/env python3
"""Deploy schoolvergelijk to the Raspberry Pi over SSH.

The site is copied as-is. The Pi serves it on 127.0.0.1:8767 via systemd,
beside the sites already on the Pi. The Cloudflare public hostname is added
once in the dashboard. This script does not edit nginx or cloudflared, and
it does not restart other services.

Usage:
  py -3 -m venv .venv
  .venv/Scripts/python -m pip install -r requirements.txt
  .venv/Scripts/python deploy/deploy_schoolvergelijk.py
"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import shlex
import stat
import sys
import tarfile
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
CONFIG_FILE = SCRIPT_DIR / "deploy_config.json"

BASE_RESERVED_PORTS = {
    22: "SSH",
    53: "DNS",
    80: "nginx",
    443: "nginx",
    3000: "regenboog",
    3001: "regenboog",
    8000: "trackwise",
    8765: "misio",
    8766: "hockey",
    8800: "automation",
    8810: "change",
    17777: "brouter-local",
}
BASE_NEIGHBOR_PORTS = {
    80: "nginx",
    443: "nginx",
    3000: "regenboog",
    3001: "regenboog",
    8000: "trackwise",
    8765: "misio",
    8766: "hockey",
    8800: "automation",
    8810: "change",
}
BASE_NEIGHBOR_UNITS = (
    "cloudflared",
    "nginx",
    "trackwise",
    "misio",
    "hockey",
    "automation-tracker",
    "change-control",
)
BASE_BLOCKED_FOLDERS = (
    "regenboog",
    "trackwise",
    "misio",
    "hockey",
    "automation",
    "automation-tracker",
    "change-control",
)

SERVICE_NAME = "schoolvergelijk"
DEFAULT_PORT = 8767
DEFAULT_DOMAIN = "scholen.jbouquet.be"
DEFAULT_HOST = "192.168.1.11"
DEFAULT_REMOTE = "/home/pi/schoolvergelijk"

UPLOAD_ROOT_FILES = ("launcher.py", "build_data.py", "admin.py", "refresh.py", "README.md")
# Optional own BRouter on the Pi (button "Install local BRouter"): bike routes are then calculated on the Pi
# itself, in well under a second, instead of queueing at the free public server brouter.de (which stays the
# fallback). It listens on 127.0.0.1 only.
BROUTER_UNIT = "brouter-local"
BROUTER_VERSION = "1.7.11"
BROUTER_PORT = 17777
BROUTER_SEGMENT = "E0_N50.rd5"   # 0-5 E, 50-55 N: all of Flanders
BROUTER_URL = f"http://127.0.0.1:{BROUTER_PORT}/brouter"
# Holds the /admin password on the Pi. Only root can read it; systemd passes it to launcher.py.
ADMIN_ENV_FILE = "/etc/schoolvergelijk.env"
SKIP_WEB_NAMES = {".DS_Store", "Thumbs.db"}
# The school data of all of Flanders is thousands of small files (one per school in web/fiche, one per map tile in
# web/regio). They go to the Pi as one archive, which is unpacked next to the live folders and then swapped in.
BUNDLE_DIRS = ("fiche", "regio")
# On the Pi the school data is never refreshed (the build of all of Flanders takes hours and runs on the PC); this
# marker tells launcher.py to switch the refresh off, also for an older service unit.
NO_REFRESH_MARKER = "data/geen_verversen"

try:
    import paramiko
except ImportError:
    print("paramiko is not installed.")
    print("From the schoolvergelijk folder:")
    print("  py -3 -m venv .venv")
    print("  .venv/Scripts/python -m pip install -r requirements.txt")
    print("  .venv/Scripts/python deploy/deploy_schoolvergelijk.py")
    sys.exit(1)


def load_config():
    try:
        if CONFIG_FILE.is_file():
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        pass
    return {}


def save_config(data):
    try:
        CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _port_map(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for port, owner in raw.items():
        try:
            number = int(port)
        except (TypeError, ValueError):
            continue
        out[number] = str(owner)
    return out


def neighbor_config(cfg=None):
    data = load_config() if cfg is None else cfg
    reserved = dict(BASE_RESERVED_PORTS)
    reserved.update(_port_map(data.get("reserved_ports")))
    neighbors = dict(BASE_NEIGHBOR_PORTS)
    neighbors.update(_port_map(data.get("neighbor_ports")))
    units = data.get("neighbor_units")
    unit_names = tuple(str(name) for name in units) if isinstance(units, list) and units else BASE_NEIGHBOR_UNITS
    blocked = data.get("blocked_folders")
    blocked_names = tuple(str(name).lower() for name in blocked) if isinstance(blocked, list) else BASE_BLOCKED_FOLDERS
    return reserved, neighbors, unit_names, blocked_names


RESERVED_PORTS, NEIGHBOR_PORTS, NEIGHBOR_UNITS, BLOCKED_FOLDERS = neighbor_config()


def validate_remote_dir(remote_dir, username):
    path = remote_dir.strip().rstrip("/")
    if not path.startswith("/"):
        raise ValueError("Remote folder must be an absolute path, such as /home/pi/schoolvergelijk.")
    if re.search(r"[\s'\"$`\\]", path):
        raise ValueError("Remote folder cannot contain spaces or quotes.")
    home = f"/home/{username}"
    if path == home or not path.startswith(home + "/"):
        raise ValueError(f"Remote folder must be a new directory inside {home}, such as {home}/schoolvergelijk.")
    lowered = path.lower()
    for name in BLOCKED_FOLDERS:
        if name in lowered:
            raise ValueError(f"Remote folder looks like the {name} site. Pick a separate folder, such as {home}/schoolvergelijk.")
    leaf = path.rsplit("/", 1)[-1]
    if leaf in {".", ".."} or leaf.startswith("."):
        raise ValueError("Choose a normal folder name, such as schoolvergelijk.")
    return path


def validate_port(port):
    if port < 1024 or port > 65535:
        raise ValueError("App port must be between 1024 and 65535.")
    owner = RESERVED_PORTS.get(port)
    if owner:
        raise ValueError(f"Port {port} belongs to {owner}. Schoolvergelijk uses {DEFAULT_PORT}.")
    return port


def validate_admin_password(password):
    """An empty password keeps whatever is set on the Pi. Any other password is fine: it is written
    base64-encoded (see admin_env_line), so no character can clash with the env file."""
    if "\n" in password or "\r" in password:
        raise ValueError("The admin password cannot contain a line break.")
    return password


def admin_env_line(password):
    """The line for /etc/schoolvergelijk.env. Base64 holds only letters, digits, + / and =, so spaces,
    quotes, $ and backslashes in the password reach launcher.py unchanged (systemd reads those specially)."""
    encoded = base64.b64encode(password.encode("utf-8")).decode("ascii")
    return f"SCHOOLVERGELIJK_ADMIN_PASSWORD_B64={encoded}"


def service_unit(user, remote_dir, port, python_bin, local_brouter=False):
    brouter_env = f"Environment=SCHOOLVERGELIJK_BROUTER={BROUTER_URL}\n" if local_brouter else ""
    return f"""[Unit]
Description=Schoolvergelijk
After=network.target

[Service]
Type=simple
User={user}
WorkingDirectory={remote_dir}
ExecStart={python_bin} {remote_dir}/launcher.py --host 127.0.0.1 --port {port} --strict-port --no-browser --no-refresh
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1
{brouter_env}EnvironmentFile=-{ADMIN_ENV_FILE}
MemoryMax=256M
LogRateLimitIntervalSec=30s
LogRateLimitBurst=100

[Install]
WantedBy=multi-user.target
"""


class SSH:
    def __init__(self, host, port, username, password, key_filename):
        self.host = host
        self.port = port
        self.username = username
        self.password = password or None
        self.key_filename = key_filename if key_filename and os.path.isfile(key_filename) else None
        self.client = None
        self.sudo_mode = None

    def connect(self):
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = {
            "hostname": self.host,
            "port": self.port,
            "username": self.username,
            "timeout": 15,
            "allow_agent": True,
            "look_for_keys": self.key_filename is None,
        }
        if self.key_filename:
            kwargs["key_filename"] = self.key_filename
            kwargs["look_for_keys"] = False
        if self.password:
            kwargs["password"] = self.password
        client.connect(**kwargs)
        self.client = client

    def close(self):
        if self.client:
            self.client.close()
            self.client = None

    def run(self, command, timeout=60):
        stdin, stdout, stderr = self.client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
        return code, out, err

    def ensure_sudo(self):
        if self.sudo_mode:
            return
        code, _, _ = self.run("sudo -n true")
        if code == 0:
            self.sudo_mode = "nopasswd"
            return
        if not self.password:
            raise RuntimeError("The Pi user cannot run sudo without a password, and no SSH password was given.")
        self.sudo_mode = "password"
        code, out, err = self._sudo_bash("true")
        if code != 0:
            self.sudo_mode = None
            detail = (err or out).strip()
            raise RuntimeError(f"sudo failed on the Pi. {detail}")

    def sudo_bash(self, script, timeout=90):
        self.ensure_sudo()
        return self._sudo_bash(script, timeout=timeout)

    def _sudo_bash(self, script, timeout=90):
        if self.sudo_mode == "password":
            remote = "sudo -S -p '' bash -s"
        else:
            remote = "sudo -n bash -s"
        stdin, stdout, stderr = self.client.exec_command(remote, timeout=timeout)
        if self.sudo_mode == "password":
            stdin.write(self.password + "\n")
        stdin.write(script)
        if not script.endswith("\n"):
            stdin.write("\n")
        stdin.channel.shutdown_write()
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
        if self.password:
            err = err.replace(self.password, "*****")
            out = out.replace(self.password, "*****")
        return code, out, err


def _mkdirs(sftp, remote_dir):
    parts = remote_dir.strip("/").split("/")
    for i in range(1, len(parts) + 1):
        current = "/" + "/".join(parts[:i])
        try:
            sftp.stat(current)
        except FileNotFoundError:
            sftp.mkdir(current)


def _remote_files(sftp, folder):
    found = []
    try:
        entries = sftp.listdir_attr(folder)
    except FileNotFoundError:
        return found
    for entry in entries:
        remote = f"{folder}/{entry.filename}"
        if stat.S_ISDIR(entry.st_mode):
            found.extend(_remote_files(sftp, remote))
        else:
            found.append(remote)
    return found


def files_to_upload():
    missing = [name for name in UPLOAD_ROOT_FILES if not (PROJECT_ROOT / name).is_file()]
    web = PROJECT_ROOT / "web"
    if missing or not web.is_dir() or not (web / "index.html").is_file() or not (web / "data.js").is_file():
        raise RuntimeError("Site files are missing: " + ", ".join(missing or ["web/index.html or web/data.js"]))
    found = [PROJECT_ROOT / name for name in UPLOAD_ROOT_FILES]
    for path in web.rglob("*"):
        if not path.is_file() or path.name in SKIP_WEB_NAMES or path.suffix in (".pyc", ".tmp"):
            continue
        if path.relative_to(web).parts[0] in BUNDLE_DIRS:
            continue   # in the archive, see make_bundle
        found.append(path)
    return found


def make_bundle():
    """web/fiche and web/regio as one .tar.gz (a temporary file). Returns (path, number of files)."""
    web = PROJECT_ROOT / "web"
    handle, path = tempfile.mkstemp(suffix=".tar.gz", prefix="schoolvergelijk-")
    os.close(handle)
    count = 0
    with tarfile.open(path, "w:gz") as tar:
        for name in BUNDLE_DIRS:
            folder = web / name
            if not folder.is_dir():
                continue
            for item in sorted(folder.iterdir()):
                if item.is_file() and item.suffix == ".json":
                    tar.add(str(item), arcname=f"{name}/{item.name}")
                    count += 1
    return path, count


# Runs on the Pi: unpack the archive into web/.nieuw, then swap each folder in (old one removed afterwards).
UNPACK_SCRIPT = """
import os, shutil, sys, tarfile
web, archive, dirs = sys.argv[1], sys.argv[2], sys.argv[3].split(',')
new = os.path.join(web, '.nieuw')
shutil.rmtree(new, ignore_errors=True)
os.makedirs(new)
with tarfile.open(archive) as tar:
    for m in tar.getmembers():
        if not m.isfile() or m.name.startswith('/') or '..' in m.name.split('/'):
            raise SystemExit('unexpected entry in the archive: ' + m.name)
    try:
        tar.extractall(new, filter='data')
    except TypeError:
        tar.extractall(new)
for d in dirs:
    live, fresh, old = os.path.join(web, d), os.path.join(new, d), os.path.join(web, '.oud_' + d)
    os.makedirs(fresh, exist_ok=True)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(live):
        os.rename(live, old)
    os.rename(fresh, live)
    shutil.rmtree(old, ignore_errors=True)
shutil.rmtree(new, ignore_errors=True)
os.remove(archive)
print('ok')
"""


def data_date(head):
    """The date in data.js ('gegenereerd' is its first key), or '' when the file has none."""
    m = re.search(rb'"gegenereerd":"(\d{4}-\d\d-\d\d)"', head or b"")
    return m.group(1).decode() if m else ""


def data_format(head):
    """The structure version of data.js ('formaat', right after 'gegenereerd'); 1 for files from before it existed."""
    m = re.search(rb'"formaat":(\d+)', head or b"")
    return int(m.group(1)) if m else 1


# Caches of the route server in data/cache: kept on a deploy (routes do not go stale; launcher.py prunes them by age).
ROUTE_CACHE_DIRS = ("route2", "names")


def clear_build_cache(sftp, cache_dir, log):
    """Empty the school-data cache on the Pi (reports, school pages, register exports, geocoding), so the next
    refresh there fetches everything again. The route caches stay."""
    removed = 0

    def wipe(path):
        nonlocal removed
        for entry in sftp.listdir_attr(path):
            child = f"{path}/{entry.filename}"
            if stat.S_ISDIR(entry.st_mode):
                wipe(child)
                sftp.rmdir(child)
            else:
                sftp.remove(child)
                removed += 1

    try:
        entries = sftp.listdir_attr(cache_dir)
    except OSError:
        return
    for entry in entries:
        if entry.filename in ROUTE_CACHE_DIRS:
            continue
        path = f"{cache_dir}/{entry.filename}"
        if stat.S_ISDIR(entry.st_mode):
            wipe(path)
            sftp.rmdir(path)
        else:
            sftp.remove(path)
            removed += 1
    log(f"  school-data cache on the Pi cleared ({removed} files); route cache kept")


def upload_site(ssh, remote_dir, log):
    paths = files_to_upload()
    sftp = ssh.client.open_sftp()
    kept = set()
    try:
        # Every deploy puts this PC's school data on the Pi (web/data.js and web/fiche/): the PC builds the full
        # version (pypdf reads the score tables of the inspection reports), the Pi only a light one. A school-data
        # refresh on the Pi (admin page, nightly) starts again from this copy.
        remote_data = f"{remote_dir}/web/data.js"
        try:
            with sftp.file(remote_data, "rb") as handle:
                pi_date = data_date(handle.read(200))
        except OSError:
            pi_date = ""
        with open(PROJECT_ROOT / "web" / "data.js", "rb") as handle:
            pc_date = data_date(handle.read(200))
        log(f"  school data: this PC's ({pc_date or '?'}) replaces the Pi's ({pi_date or 'none'})")
        clear_build_cache(sftp, f"{remote_dir}/data/cache", log)
        _mkdirs(sftp, remote_dir)
        _mkdirs(sftp, f"{remote_dir}/web")
        _mkdirs(sftp, f"{remote_dir}/data/cache")
        with sftp.file(f"{remote_dir}/{NO_REFRESH_MARKER}", "wb") as handle:
            handle.write(b"De schooldata wordt op de pc gebouwd en met de deploy hierheen gebracht.\n")
        # first the school details and map tiles (one archive), then data.js and the rest
        bundle, bundled = make_bundle()
        try:
            size = os.path.getsize(bundle)
            log(f"  upload school data archive ({bundled} files, {size // 1024} kB)")
            remote_bundle = f"{remote_dir}/data/schooldata.tar.gz"
            sftp.put(bundle, remote_bundle)
        finally:
            os.remove(bundle)
        code, out, err = ssh.run(f"python3 -c {shlex.quote(UNPACK_SCRIPT)} {shlex.quote(remote_dir + '/web')} "
                                 f"{shlex.quote(remote_bundle)} {','.join(BUNDLE_DIRS)}", timeout=600)
        if code != 0 or "ok" not in out:
            raise RuntimeError(f"Unpacking the school data on the Pi failed: {(err or out).strip()[-300:]}")
        log("  school data unpacked and swapped in (web/fiche, web/regio)")
        for local in paths:
            relative = local.relative_to(PROJECT_ROOT).as_posix()
            remote = f"{remote_dir}/{relative}"
            _mkdirs(sftp, remote.rsplit("/", 1)[0])
            log(f"  upload {relative}")
            sftp.put(str(local), remote)
            kept.add(remote)
        web_root = f"{remote_dir}/web"
        bundled_roots = tuple(f"{web_root}/{d}/" for d in BUNDLE_DIRS) + (f"{web_root}/.",)
        for stale in _remote_files(sftp, web_root):
            if stale not in kept and not stale.startswith(bundled_roots):
                log(f"  remove {stale.removeprefix(remote_dir + '/')}")
                sftp.remove(stale)
    finally:
        sftp.close()
    log(f"  {len(paths)} files and {bundled} school data files uploaded.")


def parse_snapshot(text):
    units = {}
    ports = set()
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if line == "PORTS":
            section = "ports"
            continue
        if line == "UNITS":
            section = "units"
            continue
        if not line or section is None:
            continue
        if section == "ports":
            fields = line.split()
            if len(fields) < 4:
                continue
            port_text = fields[3].rsplit(":", 1)[-1]
            if port_text.isdigit():
                ports.add(int(port_text))
        elif section == "units":
            name, _, state = line.partition(" ")
            units[name] = state.strip() or "unknown"
    return units, ports


def snapshot_script():
    names = " ".join(shlex.quote(name) for name in (*NEIGHBOR_UNITS, SERVICE_NAME))
    return f"""
echo PORTS
ss -ltnH || true
echo UNITS
for s in {names}; do
  st=$(systemctl is-active "$s" 2>/dev/null || true)
  echo "$s ${{st:-unknown}}"
done
"""


def snapshot(ssh):
    code, out, err = ssh.run(snapshot_script())
    if code != 0 and not out.strip():
        raise RuntimeError(f"Could not read service status from the Pi. {err.strip()}")
    return parse_snapshot(out)


def format_snapshot(units, ports):
    lines = []
    for name in (*NEIGHBOR_UNITS, SERVICE_NAME):
        lines.append(f"  {name}: {units.get(name, 'unknown')}")
    for port, owner in NEIGHBOR_PORTS.items():
        mark = "listening" if port in ports else "down"
        lines.append(f"  port {port} ({owner}): {mark}")
    return "\n".join(lines)


def neighbour_regressions(before, after):
    before_units, before_ports = before
    after_units, after_ports = after
    problems = []
    for name in NEIGHBOR_UNITS:
        if before_units.get(name) == "active" and after_units.get(name) != "active":
            problems.append(f"{name} was active and is now {after_units.get(name, 'unknown')}")
    for port, owner in NEIGHBOR_PORTS.items():
        if port in before_ports and port not in after_ports:
            problems.append(f"port {port} ({owner}) stopped listening")
    return problems


def install_service(ssh, remote_dir, port, admin_password, log):
    code, out, err = ssh.run("command -v python3")
    python_bin = out.strip().splitlines()[0].strip() if out.strip() else ""
    if code != 0 or not python_bin.startswith("/"):
        raise RuntimeError("python3 was not found on the Pi.")
    code, out, err = ssh.run(
        f"{shlex.quote(python_bin)} -c \"import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)\""
    )
    if code != 0:
        raise RuntimeError("The Pi needs Python 3.9 or newer to run launcher.py.")
    code, out, err = ssh.run("command -v ss")
    if code != 0:
        raise RuntimeError("ss is not installed on the Pi, so the port check cannot run.")

    code, _, _ = ssh.run(f"test -f /etc/systemd/system/{BROUTER_UNIT}.service")
    local_brouter = code == 0
    if local_brouter:
        log(f"Local BRouter found: routes are calculated on the Pi ({BROUTER_URL}), brouter.de is the fallback.")
    unit = service_unit(ssh.username, remote_dir, port, python_bin, local_brouter)
    # One line per failed attempt instead of a traceback: the reason the service failed is in its journal.
    # The page header is built by JavaScript, so the static index.html is checked for the scripts it loads,
    # and data.js for the generated school data.
    base = f"http://127.0.0.1:{port}"
    checker = (
        "import json, urllib.request, sys\n"
        "def get(path, n=-1):\n"
        f"    return urllib.request.urlopen('{base}' + path, timeout=2).read(n)\n"
        "try:\n"
        "    health = json.loads(get('/api/health'))\n"
        "    page = get('/index.html', 20000)\n"
        "    data = get('/data.js', 64)\n"
        "except Exception as e:\n"
        "    print(f'health check: {type(e).__name__}: {e}')\n"
        "    sys.exit(1)\n"
        "problems = []\n"
        "if not health.get('ok'):\n"
        "    problems.append(f'/api/health answered {health!r}')\n"
        "if b'common.js' not in page or b'app.js' not in page:\n"
        "    problems.append('/index.html does not load common.js and app.js')\n"
        "if not data.startswith(b'window.SCHOOL_DATA'):\n"
        "    problems.append('/data.js does not contain the school data')\n"
        "if problems:\n"
        "    print('health check: ' + '; '.join(problems))\n"
        "    sys.exit(1)\n"
    )
    sftp = ssh.client.open_sftp()
    try:
        with sftp.file("/tmp/schoolvergelijk.service", "wb") as handle:
            handle.write(unit.encode("utf-8"))
        with sftp.file("/tmp/schoolvergelijk-check.py", "wb") as handle:
            handle.write(checker.encode("utf-8"))
    finally:
        sftp.close()

    data_dir = shlex.quote(f"{remote_dir}/data")
    cache_dir = shlex.quote(f"{remote_dir}/data/cache")
    owner = shlex.quote(ssh.username)
    if admin_password:
        admin_env = f"""(umask 077; printf '%s\\n' {shlex.quote(admin_env_line(admin_password))} > {ADMIN_ENV_FILE}.new)
chown root:root {ADMIN_ENV_FILE}.new
mv -f {ADMIN_ENV_FILE}.new {ADMIN_ENV_FILE}
echo "ADMIN_PASSWORD_SET"
"""
    else:
        admin_env = f"""if [ -s {ADMIN_ENV_FILE} ]; then echo "ADMIN_PASSWORD_KEPT"; else echo "ADMIN_PASSWORD_MISSING"; fi
"""
    script = f"""
set -eu
PORT={port}
if ss -ltnH "sport = :$PORT" | grep -q .; then
  state=$(systemctl is-active {SERVICE_NAME} 2>/dev/null || true)
  if [ "$state" != "active" ]; then
    echo "PORT_BUSY"
    ss -ltnH "sport = :$PORT" || true
    exit 3
  fi
fi
# data/ holds stats.json (visit counts, written by the service), data/cache the routes
install -d -o {owner} -g "$(id -gn {owner})" {data_dir} {cache_dir}
{admin_env}install -m 644 /tmp/schoolvergelijk.service /etc/systemd/system/{SERVICE_NAME}.service
rm -f /tmp/schoolvergelijk.service
systemctl daemon-reload
systemctl enable {SERVICE_NAME}
systemctl restart {SERVICE_NAME}
ok=0
last=""
# up to ~15 s: a Pi under load can take a few seconds to start Python
for _ in $(seq 1 30); do
  if last=$({shlex.quote(python_bin)} /tmp/schoolvergelijk-check.py 2>&1); then
    ok=1
    break
  fi
  sleep 0.5
done
rm -f /tmp/schoolvergelijk-check.py
if [ "$ok" != "1" ]; then
  echo "SERVICE_FAILED"
  echo "$last"
  echo "--- systemctl status"
  systemctl status {SERVICE_NAME} --no-pager -n 0 || true
  echo "--- journal (last 20 lines)"
  journalctl -u {SERVICE_NAME} -n 20 --no-pager -o cat || true
  exit 4
fi
echo "SERVICE_OK"
"""
    log("Installing the schoolvergelijk service (other units are left running)...")
    code, out, err = ssh.sudo_bash(script, timeout=90)
    if out.strip():
        log(out.rstrip())
    if code != 0:
        # stdout holds the diagnosis (health check, status, journal); stderr only what went wrong besides
        detail = "\n".join(part for part in (out.strip(), err.strip()) if part)
        if "PORT_BUSY" in out:
            raise RuntimeError(f"Port {port} is already taken by something other than the schoolvergelijk service.\n{detail}")
        raise RuntimeError(f"Could not start the schoolvergelijk service.\n{detail}")
    if "ADMIN_PASSWORD_MISSING" in out:
        log("No admin password is set on the Pi, so /admin is switched off. Fill in 'Admin password' and deploy again to turn it on.")
    elif "ADMIN_PASSWORD_KEPT" in out:
        log("The admin password already on the Pi is kept (the field was left empty).")


def brouter_unit(user, home):
    return f"""[Unit]
Description=BRouter, local bike routing for schoolvergelijk
After=network.target

[Service]
Type=simple
User={user}
WorkingDirectory={home}
ExecStart=/usr/bin/java -Xmx256M -Xms64M -Xmn16M -DmaxRunningTime=60 -cp {home}/brouter-{BROUTER_VERSION}.jar btools.server.RouteServer segments4 profiles2 customprofiles {BROUTER_PORT} 4 127.0.0.1
Restart=always
RestartSec=5
Nice=5
MemoryMax=512M
# BRouter logs every request with its coordinates: those are addresses, keep them out of the journal
StandardOutput=null
StandardError=journal
LogRateLimitIntervalSec=30s
LogRateLimitBurst=50

[Install]
WantedBy=multi-user.target
"""


def install_brouter(ssh, log):
    """Install or update the local BRouter: Java 17 (apt, only if java is missing), the BRouter release
    from GitHub, the map segment for Flanders from brouter.de (again only when that one is newer) and
    the brouter-local service. Other services are not touched."""
    home = f"/home/{ssh.username}/brouter"
    owner = shlex.quote(ssh.username)
    sftp = ssh.client.open_sftp()
    try:
        with sftp.file("/tmp/brouter-local.service", "wb") as handle:
            handle.write(brouter_unit(ssh.username, home).encode("utf-8"))
    finally:
        sftp.close()
    zip_url = f"https://github.com/abrensch/brouter/releases/download/v{BROUTER_VERSION}/brouter-{BROUTER_VERSION}.zip"
    seg_url = f"https://brouter.de/brouter/segments4/{BROUTER_SEGMENT}"
    test = f"http://127.0.0.1:{BROUTER_PORT}/brouter?lonlats=3.7215,51.0545|3.7186,51.0536&profile=trekking&alternativeidx=0&format=geojson"
    script = f"""
set -eu
H={shlex.quote(home)}
if ss -ltnH "sport = :{BROUTER_PORT}" | grep -q . && [ "$(systemctl is-active {BROUTER_UNIT} 2>/dev/null || true)" != "active" ]; then
  echo "PORT_BUSY"; ss -ltnH "sport = :{BROUTER_PORT}" || true; exit 3
fi
if ! command -v java >/dev/null 2>&1; then
  echo "Installing Java 17 (openjdk-17-jre-headless)..."
  if ! DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openjdk-17-jre-headless >/tmp/brouter-apt.log 2>&1; then
    tail -n 20 /tmp/brouter-apt.log; echo "APT_FAILED"; exit 4
  fi
fi
java -version 2>&1 | head -n 1
install -d -o {owner} -g "$(id -gn {owner})" "$H" "$H/segments4" "$H/customprofiles"
if [ ! -s "$H/brouter-{BROUTER_VERSION}.jar" ]; then
  echo "Downloading BRouter {BROUTER_VERSION}..."
  rm -rf /tmp/brouter-x; mkdir -p /tmp/brouter-x
  curl -fsSL --retry 2 -o /tmp/brouter-x/b.zip {shlex.quote(zip_url)}
  python3 -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" /tmp/brouter-x/b.zip /tmp/brouter-x
  jar=$(find /tmp/brouter-x -name 'brouter-*-all.jar' | head -n 1)
  prof=$(find /tmp/brouter-x -type d -name profiles2 | head -n 1)
  if [ -z "$jar" ] || [ -z "$prof" ]; then echo "BROUTER_ZIP_UNEXPECTED"; find /tmp/brouter-x -maxdepth 2 | head -n 30; exit 5; fi
  install -m 644 -o {owner} "$jar" "$H/brouter-{BROUTER_VERSION}.jar"
  rm -rf "$H/profiles2"; cp -r "$prof" "$H/profiles2"; chown -R {owner} "$H/profiles2"
  rm -rf /tmp/brouter-x
fi
echo "Map segment {BROUTER_SEGMENT}: downloading when brouter.de has a newer one..."
rm -f "$H/segments4/{BROUTER_SEGMENT}.new"
if [ -s "$H/segments4/{BROUTER_SEGMENT}" ]; then
  curl -fsSL --retry 2 -z "$H/segments4/{BROUTER_SEGMENT}" -o "$H/segments4/{BROUTER_SEGMENT}.new" {shlex.quote(seg_url)} || true
else
  curl -fsSL --retry 2 -o "$H/segments4/{BROUTER_SEGMENT}.new" {shlex.quote(seg_url)}
fi
if [ -s "$H/segments4/{BROUTER_SEGMENT}.new" ]; then
  mv -f "$H/segments4/{BROUTER_SEGMENT}.new" "$H/segments4/{BROUTER_SEGMENT}"; echo "  new segment installed"
else
  rm -f "$H/segments4/{BROUTER_SEGMENT}.new"; echo "  segment is up to date"
fi
chown {owner} "$H/segments4/{BROUTER_SEGMENT}"
ls -l "$H/segments4/{BROUTER_SEGMENT}"
install -m 644 /tmp/brouter-local.service /etc/systemd/system/{BROUTER_UNIT}.service
rm -f /tmp/brouter-local.service
systemctl daemon-reload
systemctl enable {BROUTER_UNIT} >/dev/null 2>&1
systemctl restart {BROUTER_UNIT}
for i in $(seq 1 60); do
  if out=$(curl -fsS -m 20 -o /dev/null -w '%{{http_code}} %{{time_total}}s' {shlex.quote(test)} 2>&1); then
    echo "BROUTER_OK test route: $out"; ss -ltnH "sport = :{BROUTER_PORT}"; exit 0
  fi
  sleep 1
done
echo "BROUTER_FAILED $out"
systemctl status {BROUTER_UNIT} --no-pager -n 0 || true
journalctl -u {BROUTER_UNIT} -n 20 --no-pager -o cat || true
exit 6
"""
    log("Installing the local BRouter (Java, BRouter, map of Flanders). The first time this downloads ~150 MB...")
    code, out, err = ssh.sudo_bash(script, timeout=1800)
    if out.strip():
        log(out.rstrip())
    if code != 0:
        detail = "\n".join(part for part in (out.strip(), err.strip()) if part)
        if "PORT_BUSY" in out:
            raise RuntimeError(f"Port {BROUTER_PORT} is already taken by something else.\n{detail}")
        raise RuntimeError(f"Could not install the local BRouter.\n{detail}")


def cloudflare_steps(domain, port):
    subdomain, _, zone = domain.partition(".")
    if not zone:
        subdomain, zone = "scholen", "jbouquet.be"
    return f"""Add this public hostname once, on the existing tunnel:

  https://one.dash.cloudflare.com
  Networks -> Tunnels -> jbouquet -> Configure -> Public Hostname
  Subdomain: {subdomain}
  Domain:    {zone}
  Type:      HTTP
  URL:       localhost:{port}

Cloudflare creates the DNS record. Then open https://{domain}
"""


class DeployApp:
    def __init__(self):
        self.win = tk.Tk()
        self.win.title("Schoolvergelijk – deploy to Raspberry Pi")
        self.win.geometry("760x720")
        self.win.minsize(640, 560)
        self._busy = False
        self._save_timer = None

        cfg = load_config()
        root = ttk.Frame(self.win, padding=10)
        root.pack(fill=tk.BOTH, expand=True)

        ssh_frame = ttk.LabelFrame(root, text="SSH", padding=8)
        ssh_frame.grid(row=0, column=0, sticky=tk.EW)
        ssh_frame.columnconfigure(1, weight=1)

        ttk.Label(ssh_frame, text="Host").grid(row=0, column=0, sticky=tk.W, pady=2)
        self.host = ttk.Entry(ssh_frame)
        self.host.insert(0, cfg.get("host", DEFAULT_HOST))
        self.host.grid(row=0, column=1, sticky=tk.EW, padx=(8, 0), pady=2)

        ttk.Label(ssh_frame, text="SSH port").grid(row=1, column=0, sticky=tk.W, pady=2)
        self.ssh_port = ttk.Entry(ssh_frame, width=8)
        self.ssh_port.insert(0, str(cfg.get("ssh_port", "22")))
        self.ssh_port.grid(row=1, column=1, sticky=tk.W, padx=(8, 0), pady=2)

        ttk.Label(ssh_frame, text="User").grid(row=2, column=0, sticky=tk.W, pady=2)
        self.username = ttk.Entry(ssh_frame, width=24)
        self.username.insert(0, cfg.get("username", "pi"))
        self.username.grid(row=2, column=1, sticky=tk.W, padx=(8, 0), pady=2)

        ttk.Label(ssh_frame, text="Password").grid(row=3, column=0, sticky=tk.W, pady=2)
        self.password = ttk.Entry(ssh_frame, show="*")
        self.password.insert(0, cfg.get("password", ""))
        self.password.grid(row=3, column=1, sticky=tk.EW, padx=(8, 0), pady=2)

        ttk.Label(ssh_frame, text="SSH key").grid(row=4, column=0, sticky=tk.W, pady=2)
        key_row = ttk.Frame(ssh_frame)
        key_row.grid(row=4, column=1, sticky=tk.EW, padx=(8, 0), pady=2)
        key_row.columnconfigure(0, weight=1)
        self.key_path = ttk.Entry(key_row)
        self.key_path.insert(0, cfg.get("key_path", ""))
        self.key_path.grid(row=0, column=0, sticky=tk.EW)
        ttk.Button(key_row, text="...", width=3, command=self._browse_key).grid(row=0, column=1, padx=(4, 0))

        app_frame = ttk.LabelFrame(root, text="Schoolvergelijk on the Pi", padding=8)
        app_frame.grid(row=1, column=0, sticky=tk.EW, pady=(8, 0))
        app_frame.columnconfigure(1, weight=1)

        ttk.Label(app_frame, text="Remote folder").grid(row=0, column=0, sticky=tk.W, pady=2)
        self.remote_dir = ttk.Entry(app_frame)
        self.remote_dir.insert(0, cfg.get("remote_dir", DEFAULT_REMOTE))
        self.remote_dir.grid(row=0, column=1, sticky=tk.EW, padx=(8, 0), pady=2)

        ttk.Label(app_frame, text="App port").grid(row=1, column=0, sticky=tk.W, pady=2)
        self.app_port = ttk.Entry(app_frame, width=8)
        self.app_port.insert(0, str(cfg.get("app_port", DEFAULT_PORT)))
        self.app_port.grid(row=1, column=1, sticky=tk.W, padx=(8, 0), pady=2)

        ttk.Label(app_frame, text="Public name").grid(row=2, column=0, sticky=tk.W, pady=2)
        self.domain = ttk.Entry(app_frame)
        self.domain.insert(0, cfg.get("domain", DEFAULT_DOMAIN))
        self.domain.grid(row=2, column=1, sticky=tk.EW, padx=(8, 0), pady=2)

        ttk.Label(app_frame, text="Admin password").grid(row=3, column=0, sticky=tk.W, pady=2)
        self.admin_password = ttk.Entry(app_frame, show="*")
        self.admin_password.insert(0, cfg.get("admin_password", ""))
        self.admin_password.grid(row=3, column=1, sticky=tk.EW, padx=(8, 0), pady=2)

        ttk.Label(
            app_frame,
            text="The service listens on 127.0.0.1 only. Misio stays on 8765, hockey on 8766. Route cache and visit counts on the Pi are kept; the school data is always replaced by this PC's and its cache on the Pi is cleared. "
            "The admin password is for /admin (the statistics page); left empty, the one already on the Pi is kept.",
            wraplength=680,
        ).grid(row=4, column=0, columnspan=2, sticky=tk.W, pady=(6, 0))

        buttons = ttk.Frame(root)
        buttons.grid(row=2, column=0, sticky=tk.EW, pady=10)
        self.deploy_btn = ttk.Button(buttons, text="Deploy and start", command=self._on_deploy)
        self.deploy_btn.pack(side=tk.LEFT)
        self.upload_btn = ttk.Button(buttons, text="Upload files only", command=self._on_upload)
        self.upload_btn.pack(side=tk.LEFT, padx=(8, 0))
        self.restart_btn = ttk.Button(buttons, text="Restart schoolvergelijk", command=self._on_restart)
        self.restart_btn.pack(side=tk.LEFT, padx=(8, 0))
        self.check_btn = ttk.Button(buttons, text="Check other sites", command=self._on_check)
        self.check_btn.pack(side=tk.LEFT, padx=(8, 0))
        self.brouter_btn = ttk.Button(buttons, text="Install local BRouter", command=self._on_brouter)
        self.brouter_btn.pack(side=tk.LEFT, padx=(8, 0))

        ttk.Label(root, text="Log").grid(row=3, column=0, sticky=tk.W)
        self.log_box = scrolledtext.ScrolledText(root, height=18, wrap=tk.WORD, font=("Consolas", 9))
        self.log_box.grid(row=4, column=0, sticky=tk.NSEW, pady=(4, 0))
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)

        self._log_queue = queue.Queue()
        self.win.after(100, self._drain_log)
        for widget in (self.host, self.ssh_port, self.username, self.password, self.key_path, self.remote_dir, self.app_port, self.domain, self.admin_password):
            widget.bind("<KeyRelease>", lambda _event: self._schedule_save())

    def log(self, message):
        self._log_queue.put(message)
        print(message)

    def _drain_log(self):
        try:
            while True:
                message = self._log_queue.get_nowait()
                self.log_box.insert(tk.END, message + "\n")
                self.log_box.see(tk.END)
        except queue.Empty:
            pass
        self.win.after(100, self._drain_log)

    def _browse_key(self):
        path = filedialog.askopenfilename(title="SSH private key")
        if path:
            self.key_path.delete(0, tk.END)
            self.key_path.insert(0, path)
            self._save_config()

    def _schedule_save(self):
        if self._save_timer:
            self.win.after_cancel(self._save_timer)
        self._save_timer = self.win.after(500, self._save_config)

    def _save_config(self):
        data = load_config()
        data.update(
            {
                "host": self.host.get().strip(),
                "ssh_port": self.ssh_port.get().strip() or "22",
                "username": self.username.get().strip() or "pi",
                "password": self.password.get(),
                "key_path": self.key_path.get().strip(),
                "remote_dir": self.remote_dir.get().strip(),
                "app_port": self.app_port.get().strip() or str(DEFAULT_PORT),
                "domain": self.domain.get().strip() or DEFAULT_DOMAIN,
                "admin_password": self.admin_password.get(),
            }
        )
        save_config(data)

    def _settings(self):
        try:
            ssh_port = int(self.ssh_port.get().strip() or "22")
            app_port = validate_port(int(self.app_port.get().strip() or str(DEFAULT_PORT)))
        except ValueError as exc:
            raise ValueError(str(exc) or "SSH port and app port must be numbers.") from exc
        username = self.username.get().strip() or "pi"
        host = self.host.get().strip()
        if not host:
            raise ValueError("Enter the Pi's host name or IP address.")
        password = self.password.get()
        key_path = self.key_path.get().strip()
        if not password and not (key_path and os.path.isfile(key_path)):
            raise ValueError("Enter the SSH password or choose a private key.")
        remote_dir = validate_remote_dir(self.remote_dir.get(), username)
        domain = self.domain.get().strip() or DEFAULT_DOMAIN
        admin_password = validate_admin_password(self.admin_password.get())
        return {
            "host": host,
            "ssh_port": ssh_port,
            "username": username,
            "password": password,
            "key_path": key_path,
            "remote_dir": remote_dir,
            "app_port": app_port,
            "domain": domain,
            "admin_password": admin_password,
        }

    def _set_busy(self, busy):
        self._busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        for button in (self.deploy_btn, self.upload_btn, self.restart_btn, self.check_btn, self.brouter_btn):
            button.configure(state=state)

    def _start(self, title, work):
        if self._busy:
            return
        try:
            settings = self._settings()
        except ValueError as exc:
            messagebox.showerror("Schoolvergelijk deploy", str(exc))
            return
        self._save_config()
        self.log_box.delete("1.0", tk.END)
        self.log(title)
        self._set_busy(True)

        def runner():
            error = None
            try:
                work(settings)
            except Exception as exc:
                error = str(exc)
                self.log(f"FAILED: {error}")

            def finish():
                self._set_busy(False)
                if error:
                    messagebox.showerror("Schoolvergelijk deploy", error)

            self.win.after(0, finish)

        threading.Thread(target=runner, daemon=True).start()

    def _connect(self, settings):
        ssh = SSH(
            settings["host"],
            settings["ssh_port"],
            settings["username"],
            settings["password"],
            settings["key_path"],
        )
        self.log(f"Connecting to {settings['username']}@{settings['host']}:{settings['ssh_port']}...")
        ssh.connect()
        self.log("Connected.")
        return ssh

    def _on_deploy(self):
        def work(settings):
            ssh = self._connect(settings)
            try:
                before = snapshot(ssh)
                self.log("Other sites before deploy:")
                self.log(format_snapshot(*before))
                self.log(f"Uploading the site to {settings['remote_dir']}...")
                upload_site(ssh, settings["remote_dir"], self.log)
                install_service(ssh, settings["remote_dir"], settings["app_port"], settings["admin_password"], self.log)
                after = snapshot(ssh)
                self.log("Other sites after deploy:")
                self.log(format_snapshot(*after))
                problems = neighbour_regressions(before, after)
                if problems:
                    raise RuntimeError("Schoolvergelijk was updated, but a neighbouring service changed:\n" + "\n".join(problems))
                if after[0].get(SERVICE_NAME) != "active":
                    raise RuntimeError("The schoolvergelijk service is not active after install.")
                self.log(f"Schoolvergelijk is serving http://127.0.0.1:{settings['app_port']}/ on the Pi.")
                if after[0].get("cloudflared") != "active":
                    self.log("cloudflared is not active. The public name will not answer until that service is running.")
                self.log(cloudflare_steps(settings["domain"], settings["app_port"]).rstrip())
            finally:
                ssh.close()

        self._start("Deploy schoolvergelijk and start the service", work)

    def _on_upload(self):
        def work(settings):
            ssh = self._connect(settings)
            try:
                self.log(f"Uploading the site to {settings['remote_dir']}...")
                upload_site(ssh, settings["remote_dir"], self.log)
                self.log("Upload finished. Restart schoolvergelijk if launcher.py changed; the pages are read from disk on each request.")
            finally:
                ssh.close()

        self._start("Upload the schoolvergelijk site", work)

    def _on_restart(self):
        def work(settings):
            ssh = self._connect(settings)
            try:
                before = snapshot(ssh)
                self.log("Other sites before restart:")
                self.log(format_snapshot(*before))
                install_service(ssh, settings["remote_dir"], settings["app_port"], settings["admin_password"], self.log)
                after = snapshot(ssh)
                self.log("Other sites after restart:")
                self.log(format_snapshot(*after))
                problems = neighbour_regressions(before, after)
                if problems:
                    raise RuntimeError("Schoolvergelijk was restarted, but a neighbouring service changed:\n" + "\n".join(problems))
            finally:
                ssh.close()

        self._start("Restart the schoolvergelijk service", work)

    def _on_brouter(self):
        def work(settings):
            ssh = self._connect(settings)
            try:
                before = snapshot(ssh)
                install_brouter(ssh, self.log)
                # schoolvergelijk again, so its unit points at the local BRouter
                install_service(ssh, settings["remote_dir"], settings["app_port"], settings["admin_password"], self.log)
                after = snapshot(ssh)
                self.log("Other sites after installing BRouter:")
                self.log(format_snapshot(*after))
                problems = neighbour_regressions(before, after)
                if problems:
                    raise RuntimeError("BRouter was installed, but a neighbouring service changed:\n" + "\n".join(problems))
                self.log("Done. Run this button again now and then to fetch a newer map of Flanders (brouter.de updates it weekly).")
            finally:
                ssh.close()

        self._start("Install the local BRouter on the Pi", work)

    def _on_check(self):
        def work(settings):
            ssh = self._connect(settings)
            try:
                units, ports = snapshot(ssh)
                self.log(format_snapshot(units, ports))
                code, out, err = ssh.run("bash -lc 'command -v pm2 >/dev/null && pm2 status || true'")
                if out.strip():
                    self.log(out.rstrip())
                if units.get("cloudflared") != "active":
                    self.log("cloudflared is not active. The public names will not answer until that service is up.")
                self.log("Nothing was changed.")
            finally:
                ssh.close()

        self._start("Check the other sites", work)

    def run(self):
        self.win.protocol("WM_DELETE_WINDOW", self._on_close)
        self.win.mainloop()

    def _on_close(self):
        self._save_config()
        self.win.destroy()


def main():
    os.chdir(PROJECT_ROOT)
    DeployApp().run()


if __name__ == "__main__":
    main()
