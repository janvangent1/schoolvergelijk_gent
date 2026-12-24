"""Venster om de schooldata te bouwen (build_data.py) en te volgen hoe het loopt.

Starten:  .venv/Scripts/python build_gui.py          (--start: meteen beginnen)

Toont per fase hoe ver de build is (met tempo en geschatte resterende tijd), waarmee hij nu bezig is, en apart
de fouten en meldingen. Het volledige verloop komt ook in data/build_vlaanderen.log. Stoppen kan altijd: wat al
gedownload is, blijft in data/cache, dus een volgende start gaat daar verder.
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

ROOT = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(ROOT, "data", "build_vlaanderen.log")
VENV_PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe") if os.name == "nt" else os.path.join(ROOT, ".venv", "bin", "python")

# de fasen zoals build_data.py ze meldt (@@fase|klaar|totaal|waarmee bezig), in volgorde
FASEN = [
    ("Register", "Officiële scholenlijsten van heel Vlaanderen en infomomenten"),
    ("Schoolfiches", "Studieaanbod, campussen en contact, alle scholen van Vlaanderen"),
    ("Verslaglijsten", "Lijst met doorlichtingsverslagen, alle scholen van Vlaanderen"),
    ("Verslagen (PDF)", "Recentste doorlichtingsverslag per school downloaden"),
    ("Gentse lijsten", "Eerst de ±45 met de hand nagekeken STEM/IW-scholen rond Gent"),
    ("Middelbare scholen", "Heel Vlaanderen: verslagen lezen, aanbod, infomomenten"),
    ("Lagere scholen", "Heel Vlaanderen: verslagen lezen, net, methode, kleuterschool"),
    ("Schrijven", "data.js, regio's en fiches wegschrijven"),
]
MODI = [("normaal", "Normaal (cache hergebruiken)", []),
        ("refresh", "Verversen (opnieuw ophalen wat kan veranderen)", ["--refresh"]),
        ("fresh", "Alles opnieuw downloaden", ["--fresh"])]

# fout = een school of schoolnummer valt weg, of de build crasht; melding = iets om na te kijken, maar de build gaat door
FOUT_RE = re.compile(r"overgeslagen: |Traceback|^\w*(Error|Exception)\b|^\s*File \"")
MELDING_RE = re.compile(r"^\s*!\s|NIEUWER VERSLAG|niet bereikbaar|download mislukt|downloads mislukt|niet leesbaar|vorige versie gebruikt")


def fmt_duur(s: float) -> str:
    s = int(max(0, s))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} u {(s % 3600) // 60:02d} min"


def fmt_n(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class BuildGui:
    def __init__(self) -> None:
        self.win = tk.Tk()
        self.win.title("Schooldata bouwen – Woar stéék ek mijne klêne op schol")
        self.win.geometry("1100x820")
        self.win.minsize(900, 600)
        self.q: queue.Queue = queue.Queue()
        self.proc: subprocess.Popen | None = None
        self.gestopt = False
        self.start_tijd = None
        self.log_file = None
        self.fase = {}            # naam → {"n", "tot", "t0", "n0", "klaar", "wat"}
        self.huidig = None
        self.tellers = {"fouten": 0, "meldingen": 0, "scholen": 0}
        self._bouw()
        self.win.protocol("WM_DELETE_WINDOW", self._sluiten)
        self.win.after(200, self._poll)
        self.win.after(1000, self._tik)

    # ---------- opbouw
    def _bouw(self) -> None:
        st = ttk.Style(self.win)
        st.configure("Kop.TLabel", font=("Segoe UI", 15, "bold"))
        st.configure("Fase.TLabel", font=("Segoe UI", 10, "bold"))
        st.configure("Status.TLabel", font=("Segoe UI", 11, "bold"))
        top = ttk.Frame(self.win, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Schooldata bouwen · heel Vlaanderen", style="Kop.TLabel").pack(side="left")
        self.knop_stop = ttk.Button(top, text="Stop", command=self.stop, state="disabled")
        self.knop_stop.pack(side="right")
        self.knop_start = ttk.Button(top, text="Start", command=self.start)
        self.knop_start.pack(side="right", padx=(0, 8))

        opt = ttk.Frame(self.win, padding=(14, 0, 14, 6))
        opt.pack(fill="x")
        self.modus = tk.StringVar(value="normaal")
        for key, label, _ in MODI:
            ttk.Radiobutton(opt, text=label, value=key, variable=self.modus).pack(side="left", padx=(0, 14))

        stat = ttk.Frame(self.win, padding=(14, 2, 14, 8))
        stat.pack(fill="x")
        self.lbl_status = ttk.Label(stat, text="Nog niet gestart", style="Status.TLabel")
        self.lbl_status.pack(side="left")
        self.lbl_tijd = ttk.Label(stat, text="")
        self.lbl_tijd.pack(side="right")

        fr = ttk.LabelFrame(self.win, text="Fasen", padding=(10, 6))
        fr.pack(fill="x", padx=14)
        fr.columnconfigure(2, weight=1)
        self.rij = {}
        for i, (naam, uitleg) in enumerate(FASEN):
            ico = ttk.Label(fr, text="·", width=2)
            ico.grid(row=i, column=0, sticky="w")
            lbl = ttk.Label(fr, text=naam, style="Fase.TLabel", width=18)
            lbl.grid(row=i, column=1, sticky="w")
            bar = ttk.Progressbar(fr, maximum=1000, length=320)
            bar.grid(row=i, column=2, sticky="ew", padx=8, pady=3)
            txt = ttk.Label(fr, text=uitleg, width=58, foreground="#666")
            txt.grid(row=i, column=3, sticky="w")
            self.rij[naam] = (ico, bar, txt, uitleg)

        nu = ttk.Frame(self.win, padding=(14, 8, 14, 2))
        nu.pack(fill="x")
        ttk.Label(nu, text="Nu bezig met:", style="Fase.TLabel").pack(side="left")
        self.lbl_nu = ttk.Label(nu, text="–")
        self.lbl_nu.pack(side="left", padx=6)
        tel = ttk.Frame(self.win, padding=(14, 2, 14, 6))
        tel.pack(fill="x")
        self.lbl_tel = ttk.Label(tel, text="")
        self.lbl_tel.pack(side="left")

        nb = ttk.Notebook(self.win)
        nb.pack(fill="both", expand=True, padx=14, pady=(2, 6))
        self.txt_log = scrolledtext.ScrolledText(nb, wrap="none", font=("Consolas", 9), height=10)
        self.txt_fout = scrolledtext.ScrolledText(nb, wrap="word", font=("Consolas", 9), height=10)
        nb.add(self.txt_fout, text="Fouten en meldingen (0)")
        nb.add(self.txt_log, text="Volledig verloop")
        self.nb = nb
        for w in (self.txt_log, self.txt_fout):
            w.tag_configure("fout", foreground="#c62828")
            w.tag_configure("melding", foreground="#b26b00")
            w.tag_configure("kop", font=("Consolas", 9, "bold"))
            w.configure(state="disabled")
        self.autoscroll = tk.BooleanVar(value=True)
        voet = ttk.Frame(self.win, padding=(14, 0, 14, 10))
        voet.pack(fill="x")
        ttk.Checkbutton(voet, text="automatisch meescrollen", variable=self.autoscroll).pack(side="left")
        ttk.Label(voet, text=f"Log: {LOG_PATH}", foreground="#666").pack(side="right")

    # ---------- starten en stoppen
    def start(self) -> None:
        if self.proc:
            return
        py = VENV_PY if os.path.exists(VENV_PY) else sys.executable
        args = next(a for k, _, a in MODI if k == self.modus.get())
        if self.modus.get() == "fresh" and not messagebox.askyesno(
                "Alles opnieuw", "Alles opnieuw downloaden duurt voor heel Vlaanderen vele uren. Zeker?"):
            return
        self._reset()
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        self.log_file = open(LOG_PATH, "w", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", SCHOOLVERGELIJK_VOORTGANG="1")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen([py, "-u", os.path.join(ROOT, "build_data.py"), *args], cwd=ROOT, env=env,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         text=True, encoding="utf-8", errors="replace", creationflags=flags)
        except OSError as e:
            messagebox.showerror("Starten mislukt", str(e))
            return
        self.start_tijd = time.time()
        self.gestopt = False
        self.knop_start.configure(state="disabled")
        self.knop_stop.configure(state="normal")
        self.lbl_status.configure(text="Bezig…", foreground="#1b64be")
        self._regel(f"Gestart: {py} build_data.py {' '.join(args)}", "kop")
        threading.Thread(target=self._lees, args=(self.proc,), daemon=True).start()

    def stop(self) -> None:
        if not self.proc:
            return
        if not messagebox.askyesno("Stoppen", "De build stoppen? Wat al gedownload is, blijft in de cache; "
                                              "de vorige data op de site blijft staan."):
            return
        self.gestopt = True
        try:
            self.proc.terminate()
        except OSError:
            pass

    def _sluiten(self) -> None:
        if self.proc:
            if not messagebox.askyesno("Afsluiten", "De build loopt nog. Stoppen en afsluiten?"):
                return
            self.gestopt = True
            try:
                self.proc.terminate()
            except OSError:
                pass
        self.win.destroy()

    def _reset(self) -> None:
        self.fase.clear()
        self.huidig = None
        self.tellers = {"fouten": 0, "meldingen": 0, "scholen": 0}
        for naam, (ico, bar, txt, uitleg) in self.rij.items():
            ico.configure(text="·", foreground="")
            bar.configure(value=0)
            txt.configure(text=uitleg, foreground="#666")
        for w in (self.txt_log, self.txt_fout):
            w.configure(state="normal")
            w.delete("1.0", "end")
            w.configure(state="disabled")
        self.nb.tab(0, text="Fouten en meldingen (0)")
        self.lbl_nu.configure(text="–")
        self._tellers()

    # ---------- uitvoer lezen (thread) en verwerken (Tk)
    def _lees(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            self.q.put(("regel", line.rstrip("\n")))
        self.q.put(("einde", proc.wait()))

    def _poll(self) -> None:
        try:
            for _ in range(500):
                soort, x = self.q.get_nowait()
                if soort == "regel":
                    self._verwerk(x)
                else:
                    self._einde(x)
        except queue.Empty:
            pass
        if self.log_file:
            self.log_file.flush()   # zodat data/build_vlaanderen.log ook tijdens de build bij is
        self.win.after(200, self._poll)

    def _verwerk(self, line: str) -> None:
        if line.startswith("@@"):
            try:
                naam, n, tot, wat = line[2:].split("|", 3)
                self._fase(naam, int(n), int(tot), wat)
            except ValueError:
                pass
            return
        if self.log_file:
            self.log_file.write(line + "\n")
        if line.startswith("- "):
            self.tellers["scholen"] += 1
            self.lbl_nu.configure(text=line[2:][:120])
        if FOUT_RE.search(line):
            self.tellers["fouten"] += 1
            self._fout(line, "fout")
            self._regel(line, "fout")
        elif MELDING_RE.search(line):
            self.tellers["meldingen"] += 1
            self._fout(line, "melding")
            self._regel(line, "melding")
        else:
            self._regel(line, "kop" if line.startswith("===") else None)
        self._tellers()

    def _fase(self, naam: str, n: int, tot: int, wat: str) -> None:
        nu = time.time()
        f = self.fase.get(naam)
        if f is None:
            # vorige fasen zijn klaar
            for vorige, _ in FASEN:
                if vorige == naam:
                    break
                if vorige in self.fase and not self.fase[vorige]["klaar"]:
                    self._klaar(vorige)
            f = self.fase[naam] = {"n": n, "tot": tot, "t0": nu, "n0": n, "klaar": False}
        if tot and f["tot"] != tot:   # nieuw totaal (bv. eerst 0 tijdens het voorbereiden)
            f.update(tot=tot, t0=nu, n0=n)
        f["n"], f["tot"] = n, tot
        self.huidig = naam
        if naam not in self.rij:
            return
        ico, bar, txt, _ = self.rij[naam]
        ico.configure(text="▶", foreground="#1b64be")
        bar.configure(value=int(1000 * n / tot) if tot else 0)
        tekst = f"{fmt_n(n)} / {fmt_n(tot)}" if tot else "voorbereiden…"
        duur = nu - f["t0"]
        if tot and n > f["n0"] and duur > 8:
            tempo = (n - f["n0"]) / duur
            tekst += f" · {tempo * 60:.0f} per min · nog ±{fmt_duur((tot - n) / tempo)}"
        txt.configure(text=tekst, foreground="#191919")
        if wat:
            self.lbl_nu.configure(text=f"{naam}: {wat[:110]}")
        if tot and n >= tot:
            self._klaar(naam)

    def _klaar(self, naam: str) -> None:
        f = self.fase.get(naam)
        if not f or naam not in self.rij:
            return
        f["klaar"] = True
        ico, bar, txt, _ = self.rij[naam]
        ico.configure(text="✓", foreground="#0a9a20")
        bar.configure(value=1000)
        txt.configure(text=(f"{fmt_n(f['tot'])} klaar" if f["tot"] > 1 else "klaar") + f" · {fmt_duur(time.time() - f['t0'])}",
                      foreground="#006c10")

    def _einde(self, code: int) -> None:
        if self.log_file:
            self.log_file.write(f"exit {code}\n")
            self.log_file.close()
            self.log_file = None
        self.proc = None
        self.knop_start.configure(state="normal")
        self.knop_stop.configure(state="disabled")
        duur = fmt_duur(time.time() - (self.start_tijd or time.time()))
        if code == 0:
            if self.huidig:
                self._klaar(self.huidig)
            self.lbl_status.configure(text=f"Klaar na {duur}", foreground="#006c10")
            self._regel(f"Klaar na {duur}.", "kop")
            self.lbl_nu.configure(text="–")
        elif self.gestopt:
            self.lbl_status.configure(text=f"Gestopt na {duur} (de cache blijft; Start gaat verder)", foreground="#b26b00")
            self._regel("Gestopt.", "melding")
        else:
            self.lbl_status.configure(text=f"Mislukt (code {code}) na {duur}: zie Fouten en meldingen", foreground="#c62828")
            self._fout(f"build_data.py stopte met code {code}", "fout")
            if self.huidig and self.huidig in self.rij:
                self.rij[self.huidig][0].configure(text="✕", foreground="#c62828")
        self.start_tijd = None

    # ---------- tekst
    def _regel(self, line: str, tag: str | None) -> None:
        w = self.txt_log
        w.configure(state="normal")
        w.insert("end", line + "\n", tag or ())
        if int(w.index("end-1c").split(".")[0]) > 6000:
            w.delete("1.0", "1001.0")
        w.configure(state="disabled")
        if self.autoscroll.get():
            w.see("end")

    def _fout(self, line: str, tag: str) -> None:
        w = self.txt_fout
        w.configure(state="normal")
        fase = f"[{self.huidig}] " if self.huidig else ""
        w.insert("end", f"{time.strftime('%H:%M:%S')} {fase}{line.strip()}\n", tag)
        w.configure(state="disabled")
        if self.autoscroll.get():
            w.see("end")
        self.nb.tab(0, text=f"Fouten en meldingen ({self.tellers['fouten'] + self.tellers['meldingen']})")

    def _tellers(self) -> None:
        t = self.tellers
        self.lbl_tel.configure(text=f"Scholen verwerkt: {fmt_n(t['scholen'])}   ·   Fouten: {fmt_n(t['fouten'])}   ·   "
                                    f"Meldingen: {fmt_n(t['meldingen'])}",
                               foreground="#c62828" if t["fouten"] else "")

    def _tik(self) -> None:
        if self.start_tijd:
            fase_nr = next((i + 1 for i, (n, _) in enumerate(FASEN) if n == self.huidig), 0)
            self.lbl_tijd.configure(text=f"fase {fase_nr} van {len(FASEN)} · bezig sinds {fmt_duur(time.time() - self.start_tijd)}")
        self.win.after(1000, self._tik)

    def run(self) -> None:
        self.win.mainloop()


if __name__ == "__main__":
    gui = BuildGui()
    if "--start" in sys.argv:   # meteen starten
        gui.win.after(300, gui.start)
    gui.run()
