"""Schooldata verversen vanuit de beheerpagina: met de hand, of automatisch om de zoveel dagen om 2 uur 's nachts.

build_data.py --refresh draait als apart proces, zodat de site gewoon blijft werken. Het schrijft web/data.js
pas aan het einde en in één keer; mislukt er iets, dan blijft de vorige data.js staan. De launcher leest
data.js bij elke aanvraag van schijf, dus de nieuwe gegevens zijn meteen zichtbaar.

Wat bewaard wordt (data/refresh.json): de instelling voor automatisch verversen en een korte geschiedenis
van de laatste verversingen met wat er veranderde. Het volledige verloop van de laatste keer staat in
data/refresh.log. Geen bezoekersgegevens.
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta

AUTO_CHOICES = (0, 1, 2, 3, 7, 14, 30)   # 0 = uit
AUTO_HOUR = 2                            # om 2 uur 's nachts ...
AUTO_UNTIL = 6                           # ... of, als de Pi toen uit stond of de klok verspringt, tot 6 uur
MAX_SECONDS = 14 * 3600                  # daarna wordt het proces gestopt (heel Vlaanderen: een verversing duurt uren)
KEEP_RUNS = 12
NEWER_PREFIX = "NIEUWER VERSLAG: "


def read_site(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        return json.loads(raw[raw.index("{"):raw.rstrip().rstrip(";").rindex("}") + 1])
    except (OSError, ValueError):
        return None


def read_fiche(fiche_dir: str, sid: str) -> dict:
    try:
        with open(os.path.join(fiche_dir, f"{sid}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def summarize(js: dict | None, fiche_dir: str | None = None) -> dict:
    """Per school wat een verversing kan veranderen: in welke lijsten ze staat, aanbod, verslagen en
    infomomenten. Sinds formaat 3 staat alles per school in web/fiche/<id>.json (ook de lijsten en de lichte
    gegevens); data.js bevat enkel de lijsten zelf."""
    js = js or {}
    if (js.get("formaat") or 0) >= 3:
        titel = {k: L.get("kort") or L.get("titel") or k for k, L in (js.get("lijsten") or {}).items()}
        out = {}
        for fn in os.listdir(fiche_dir) if fiche_dir and os.path.isdir(fiche_dir) else []:
            if not fn.endswith(".json"):
                continue
            z = read_fiche(fiche_dir, fn[:-5])
            s = z.get("licht") or {}
            out[fn[:-5]] = {
                "naam": s.get("naam", fn[:-5]),
                "lijsten": {titel.get(k, k) for k in z.get("lijsten") or {}},
                "aanbod": set(z.get("aanbod") or []),
                "verslagen": {h.get("id") for h in z.get("historiek") or []},
                "momenten": {(m.get("datum"), m.get("tijd") or "", m.get("soort") or "") for m in s.get("infomomenten") or []},
                "campussen": len(s.get("campussen") or []),
            }
        return out
    lists = {}
    for key, L in (js.get("lijsten") or {}).items():
        for e in L.get("scholen") or []:
            lists.setdefault(e["id"], set()).add(L.get("kort") or L.get("titel") or key)
    out = {}
    for sid, s in (js.get("scholen") or {}).items():
        z = read_fiche(fiche_dir, sid) if fiche_dir else {}
        out[sid] = {
            "naam": s.get("naam", sid),
            "lijsten": lists.get(sid, set()),
            "aanbod": set(z.get("aanbod") or []),
            "verslagen": {h.get("id") for h in z.get("historiek") or []},
            "momenten": {(m.get("datum"), m.get("tijd") or "", m.get("soort") or "") for m in s.get("infomomenten") or []},
            "campussen": len(s.get("campussen") or []),
        }
    return out


def changes(before: dict, after: dict) -> list[str]:
    """Korte, leesbare regels over wat er veranderde, per school."""
    today = date.today().isoformat()
    lines = []
    for key, new in after.items():
        old = before.get(key)
        if not old:
            lines.append(f"{new['naam']}: nieuw ({', '.join(sorted(new['lijsten'])) or 'in geen lijst'})")
            continue
        parts = []
        if new["lijsten"] - old["lijsten"]:
            parts.append("nu ook bij " + ", ".join(sorted(new["lijsten"] - old["lijsten"])))
        if old["lijsten"] - new["lijsten"]:
            parts.append("niet meer bij " + ", ".join(sorted(old["lijsten"] - new["lijsten"])))
        added = sorted(m for m in new["momenten"] - old["momenten"] if (m[0] or "") >= today)
        if added:
            parts.append(f"{len(added)} {'nieuw infomoment' if len(added) == 1 else 'nieuwe infomomenten'}"
                         f" ({', '.join(datetime.fromisoformat(m[0]).strftime('%d/%m') for m in added[:4])}{'…' if len(added) > 4 else ''})")
        gone = [m for m in old["momenten"] - new["momenten"] if (m[0] or "") >= today]
        if gone:
            parts.append(f"{len(gone)} infomoment{'en' if len(gone) > 1 else ''} verdwenen")
        plus, minus = sorted(new["aanbod"] - old["aanbod"]), sorted(old["aanbod"] - new["aanbod"])
        if plus:
            parts.append("aanbod erbij: " + ", ".join(plus[:3]) + ("…" if len(plus) > 3 else ""))
        if minus:
            parts.append("aanbod weg: " + ", ".join(minus[:3]) + ("…" if len(minus) > 3 else ""))
        reports = new["verslagen"] - old["verslagen"]
        if reports:
            parts.append(f"{len(reports)} nieuw verslag{'en' if len(reports) > 1 else ''} in de historiek")
        if new["campussen"] != old["campussen"]:
            parts.append(f"campussen {old['campussen']} → {new['campussen']}")
        if parts:
            lines.append(f"{new['naam']}: " + "; ".join(parts))
    for key, old in before.items():
        if key not in after:
            lines.append(f"{old['naam']}: niet meer in de lijsten")
    return lines


def load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            js = json.load(f)
        return js if isinstance(js, dict) else {}
    except (OSError, ValueError):
        return {}


class Refresher:
    def __init__(self, root: str, data_dir: str, data_js: str):
        self.root = root
        self.data_js = data_js
        self.state_path = os.path.join(data_dir, "refresh.json")
        self.log_path = os.path.join(data_dir, "refresh.log")
        self.lock = threading.Lock()
        self.state = load_state(self.state_path)
        if self.state.get("auto_days") not in AUTO_CHOICES:
            self.state["auto_days"] = 0
        self.state.setdefault("runs", [])
        self.running: dict | None = None          # {"start", "reden"} zolang er een verversing loopt
        self.lines: collections.deque = collections.deque(maxlen=400)
        self._gen = (None, None)                  # (mtime van data.js, datum 'gegenereerd')
        self.enabled = True                       # False op de Pi (launcher.py --no-refresh): daar wordt niet ververst

    # ---------- bewaren
    def _save(self) -> None:
        tmp = self.state_path + ".tmp"
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_path)

    def set_auto(self, days: int) -> bool:
        if days not in AUTO_CHOICES:
            return False
        with self.lock:
            self.state["auto_days"] = days
            self._save()
        print(f"schooldata: automatisch verversen {'uit' if days == 0 else f'om de {days} dag(en) om {AUTO_HOUR}:00'}", flush=True)
        return True

    # ---------- verversen
    def start(self, reden: str) -> bool:
        if not self.enabled:
            return False
        with self.lock:
            if self.running:
                return False
            self.running = {"start": time.time(), "reden": reden}
            self.lines.clear()
        threading.Thread(target=self._run, args=(reden,), name="schooldata-verversen", daemon=True).start()
        return True

    def _run(self, reden: str) -> None:
        started = time.time()
        print(f"schooldata: verversen gestart ({reden})", flush=True)
        fiche_dir = os.path.join(os.path.dirname(self.data_js), "fiche")
        before = summarize(read_site(self.data_js), fiche_dir)
        old_mtime = os.path.getmtime(self.data_js) if os.path.exists(self.data_js) else None
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        cmd = [sys.executable, os.path.join(self.root, "build_data.py"), "--refresh"]
        code, message = None, ""
        try:
            proc = subprocess.Popen(cmd, cwd=self.root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
            killer = threading.Timer(MAX_SECONDS, proc.kill)
            killer.start()
            try:
                for line in proc.stdout:
                    self.lines.append(line.rstrip("\n"))
                code = proc.wait()
            finally:
                killer.cancel()
            if code != 0:
                last = next((l for l in reversed(self.lines) if l.strip()), "")
                message = (f"gestopt na {MAX_SECONDS // 60} minuten" if time.time() - started >= MAX_SECONDS
                           else f"build_data.py stopte met fout {code}" + (f": {last[-200:]}" if last else ""))
        except Exception as e:  # bv. Python niet gevonden
            code, message = -1, f"{type(e).__name__}: {e}"
        after_js = read_site(self.data_js)
        ok = code == 0 and after_js is not None and (old_mtime is None or os.path.getmtime(self.data_js) != old_mtime)
        if code == 0 and not ok:
            message = "data.js werd niet vernieuwd"
        run = {
            "start": datetime.fromtimestamp(started).isoformat(timespec="seconds"),
            "duur": round(time.time() - started),
            "reden": reden,
            "ok": ok,
            "melding": message,
            "wijzigingen": changes(before, summarize(after_js, fiche_dir))[:60] if ok else [],
            "nieuwer": [l[len(NEWER_PREFIX):] for l in self.lines if l.startswith(NEWER_PREFIX)],
            "onbereikbaar": sum(1 for l in self.lines if "niet bereikbaar" in l),
        }
        try:
            with open(self.log_path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n")
        except OSError:
            pass
        with self.lock:
            self.state["runs"] = ([run] + self.state["runs"])[:KEEP_RUNS]
            self.running = None
            try:
                self._save()
            except OSError as e:
                print(f"schooldata: refresh.json niet bewaard: {type(e).__name__}", flush=True)
        dur = f"{run['duur'] // 60} min {run['duur'] % 60} s"
        print(f"schooldata: {'klaar' if ok else 'mislukt'} na {dur}"
              + (f", {len(run['wijzigingen'])} scholen gewijzigd" if ok else f": {message}"), flush=True)

    # ---------- automatisch
    def _generated(self) -> date | None:
        try:
            mtime = os.path.getmtime(self.data_js)
        except OSError:
            return None
        if self._gen[0] != mtime:   # data.js alleen opnieuw lezen als het veranderde
            try:
                gen = date.fromisoformat((read_site(self.data_js) or {}).get("gegenereerd") or "")
            except ValueError:
                gen = None
            self._gen = (mtime, gen)
        return self._gen[1]

    def next_auto(self, now: datetime | None = None) -> datetime | None:
        """Wanneer de volgende automatische verversing gepland is (None = uit)."""
        days = self.state.get("auto_days") or 0
        if not days:
            return None
        now = now or datetime.now()
        gen = self._generated() or date.min + timedelta(days=1)
        due = max(gen + timedelta(days=days), now.date())
        if due == now.date() and (now.hour >= AUTO_UNTIL or self.state.get("last_auto") == due.isoformat()):
            due += timedelta(days=1)
        return datetime(due.year, due.month, due.day, AUTO_HOUR)

    def _tick(self) -> None:
        now = datetime.now()
        nxt = self.next_auto(now)
        if nxt and nxt.date() == now.date() and AUTO_HOUR <= now.hour < AUTO_UNTIL and not self.running:
            with self.lock:
                self.state["last_auto"] = now.date().isoformat()   # hoogstens één poging per nacht
                self._save()
            self.start("automatisch")

    def start_scheduler(self) -> None:
        if not self.enabled:
            return
        def loop():
            while True:
                time.sleep(30)
                try:
                    self._tick()
                except Exception as e:
                    print(f"schooldata: planning: {type(e).__name__}", flush=True)
        threading.Thread(target=loop, name="schooldata-planning", daemon=True).start()

    # ---------- voor de beheerpagina
    def status(self) -> dict:
        if not self.enabled:
            return {"uit": True}
        with self.lock:
            return {
                "running": dict(self.running) if self.running else None,
                "lines": list(self.lines)[-14:],
                "auto_days": self.state.get("auto_days") or 0,
                "next": self.next_auto(),
                "runs": [dict(r) for r in self.state.get("runs", [])],
                "log": [] if self.running else (list(self.lines) or self._log_file()),
            }

    def _log_file(self) -> list[str]:
        try:
            with open(self.log_path, encoding="utf-8") as f:
                return f.read().splitlines()[-400:]
        except OSError:
            return []
