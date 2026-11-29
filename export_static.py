"""Izvoz statičke verzije pregledača u docs/ (za GitHub Pages, bez servera).

Pokretanje:  python3 export_static.py            (samo partije čija je analiza već u data/viewer/)
             python3 export_static.py --analyze  (prvo Stockfish-om analizira partije koje fale; traje)

Ništa se ovde ne računa iznova: pozivaju se iste funkcije koje koristi viewer.py, a njihovi odgovori
se upisuju kao JSON fajlovi koje u pregledaču čita static_api.js. Lokalna verzija (viewer.py) ostaje ista.
"""
import datetime as dt
import json
import shutil
import sys
import time
from pathlib import Path

ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]        # viewer.py čita sys.argv pri uvozu (--port), pa mu dajemo praznu listu

import chess_coach as cc      # noqa: E402
import explain as ex          # noqa: E402
import openings as op         # noqa: E402
import trener as tr           # noqa: E402
import viewer                 # noqa: E402

ROOT = cc.ROOT
WEB = ROOT / "web"
DOCS = ROOT / "docs"
DATA = DOCS / "data"
OUT = DOCS / "data.tmp"     # podaci se prave ovde, pa se tek na kraju zamene sa docs/data
MARK = "<!--STATIC-->"
TAGS = '<script src="vendor/chess.min.js"></script><script src="static_api.js"></script>'
# stockfish.wasm.js je fajl od kog static_api.js pravi worker; stockfish.js je rezerva bez WebAssembly-ja
VENDOR = ("chess.min.js", "stockfish.wasm.js", "stockfish.wasm", "stockfish.js")
EXPORTED = set()               # id-jevi partija koje imaju docs/data/game/<id>.json


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def cached_analysis(idx):
    """Analiza partije iz keša pregledača, ili None ako je nema (ili je bez važećih oznaka !/!!).
    Nikad ne pokreće Stockfish."""
    f = viewer.CACHE / f"{viewer.GAMES[idx]['raw']['uuid']}.json"
    if not f.exists():
        return None
    try:
        res = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:         # drugi proces baš sad upisuje ovaj fajl
        return None
    if res.get("special_v") != viewer.SPECIAL_V or "plies" not in res:
        return None
    return res


def gids(obj):
    """viewer.with_gid, ali gid ostaje samo za partije koje su stvarno izvezene. Na serveru se svaka partija
    analizira kad se otvori; ovde bi link na partiju bez fajla vodio u grešku, pa je gid tada None
    (trener.js tada ne nudi „Otvori partiju“)."""
    def walk(o):
        if isinstance(o, dict):
            if "gid" in o and o["gid"] not in EXPORTED:
                o["gid"] = None
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(viewer.with_gid(obj))
    return obj


def game_payload(idx, res):
    """Isto što vraća GET /api/game?id=<idx> u viewer.py (grana u do_GET), samo bez motora."""
    G = viewer.GAMES[idx]
    res = dict(res)
    res["summary"] = G["summary"]
    marks = viewer.scan_marks(G["raw"]["url"])  # da prikaz i brojač uvek kažu isto
    side = "w" if res["color"] == "white" else "b"
    for p in res["plies"]:
        if p["side"] == side and (p["move_no"], p["san"]) in marks and p["drop"] < 5:
            p["special"] = "brilliant"
    res["facts"] = [viewer.facts(p["fen"]) for p in res["plies"]]
    res["final"] = ex.final_analysis(res)
    res["spent"] = viewer.ply_spent(res)
    res["op"] = op.classify([p["san"] for p in res["plies"][:16]], res["color"])
    res["op_title"] = op.BY_ID[res["op"]]["title"]
    return res


def export_games(analyze):
    n = len(viewer.GAMES)
    if analyze:
        try:
            for idx in range(n):
                if cached_analysis(idx) is None:
                    print(f"  analiza partije {idx + 1}/{n} ...", flush=True)
                    viewer.analyze_game(idx)
        finally:
            if viewer.ENGINE is not None:
                viewer.ENGINE.quit()
                viewer.ENGINE = None
    done = 0
    for idx in range(n):
        res = cached_analysis(idx)
        viewer.GAMES[idx]["summary"]["cached"] = res is not None
        if res is None:
            continue
        dump(OUT / "game" / f"{idx}.json", game_payload(idx, res))
        EXPORTED.add(idx)
        done += 1
    dump(OUT / "games.json", [g["summary"] for g in viewer.GAMES])
    return done


def export_brilliant():
    for attempt in range(5):
        try:
            b = viewer.brilliant_total()
            break
        except ValueError:     # pregledač baš sad upisuje neki fajl u data/viewer/; sačekaj pa probaj opet
            if attempt == 4:
                raise
            time.sleep(1.5)
    b["scanning"] = False
    gids(b)                    # brojač ostaje isti, ali se partija bez fajla ne otvara
    dump(OUT / "brilliant.json", b)


def export_openings():
    dump(OUT / "openings.json", gids(tr.openings_overview()))
    for o in op.OPENINGS:
        d = gids(tr.opening_detail(o["id"]))
        d["book"] = {k: dict(c) for k, c in tr.bot_book(o["id"]).items()}
        d["line_sans"] = o["line"].split() if o["line"] else []
        dump(OUT / "opening" / f"{o['id']}.json", d)


def export_habits():
    dump(OUT / "habits.json", gids({"habits": tr.habits(), "trend": tr.motif_trend(),
                                     "focus": tr.focus(), "train": tr.train_stats()}))


def export_train():
    mo = tr.motifs()
    recent = {tr.gid(g["url"]) for g in tr.games()[-40:]}
    cards = []
    for key, g, i in tr.deck():
        g_id = tr.gid(g["url"])
        cards.append({"key": key, "motif": mo.get((g_id, i), "positional"), "recent": g_id in recent,
                      "end_time": g["end_time"], "i": i,
                      "card": gids(tr.card_payload(key, g, i, "new")),
                      "solution": tr.train_solution(key)})
    dump(OUT / "train.json", {"steps": tr.STEPS, "new_per_day": tr.NEW_PER_DAY,
                              "focus": (tr.focus() or {}).get("key"), "titles": ex.TITLES, "cards": cards})
    return len(cards)


def copy_site():
    """index.html, skripte, stilovi, ikonice i vendor/ (šah u pregledaču: chess.js i Stockfish WASM)."""
    html = (ROOT / "viewer.html").read_text(encoding="utf-8")
    if MARK not in html:
        sys.exit(f"GREŠKA: u viewer.html nema oznake {MARK}; statička verzija ne bi učitala static_api.js.")
    (DOCS / "index.html").write_text(html.replace(MARK, TAGS, 1), encoding="utf-8")
    (DOCS / "pieces.css").write_text(viewer.pieces_css(), encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    warn, fatal = [], []
    for src in (ROOT / "trener.js", ROOT / "trener.css", ROOT / "static_api.js",
                WEB / "manifest.webmanifest", WEB / "icon-180.png", WEB / "icon-512.png"):
        if src.exists():
            shutil.copy2(src, DOCS / src.name)
        else:
            (fatal if src.name == "static_api.js" else warn).append(f"nema fajla {src.relative_to(ROOT)}")
    vend = [f for f in sorted((WEB / "vendor").glob("*")) if f.is_file() and not f.name.startswith(".")] \
        if (WEB / "vendor").is_dir() else []
    if vend:
        (DOCS / "vendor").mkdir(exist_ok=True)
        for f in vend:
            shutil.copy2(f, DOCS / "vendor" / f.name)
    for need in VENDOR:
        if not (WEB / "vendor" / need).exists():
            fatal.append(f"nema fajla web/vendor/{need}")
    return warn, fatal


def main():
    analyze = "--analyze" in ARGS
    unknown = [a for a in ARGS if a != "--analyze"]
    if unknown:
        sys.exit(f"Nepoznata opcija: {' '.join(unknown)}\nUpotreba: python3 export_static.py [--analyze]")
    viewer.GAMES = viewer.load_games()
    DOCS.mkdir(exist_ok=True)
    if OUT.exists():           # ostatak prekinutog izvoza
        shutil.rmtree(OUT)
    OUT.mkdir()
    warn, fatal = copy_site()
    done = export_games(analyze)
    export_brilliant()
    export_openings()
    export_habits()
    n_cards = export_train()
    now = dt.datetime.now()
    # "stamp" je jedinstven za svaki izvoz: po njemu static_api.js vidi da su stigli novi podaci (id-jevi se pomeraju)
    dump(OUT / "meta.json", {"built": now.date().isoformat(), "stamp": now.strftime("%Y%m%d%H%M%S"),
                             "games": len(viewer.GAMES), "analyzed": done, "user": cc.USERNAME})
    # tek kad je sve uspelo, novi podaci zamenjuju stare (prekinut izvoz ne ostavlja polovičan docs/data)
    if DATA.exists():
        shutil.rmtree(DATA)
    OUT.rename(DATA)
    size = sum(f.stat().st_size for f in DOCS.rglob("*") if f.is_file())
    for w in warn:
        print(f"UPOZORENJE: {w}")
    print(f"Partija: {len(viewer.GAMES)}, sa punom analizom: {done}, pozicija za trening: {n_cards}")
    print(f"docs/ ukupno: {size / 1e6:.1f} MB ({sum(1 for f in DOCS.rglob('*') if f.is_file())} fajlova)")
    if done < len(viewer.GAMES) and not analyze:
        print(f"UPOZORENJE: sajt je delimičan. Bez analize je {len(viewer.GAMES) - done} partija: one se na sajtu "
              f"ne otvaraju i nemaju dugme „Otvori partiju“. Za sve: python3 export_static.py --analyze")
    if fatal:
        for w in fatal:
            print(f"GREŠKA: {w}")
        sys.exit("docs/ NIJE spreman za objavu: bez ovih fajlova sajt ne radi. Dodaj ih, pa pokreni izvoz ponovo.")


if __name__ == "__main__":
    main()
