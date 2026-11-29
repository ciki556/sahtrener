"""Dugme „Analiziraj i objavi na veb“ u pregledaču na računaru.

Jedan klik radi sve što treba da veb verzija (GitHub Pages, folder docs/) dobije nove partije:
  1. povuče nove partije sa chess.com,
  2. sačeka da ih pozadinski posao analizira za Trening, Otvaranja, Navike i brojač !!,
  3. analizira ih Stockfish-om potez po potez (isto što pregledač radi kad otvoriš partiju),
  4. pokrene export_static.py, koji iznova pravi docs/,
  5. uradi git add, commit i push.

Posao radi u pozadini; pregledač pita /api/publish/status dok traje. `start(v)` dobija modul pregledača
kao argument, jer se viewer.py pokreće kao __main__ i ne sme da se uveze drugi put.
"""
import datetime as dt
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_lock = threading.Lock()
STATE = {"running": False, "step": "", "done": 0, "total": 0, "error": None, "result": None, "url": None,
         "new": 0, "finished": None}


def status():
    with _lock:
        s = dict(STATE)
    s["ready"] = (ROOT / ".git").exists()
    return s


def _set(**kw):
    with _lock:
        STATE.update(kw)


def git(*args, timeout=120):
    """Pokreni git u folderu projekta. Nikad ne čeka na unos lozinke (to bi zaglavilo dugme)."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def pages_url():
    """Adresa veb verzije, izvedena iz adrese GitHub repozitorijuma (https ili ssh oblik)."""
    code, out, _ = git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", out) if code == 0 else None
    return f"https://{m.group(1).lower()}.github.io/{m.group(2)}/" if m else None


def start(v):
    with _lock:
        if STATE["running"]:
            return dict(STATE)
        STATE.update(running=True, step="Počinjem…", done=0, total=0, error=None, result=None, new=0,
                     finished=None)
    threading.Thread(target=_run, args=(v,), daemon=True).start()
    return status()


def _fail(msg):
    _set(running=False, error=msg, step="", finished=time.time())


def _run(v):
    try:
        if not (ROOT / ".git").exists():
            return _fail("Ovaj folder još nije povezan sa GitHub-om (nema git repozitorijuma).")
        url = pages_url()
        _set(url=url)

        # 1. nove partije
        _set(step="Povlačim nove partije sa chess.com…")
        try:
            new = v.refresh_games()["new"]
        except Exception as e:
            return _fail(f"Ne mogu da povučem partije sa chess.com ({type(e).__name__}). Proveri internet.")
        _set(new=new)

        # 2. pozadinska analiza (Trening, Otvaranja, Navike, brojač !!) mora da završi pre izvoza
        v.start_background()
        while v.BG.get("running"):
            what = "Analiziram nove partije za Trening i Navike" if v.BG.get("phase") == "analiza" else "Tražim !! poteze"
            _set(step=what + "…", done=v.BG.get("done", 0), total=v.BG.get("total", 0))
            time.sleep(1)
        if v.BG.get("error"):
            return _fail("Pozadinska analiza nije uspela: " + str(v.BG["error"]))

        # 3. analiza potez po potez za prikaz partije
        todo = [g["id"] for g in v.GAMES if not (v.CACHE / f"{g['raw']['uuid']}.json").exists()]
        for n, idx in enumerate(todo):
            _set(step="Stockfish analizira partije potez po potez…", done=n, total=len(todo))
            v.analyze_game(idx)
        _set(done=len(todo), total=len(todo))

        # 4. izvoz u docs/
        _set(step="Pravim veb verziju (docs/)…", done=0, total=0)
        r = subprocess.run([sys.executable, str(ROOT / "export_static.py")], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0:
            tail = " ".join((r.stdout + "\n" + r.stderr).strip().splitlines()[-3:])
            return _fail("Izvoz nije uspeo: " + tail[:400])

        # 5. git
        _set(step="Šaljem na GitHub…")
        code, _, err = git("add", "-A")
        if code != 0:
            return _fail("git add nije uspeo: " + err[:300])
        changed = git("diff", "--cached", "--quiet")[0] != 0
        if changed:
            msg = f"Objava {dt.date.today().strftime('%d.%m.%Y.')}: {len(v.GAMES)} partija" + (f", novih {new}" if new else "")
            code, out, err = git("commit", "-m", msg)
            if code != 0:
                return _fail("git commit nije uspeo: " + (err or out)[:300])
        code, out, err = git("push", "origin", "HEAD", timeout=300)
        if code != 0:
            low = err.lower()
            if "could not read username" in low or "authentication" in low or "permission" in low or "403" in low:
                return _fail("GitHub je odbio slanje: ovaj računar nije prijavljen na GitHub. U Terminalu, u ovom "
                             "folderu, jednom pokreni „git push“ i prijavi se, pa klikni ponovo.")
            return _fail("git push nije uspeo: " + err[-300:])
        if changed:
            res = (f"Objavljeno. Novih partija: {new}. " if new else "Objavljeno (bez novih partija). ") + \
                  "Veb verzija se osveži za minut ili dva."
        else:
            res = "Nema ničeg novog za objavu: veb verzija je već ažurna."
        _set(running=False, step="", result=res, finished=time.time())
    except subprocess.TimeoutExpired:
        _fail("Predugo traje (git ili izvoz ne odgovara). Probaj ponovo.")
    except Exception as e:  # dugme ne sme da sruši pregledač
        _fail(f"{type(e).__name__}: {e}")
