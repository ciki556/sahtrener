"""Trening, navike, otvaranja i „Pitaj trenera“ za pregledač partija.

Sve se računa iz data/analyzed.json (analiza svih partija) i data/live_analyzed.json (partije koje je
pregledač sam analizirao u pozadini). Ovde nema Stockfish-a: motoru pristupa samo viewer.py.
"""
import datetime as dt
import glob
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
from collections import Counter, defaultdict
from pathlib import Path

import chess
import chess.pgn

import chess_coach as cc
import explain as ex
import openings as op

DATA = cc.DATA
LIVE_FILE = DATA / "live_analyzed.json"      # partije koje je pregledač analizirao sam (ne dira batches)
TRAIN_FILE = DATA / "training.json"          # stanje ponavljanja za svaku poziciju
DRAWS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}
STEPS = [1, 3, 7, 21, 60]                    # posle koliko dana se pozicija vraća
NEW_PER_DAY = 8                              # koliko novih pozicija dnevno
SESSION_GAP = 1800                           # pauza (s) posle koje počinje nova sesija igranja
FAST, SLOW = 5, 20                           # brz potez: ispod 5 s; spor: 20 s i više
TACTICAL = ["moved_into", "ignored_threat", "removed_guard", "left_hanging", "missed_capture",
            "missed_tactic", "allowed_mate", "missed_mate", "king_attack", "punished"]

_lock = threading.Lock()
_cache = {"sig": None, "games": None, "motifs": None}


def res3(r):
    return "W" if r == "win" else ("D" if r in DRAWS else "L")


def gid(url):
    return url.rsplit("/", 1)[-1]


def fen_key(fen):
    return " ".join(fen.split()[:4])


def _sig():
    out = []
    for p in (cc.ANALYZED_FILE, LIVE_FILE, cc.GAMES_FILE):
        out.append(p.stat().st_mtime if p.exists() else 0)
    return tuple(out)


def games():
    """Sve analizirane partije (najstarija prva), sa dodatim poljima: sans, op, spent."""
    with _lock:
        sig = _sig()
        if _cache["sig"] == sig and _cache["games"] is not None:
            return _cache["games"]
        analyzed = dict(cc.load(LIVE_FILE, {}))
        analyzed.update(cc.load(cc.ANALYZED_FILE, {}))
        raw = {g["url"]: g for g in cc.load(cc.GAMES_FILE, [])}
        out = []
        for url, g in analyzed.items():
            r = raw.get(url)
            if not r:
                continue
            pgn = chess.pgn.read_game(io.StringIO(r["pgn"]))
            b, sans = pgn.board(), []
            for mv in list(pgn.mainline_moves())[:16]:
                sans.append(b.san(mv))
                b.push(mv)
            g = dict(g)
            g["sans"] = sans
            g["opening"] = pgn.headers.get("ECOUrl", "").rsplit("/", 1)[-1].replace("-", " ")
            g["op"] = op.classify(sans, g["color"])
            g["uuid"] = r.get("uuid")
            cc.add_spent(g)
            out.append(g)
        out.sort(key=lambda g: g["end_time"] or 0)
        _cache.update(sig=sig, games=out, motifs=None)
        return out


def to_ply(m, k=0):
    """Potez iz analyzed.json u obliku koji očekuje explain.explain."""
    b = chess.Board(m["fen"])
    mv = b.parse_san(m["san"])
    best = b.parse_san(m["best"]) if m.get("best") else None
    return {"k": k, "fen": m["fen"], "san": m["san"], "uci": mv.uci(), "move_no": m["move_no"],
            "best_uci": best.uci() if best else None, "best_san": m.get("best"), "best_line": m.get("best_line", ""),
            "refutation": {"line": m.get("opp_punish", "")}, "cp_before": m["cp_before"], "cp_after": m["cp_after"],
            "drop": m["drop"], "win_before": m["win_before"], "win_after": m["win_after"], "clock": m.get("clock"),
            "best_check": m.get("best_gives_check"), "best_capture": m.get("best_is_capture")}


def explain_move(g, i):
    m = g["moves"][i]
    return ex.explain(to_ply(m, i), g["color"], g["op"])


def motifs():
    """(id partije, indeks poteza) -> ključ glavnog motiva, za sve greške i grube greške."""
    gs = games()
    with _lock:
        if _cache["motifs"] is not None:
            return _cache["motifs"]
    out = {}
    for g in gs:
        for i, m in enumerate(g["moves"]):
            if m["class"] in ("blunder", "mistake") and m.get("best") and m["best"] != m["san"]:
                try:
                    mo = explain_move(g, i)["motifs"]
                except Exception:
                    mo = []
                out[(gid(g["url"]), i)] = mo[0]["key"] if mo else "positional"
    with _lock:
        _cache["motifs"] = out
    return out


def ucis(fen, san, best):
    b = chess.Board(fen)
    return {"uci": b.parse_san(san).uci(), "best_uci": b.parse_san(best).uci()}


def game_ref(g):
    return {"url": g["url"], "opp": g["opp_name"], "opp_rating": g["opp_rating"], "color": g["color"],
            "date": dt.date.fromtimestamp(g["end_time"]).strftime("%d.%m.%Y."), "time_class": g["time_class"],
            "result": res3(g["result"])}


# ---------------------------------------------------------------- trening (ponavljanje sa razmakom)
def deck():
    """Pozicije za trening: tvoje grube greške (pad ≥20%) iz pozicija koje nisu već bile izgubljene."""
    out = []
    for g in games():
        for i, m in enumerate(g["moves"]):
            if m["class"] == "blunder" and m["win_before"] >= 25 and m.get("best") and m["best"] != m["san"]:
                out.append((f"{gid(g['url'])}:{i}", g, i))
    return out


def _train():
    return cc.load(TRAIN_FILE, {"cards": {}})


def _today():
    return dt.date.today().isoformat()


def train_stats(st=None, cards=None):
    st = st or _train()
    cards = cards if cards is not None else deck()
    today, mo = _today(), motifs()
    keys = {k for k, _, _ in cards}
    seen = {k: c for k, c in st["cards"].items() if k in keys}
    by = defaultdict(lambda: [0, 0])
    for k, g, i in cards:
        c = seen.get(k)
        if c:
            key = mo.get((gid(g["url"]), i), "positional")
            by[key][0] += c["ok"]
            by[key][1] += c["ok"] + c["fail"]
    return {"total": len(cards), "seen": len(seen), "learned": sum(c["step"] >= 3 for c in seen.values()),
            "due": sum(c["due"] <= today for c in seen.values()),
            "today": sum(c["last"] == today for c in seen.values()),
            "today_ok": sum(c["last"] == today and c["last_ok"] for c in seen.values()),
            "new_today": sum(c["first"] == today for c in seen.values()),
            "motifs": sorted(({"key": k, "title": ex.TITLES[k], "ok": v[0], "n": v[1]} for k, v in by.items() if v[1]),
                             key=lambda x: x["ok"] / x["n"])}


def card_payload(key, g, i, kind):
    m = g["moves"][i]
    return {"key": key, "kind": kind, "fen": m["fen"], "color": g["color"], "move_no": m["move_no"],
            "win_before": m["win_before"], "phase": ex.PHASE_SR[m["phase"]], "game": game_ref(g),
            "ply": (m["move_no"] - 1) * 2 + (0 if g["color"] == "white" else 1)}


def train_next(extra=False):
    cards = deck()
    st = _train()
    today = _today()
    by_key = {k: (g, i) for k, g, i in cards}
    due = sorted((c["due"], k) for k, c in st["cards"].items() if k in by_key and c["due"] <= today)
    stats = train_stats(st, cards)
    if due:
        k = due[0][1]
        return {"card": card_payload(k, *by_key[k], "due"), "stats": stats}
    if stats["new_today"] < NEW_PER_DAY or extra:
        foc = (focus() or {}).get("key")
        mo = motifs()
        fresh = [(k, g, i) for k, g, i in cards if k not in st["cards"]]
        recent = {gid(g["url"]) for g in games()[-40:]}
        fresh.sort(key=lambda c: (0 if (gid(c[1]["url"]) in recent and mo.get((gid(c[1]["url"]), c[2])) == foc) else 1,
                                  -(c[1]["end_time"] or 0), c[2]))
        if fresh:
            k, g, i = fresh[0]
            return {"card": card_payload(k, g, i, "new"), "stats": stats}
    nxt = min((c["due"] for k, c in st["cards"].items() if k in by_key), default=None)
    return {"card": None, "stats": stats, "next_due": nxt,
            "new_left": sum(1 for k in by_key if k not in st["cards"])}


def train_fen(key):
    g, i = {k: (g, i) for k, g, i in deck()}[key]
    return g["moves"][i]["fen"]


def train_solution(key):
    by_key = {k: (g, i) for k, g, i in deck()}
    g, i = by_key[key]
    m = g["moves"][i]
    e = explain_move(g, i)
    return {"san": m["san"], "best_san": m["best"], "drop": m["drop"], "win_before": m["win_before"],
            "win_after": m["win_after"], "spent": m.get("spent"), "clock": m.get("clock"),
            "uci": to_ply(m)["uci"], "best_uci": to_ply(m)["best_uci"],
            "motifs": e["motifs"], "general": e["general"], "best_seq": e["best_seq"], "ref_seq": e["ref_seq"],
            "context": e["context"]}


def train_record(key, ok):
    """Upiši rezultat pokušaja i zakaži sledeće ponavljanje. Vraća za koliko dana se pozicija vraća."""
    with _lock:
        st = _train()
        today = dt.date.today()
        c = st["cards"].get(key)
        if c and c["last"] == today.isoformat() and c.get("locked") == today.isoformat():
            return c["days"]                      # danas je već ocenjena; ponovni pokušaji se ne broje
        if c is None:
            c = {"step": 2 if ok else 0, "ok": 0, "fail": 0, "first": today.isoformat()}
        else:
            c["step"] = min(c["step"] + 1, len(STEPS) - 1) if ok else 0
        c["ok" if ok else "fail"] += 1
        c["days"] = STEPS[c["step"]]
        c["due"] = (today + dt.timedelta(days=c["days"])).isoformat()
        c["last"], c["last_ok"], c["locked"] = today.isoformat(), bool(ok), today.isoformat()
        st["cards"][key] = c
        cc.save(TRAIN_FILE, st)
        return c["days"]


# ---------------------------------------------------------------- motivi i fokus
def motif_counts(gs):
    mo = motifs()
    c = Counter()
    for g in gs:
        for i, m in enumerate(g["moves"]):
            k = mo.get((gid(g["url"]), i))
            if k:
                c[k] += 1
    return c


def motif_trend(window=10, n=6, pool=None):
    """Broj grešaka po motivu u poslednjih n prozora od po `window` partija (najstariji prvi)."""
    gs = pool if pool is not None else games()
    wins = []
    end = len(gs)
    while end > 0 and len(wins) < n:
        wins.append(gs[max(0, end - window):end])
        end -= window
    wins.reverse()
    rows = [motif_counts(w) for w in wins]
    total = sum(rows, Counter())
    keys = [k for k, _ in total.most_common(7)]
    return {"window": window,
            "labels": [dt.date.fromtimestamp(w[-1]["end_time"]).strftime("%d.%m.") for w in wins],
            "sizes": [len(w) for w in wins],
            "rows": [{"key": k, "title": ex.TITLES[k], "counts": [r[k] for r in rows]} for k in keys]}


def focus(pool=None, last=30):
    """Jedan fokus: taktički motiv koji te najviše košta u poslednjih `last` partija, sa ciljem za sledećih 10."""
    gs = (pool if pool is not None else games())[-last:]
    if not gs:
        return None
    c = motif_counts(gs)
    tact = [(c[k], k) for k in TACTICAL if c[k]]
    if not tact:
        return None
    n, key = max(tact)
    per10 = n / len(gs) * 10
    target = max(0, int(per10 * 2 / 3))
    mo = motifs()
    examples = []
    for g in reversed(gs):
        for i, m in enumerate(g["moves"]):
            if mo.get((gid(g["url"]), i)) == key and len(examples) < 3:
                examples.append({"game": game_ref(g), "move_no": m["move_no"], "san": m["san"], "best": m["best"],
                                 "fen": m["fen"], "drop": m["drop"], **ucis(m["fen"], m["san"], m["best"])})
    return {"key": key, "title": ex.TITLES[key], "rule": ex.RULES[key], "count": n, "games": len(gs),
            "per10": round(per10, 1), "target": target, "examples": examples}


# ---------------------------------------------------------------- navike
def sessions(raw):
    out, cur = [], []
    for g in raw:
        if cur and g["end_time"] - cur[-1]["end_time"] >= SESSION_GAP:
            out.append(cur)
            cur = []
        cur.append(g)
    if cur:
        out.append(cur)
    return out


def raw_result(g):
    me_white = g["white"]["username"].lower() == cc.USERNAME
    return res3((g["white"] if me_white else g["black"])["result"])


def pct(a, b):
    return round(100 * a / b) if b else 0


def pl(n, one, few, many):
    """Srpska množina: 1 partija, 2 partije, 5 partija."""
    t, h = n % 10, n % 100
    return f"{n} {one if t == 1 and h != 11 else few if 2 <= t <= 4 and not 12 <= h <= 14 else many}"


def speed(gs):
    """Greške na 100 poteza, posebno za brze i spore poteze."""
    f = [0, 0]
    s = [0, 0]
    allm = [0, 0]
    fast_bad = bad = 0
    for g in gs:
        if g["time_class"] not in ("rapid", "blitz"):
            continue
        for m in g["moves"]:
            sp = m.get("spent")
            if sp is None or m["move_no"] <= 6:
                continue
            isbad = m["class"] in ("blunder", "mistake")
            allm[0] += isbad
            allm[1] += 1
            if isbad:
                bad += 1
                fast_bad += sp < FAST
            if sp < FAST:
                f[0] += isbad
                f[1] += 1
            elif sp >= SLOW:
                s[0] += isbad
                s[1] += 1
    r = lambda x: round(100 * x[0] / x[1], 1) if x[1] else None
    return {"fast_rate": r(f), "slow_rate": r(s), "all_rate": r(allm), "fast_moves": f[1], "slow_moves": s[1],
            "bad": bad, "fast_bad": fast_bad, "fast_share": pct(fast_bad, bad)}


def habits(last=60, pool_urls=None):
    """Kartice sa navikama: brojka, objašnjenje i pravilo. `pool_urls` ograničava na jednu grupu partija."""
    raw_all = sorted(cc.load(cc.GAMES_FILE, []), key=lambda g: g.get("end_time", 0))
    an_all = games()
    if pool_urls is not None:
        urls = set(pool_urls)
        raw = [g for g in raw_all if g["url"] in urls]
        an = [g for g in an_all if g["url"] in urls]
    else:
        raw, an = raw_all[-last:], an_all[-last:]
    cards = []
    # 1) tempo
    by = defaultdict(lambda: [0, 0])
    for g in raw:
        by[g["time_class"]][0] += raw_result(g) == "W"
        by[g["time_class"]][1] += 1
    if by["rapid"][1] >= 5 and by["blitz"][1] >= 5:
        r, b = pct(*by["rapid"]), pct(*by["blitz"])
        cards.append({"id": "tempo", "title": "Rapid ili blic", "value": f"{r}% : {b}%",
                      "detail": f"U rapidu dobijaš {r}% partija (od {by['rapid'][1]}), u blicu {b}% (od {by['blitz'][1]}).",
                      "rule": "Dok učiš da proveravaš pretnje pre svakog poteza, igraj partije od 10 minuta ili duže. Blic nagrađuje naviku koju još nemaš."
                              if r > b + 4 else "Rezultat ti je sličan u oba tempa. Za učenje su ipak bolje duže partije: imaš vremena za proveru pre poteza.",
                      "tone": "bad" if r > b + 4 else "ok"})
    # 2) niz poraza
    aft = Counter()
    first = [0, 0]
    later = [0, 0]
    for s in sessions(raw):
        for i, g in enumerate(s):
            (first if i == 0 else later)[0] += raw_result(g) == "W"
            (first if i == 0 else later)[1] += 1
            if i:
                aft[(raw_result(s[i - 1]), raw_result(g))] += 1
    al = aft[("L", "L")] + aft[("L", "W")] + aft[("L", "D")]
    aw = aft[("W", "L")] + aft[("W", "W")] + aft[("W", "D")]
    if al >= 8:
        ll, wl = pct(aft[("L", "L")], al), pct(aft[("W", "L")], aw)
        cards.append({"id": "tilt", "title": "Posle poraza", "value": f"{ll}%",
                      "detail": f"Kad odmah posle poraza igraš novu partiju, izgubiš je u {ll}% slučajeva ({aft[('L', 'L')]} od {al}). Posle pobede gubiš sledeću u {wl}%.",
                      "rule": "Posle dva poraza zaredom stani. Napravi pauzu od bar 15 minuta ili reši nekoliko pozicija u Treningu."
                              if ll > wl + 5 else "Poraz ti ne kvari sledeću partiju više nego obično. Ipak, posle dva zaredom napravi pauzu.",
                      "tone": "bad" if ll > wl + 5 else "ok"})
    # 3) prva partija
    if first[1] >= 8 and later[1] >= 8:
        a, b = pct(*first), pct(*later)
        cards.append({"id": "first", "title": "Prva partija u sesiji", "value": f"{a}%",
                      "detail": f"Prvu partiju posle pauze dobijaš u {a}% slučajeva ({pl(first[1], 'partija', 'partije', 'partija')}), a kasnije u {b}%.",
                      "rule": "Pre prve partije reši tri pozicije u Treningu. To je zagrevanje od dva minuta."
                              if a < b - 4 else "Prva partija ti nije slabija od ostalih.",
                      "tone": "bad" if a < b - 4 else "ok"})
    # 4) predaje
    res = [g for g in an if g["result"] == "resigned" and g["moves"]]
    early = [g for g in res if g["moves"][-1]["win_after"] >= 30]
    losses = sum(1 for g in an if res3(g["result"]) == "L")
    if res:
        cards.append({"id": "resign", "title": "Predaje", "value": f"{len(res)} / {losses}",
                      "detail": f"Od {pl(losses, 'poraza', 'poraza', 'poraza')}, predaja je {len(res)}. U {len(early)} od njih si posle svog poslednjeg poteza po Stockfish-u imao bar 30% šanse.",
                      "rule": "Ne predaj dok nisi izgubio damu bez naknade ili dok mat nije neizbežan. Na tvom nivou protivnik često vrati grešku."
                              if len(early) >= 2 else "Predaješ uglavnom stvarno izgubljene pozicije. Ipak, igraj dok protivnik ne pokaže da zna da dobije.",
                      "tone": "bad" if len(early) >= 2 else "ok"})
    # 5) brzina
    sp = speed(an)
    if sp["fast_rate"] is not None and sp["slow_rate"] is not None and sp["bad"]:
        cards.append({"id": "speed", "title": "Brzi potezi", "value": f"{sp['fast_share']}%",
                      "detail": f"{sp['fast_bad']} od {sp['bad']} tvojih velikih grešaka odigrano je za manje od {FAST} sekundi. Na 100 brzih poteza praviš {str(sp['fast_rate']).replace('.', ',')} grešaka, a na 100 poteza o kojima razmišljaš {SLOW} s ili duže {str(sp['slow_rate']).replace('.', ',')}.",
                      "rule": "Kad grešiš i kad razmišljaš dugo, problem nije brzina nego šta gledaš: prvo šahovi, uzimanja i pretnje protivnika, pa tek onda tvoj plan."
                              if sp["slow_rate"] >= sp["fast_rate"] else "Pre svakog klika zastani tri sekunde: šta protivnik može da uzme posle ovog poteza?",
                      "tone": "bad" if sp["fast_share"] >= 35 else "ok"})
    # 6) dobijene pozicije
    bad = [m for g in an for m in g["moves"] if m["class"] in ("blunder", "mistake")]
    won = sum(m["win_before"] > 70 for m in bad)
    if bad:
        cards.append({"id": "winning", "title": "Greške dok dobijaš", "value": f"{pct(won, len(bad))}%",
                      "detail": f"{won} od {len(bad)} velikih grešaka napravio si dok si imao više od 70% šanse za pobedu.",
                      "rule": "Kad dobijaš, igraj sporije: prvo proveri protivnikove šahove i uzimanja, menjaj figure i ne jedi pešake dok tvoj kralj nije siguran.",
                      "tone": "bad" if pct(won, len(bad)) >= 30 else "ok"})
    return {"games": len(raw), "cards": cards, "speed": sp}


# ---------------------------------------------------------------- otvaranja
def after_opening(g, upto=12):
    """Tvoja šansa za pobedu (po Stockfish-u) posle tvog poteza broj `upto`, ili poslednjeg ako je partija kraća."""
    ms = [m for m in g["moves"] if m["move_no"] <= upto]
    return ms[-1]["win_after"] if ms else 50.0


def repeated(gs=None, upto=14, min_count=2):
    """Pozicije u otvaranju do kojih si došao više puta i svaki put odigrao isti loš potez."""
    gs = gs if gs is not None else games()
    pos = defaultdict(list)
    for g in gs:
        for m in g["moves"]:
            if m["move_no"] <= upto and m.get("best"):
                pos[fen_key(m["fen"])].append((g, m))
    out = []
    for fk, lst in pos.items():
        by = defaultdict(list)
        for g, m in lst:
            by[m["san"]].append((g, m))
        for san, ms in by.items():
            avg = sum(m["drop"] for _, m in ms) / len(ms)
            if len(ms) >= min_count and avg >= 5:
                best = Counter(m["best"] for _, m in ms).most_common(1)[0][0]
                if best == san:
                    continue
                g0, m0 = ms[-1]
                out.append({"fen": m0["fen"], "color": g0["color"], "move_no": m0["move_no"], "san": san, "best": best,
                            "best_line": m0["best_line"], "punish": m0["opp_punish"], "count": len(ms),
                            "reached": len(lst), "drop": round(avg, 1), "op": g0["op"],
                            "games": [game_ref(g) for g, _ in ms[-4:]], **ucis(m0["fen"], san, best)})
    out.sort(key=lambda x: (-x["count"] * x["drop"]))
    return out


def openings_overview():
    gs = games()
    by = defaultdict(list)
    for g in gs:
        by[g["op"]].append(g)
    out = []
    for o in op.OPENINGS:
        lst = by.get(o["id"], [])
        if not lst:
            continue
        w = sum(res3(g["result"]) == "W" for g in lst)
        d = sum(res3(g["result"]) == "D" for g in lst)
        out.append({"id": o["id"], "color": o["color"], "title": o["title"], "n": len(lst), "w": w, "d": d,
                    "l": len(lst) - w - d, "score": pct(w + d / 2, len(lst)),
                    "after": round(sum(after_opening(g) for g in lst) / len(lst)),
                    "recent": sum(1 for g in lst if g in gs[-60:]), "has_line": bool(o["line"])})
    # prioritet: gde gubiš najviše poena (broj partija × procenat izgubljenih poena), samo prava otvaranja
    pr = sorted((x for x in out if x["has_line"] and x["n"] >= 5), key=lambda x: -x["n"] * (100 - x["score"]))
    for x in out:
        x["priority"] = pr.index(x) + 1 if x in pr[:3] else None
    out.sort(key=lambda x: (x["color"] != "white", -x["n"]))
    return {"openings": out, "repeated": repeated(gs)[:10], "games": len(gs)}


def opening_detail(oid):
    o = op.BY_ID[oid]
    lst = [g for g in games() if g["op"] == oid]
    errs = defaultdict(list)
    for g in lst:
        for m in g["moves"]:
            if m["move_no"] <= 15 and m["drop"] >= 8 and m.get("best") and m["best"] != m["san"]:
                errs[(fen_key(m["fen"]), m["san"])].append((g, m))
    mistakes = []
    for (_, san), ms in errs.items():
        g0, m0 = ms[-1]
        mistakes.append({"fen": m0["fen"], "color": g0["color"], "move_no": m0["move_no"], "san": san, "best": m0["best"],
                         "best_line": m0["best_line"], "punish": m0["opp_punish"], "count": len(ms),
                         "drop": round(sum(m["drop"] for _, m in ms) / len(ms), 1), "game": game_ref(g0),
                         **ucis(m0["fen"], san, m0["best"])})
    mistakes.sort(key=lambda x: (-x["count"], -x["drop"]))
    # šta protivnici najčešće igraju u prvim potezima
    them = Counter()
    for g in lst:
        n = 6
        them[" ".join(g["sans"][:n])] += 1
    w = sum(res3(g["result"]) == "W" for g in lst)
    d = sum(res3(g["result"]) == "D" for g in lst)
    return {"id": oid, "color": o["color"], "title": o["title"], "them": o["them"], "plan": o["plan"], "watch": o["watch"],
            "line": op.line_seq(o) if o["line"] else [], "n": len(lst), "w": w, "d": d, "l": len(lst) - w - d,
            "after": round(sum(after_opening(g) for g in lst) / len(lst)) if lst else 50,
            "mistakes": mistakes[:8], "starts": [{"line": k, "n": v} for k, v in them.most_common(4)],
            "games": [dict(game_ref(g), opening=g["opening"], sans=g["sans"], first=first_moves(g["sans"]))
                      for g in reversed(lst[-12:])]}


def first_moves(sans, n=6):
    """Prvi potezi partije kao tekst: 1.e4 e5 2.Nf3 Nc6 ..."""
    out = []
    for i, san in enumerate(sans[:n]):
        out.append(f"{i // 2 + 1}.{san}" if i % 2 == 0 else san)
    return " ".join(out)


# ---------------------------------------------------------------- igra protiv bota u otvaranju
def bot_book(oid):
    """Pozicija -> koliko puta su protivnici odigrali koji potez (iz tvojih partija u ovom otvaranju)."""
    me = chess.WHITE if op.BY_ID[oid]["color"] == "white" else chess.BLACK
    book = defaultdict(Counter)
    for g in games():
        if g["op"] != oid:
            continue
        b = chess.Board()
        for san in g["sans"]:
            if b.turn != me:
                book[fen_key(b.fen())][san] += 1
            b.push_san(san)
    return book


def bot_book_move(oid, fen, pref=None, rnd=None):
    """Potez protivnika iz knjige: prvo iz izabrane partije (`pref`), pa iz svih partija ovog otvaranja,
    pa iz uzorne linije. Vraća (san, izvor, broj partija) ili None kad knjiga nema ovu poziciju."""
    import random
    rnd = rnd or random
    key = fen_key(fen)
    board = chess.Board(fen)
    legal = lambda san: _legal_san(board, san)
    if pref:
        b = chess.Board()
        for san in pref:
            if fen_key(b.fen()) == key:
                return (san, "game", 1) if legal(san) else None
            try:
                b.push_san(san)
            except ValueError:
                break
    c = bot_book(oid).get(key)
    if c:
        sans, w = zip(*c.items())
        san = rnd.choices(sans, weights=w)[0]
        if legal(san):
            return san, "book", c[san]
    o = op.BY_ID[oid]
    if o["line"]:
        b = chess.Board()
        for san in o["line"].split():
            if fen_key(b.fen()) == key:
                return (san, "line", 0) if legal(san) else None
            b.push_san(san)
    return None


def _legal_san(board, san):
    try:
        board.parse_san(san)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- Pitaj trenera (Claude Code, bez API ključa)
CHAT_MODEL = os.environ.get("TRENER_MODEL", "sonnet")
SYSTEM = (
    "Ti si šahovski trener igrača ciki_sigma (rejting oko 600 do 800 na chess.com). Odgovaraš na srpskom jeziku, "
    "latinicom, obraćaš mu se sa „ti“. Odgovor je kratak i konkretan: najviše osam rečenica, bez uvoda i bez "
    "ponavljanja pitanja. Objašnjavaš ideje rečima: šta potez napada, šta brani, šta preti u sledećem potezu i "
    "zašto drugi potez ne radi. Sve varijante i ocene uzimaš ISKLJUČIVO iz Stockfish podataka u poruci. Ne računaš "
    "sam duge varijante i ne pominješ poteze kojih nema u podacima. Ako podaci ne pokrivaju pitanje, reci to "
    "otvoreno i predloži da igrač isproba potez na tabli (klik na figuru pa na polje). Poteze piši algebarskom "
    "notacijom (Nf3, Bxe5), a figure zovi: kralj, dama, top, lovac, skakač, pešak. Procenti su šansa za pobedu "
    "igrača koji je na potezu, osim ako piše drugačije. Kad ima smisla, završi jednim pravilom koje važi i u "
    "drugim partijama. Ako se ocena u tabeli svih poteza razlikuje od ocene u kontekstu partije, veruj kontekstu: "
    "ta analiza je dublja. Piši običan tekst: bez naslova, tabela i zvezdica. "
    "PRAVILA TAČNOSTI. (1) Linije su numerisane: „2.Bb6“ je potez belog, „2...a4“ je potez crnog. Pre nego što "
    "napišeš ko igra koji potez, pročitaj to iz numeracije ili iz dela ŠTA KOJI POTEZ RADI. (2) Šta figura napada, "
    "šta uzima i šta ostaje nebranjeno uzimaš samo iz dela ŠTA KOJI POTEZ RADI; ne zaključuješ sam gledajući "
    "raspored. (3) Figura se pomera: posle poteza a7-a5 na a7 više nema pešaka. Kad pomeneš figuru na nekom polju, "
    "ona mora da stoji tamo u poziciji o kojoj govoriš. (4) Koliko materijala neko dobija kažeš samo ako piše u "
    "redu „Materijal na kraju linije“. (5) Ako nešto nije u podacima, reci da ne znaš; ne nagađaj."
)


def claude_bin():
    """Putanja do Claude Code programa: iz PATH-a, uobičajenih mesta ili iz Claude desktop aplikacije."""
    p = os.environ.get("TRENER_CLAUDE") or shutil.which("claude")
    if p:
        return p
    home = Path.home()
    for c in (home / ".local/bin/claude", home / ".claude/local/claude", Path("/usr/local/bin/claude"),
              Path("/opt/homebrew/bin/claude")):
        if c.exists():
            return str(c)
    pats = [str(home / "Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude"),
            str(home / "Library/Application Support/Claude/claude-code/*/claude"),
            str(home / "AppData/Roaming/Claude/claude-code/*/claude.exe"),
            str(home / "AppData/Roaming/Claude/claude-code/*/*/claude.exe")]
    found = [f for pat in pats for f in glob.glob(pat)]
    found.sort(key=lambda f: os.path.getmtime(f))
    return found[-1] if found else None


def ask_claude(prompt, timeout=120):
    """Pošalji pitanje Claude Code-u (koristi prijavu na Claude pretplatu, bez API ključa)."""
    exe = claude_bin()
    if not exe:
        return {"error": "missing"}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    cmd = [exe, "-p", "--output-format", "json", "--model", CHAT_MODEL, "--no-session-persistence",
           "--disable-slash-commands", "--strict-mcp-config", "--system-prompt", SYSTEM, "--tools", ""]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                               timeout=timeout, cwd=tmp, env=env)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except OSError as e:
        return {"error": "missing", "detail": str(e)}
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return {"error": "failed", "detail": (r.stderr or r.stdout or "")[:300]}
    text = str(j.get("result") or "")
    if j.get("is_error"):
        low = text.lower()
        if "not logged in" in low or "/login" in low or "authentication" in low:
            return {"error": "login"}
        if "limit" in low:
            return {"error": "limit", "detail": text[:300]}
        return {"error": "failed", "detail": text[:300]}
    return {"answer": text.strip()}


PIECE_SR = {"K": "kralj", "Q": "dama", "R": "top", "B": "lovac", "N": "skakač", "P": "pešak"}


def describe(fen):
    """Raspored figura rečima, da model ne mora da čita FEN."""
    b = chess.Board(fen)
    out = []
    for color, name in ((chess.WHITE, "Beli"), (chess.BLACK, "Crni")):
        parts = []
        for pt, sym in ((chess.KING, "K"), (chess.QUEEN, "Q"), (chess.ROOK, "R"), (chess.BISHOP, "B"),
                        (chess.KNIGHT, "N"), (chess.PAWN, "P")):
            sqs = sorted(chess.square_name(s) for s in b.pieces(pt, color))
            if sqs:
                parts.append(f"{PIECE_SR[sym]} {', '.join(sqs)}")
        out.append(f"{name}: {'; '.join(parts)}.")
    out.append(f"Na potezu je {'beli' if b.turn == chess.WHITE else 'crni'}." + (" Kralj je u šahu." if b.is_check() else ""))
    return "\n".join(out)


VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
NAME = {chess.KING: "kralj", chess.QUEEN: "dama", chess.ROOK: "top", chess.BISHOP: "lovac", chess.KNIGHT: "skakač",
        chess.PAWN: "pešak"}
ACC = {chess.KING: "kralja", chess.QUEEN: "damu", chess.ROOK: "topa", chess.BISHOP: "lovca", chess.KNIGHT: "skakača",
       chess.PAWN: "pešaka"}
SIDE = {chess.WHITE: "beli", chess.BLACK: "crni"}
SAN_RE = r"O-O-O|O-O|[KQRBN][a-h1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?"


def material(b):
    """Materijal belog minus materijal crnog, u pešacima."""
    return sum(VAL[p.piece_type] * (1 if p.color else -1) for p in b.piece_map().values())


def mat_text(diff):
    if diff == 0:
        return "jednak"
    return f"{'beli' if diff > 0 else 'crni'} ima {abs(diff)} više (pešak 1, skakač i lovac 3, top 5, dama 9)"


def num_line(board, moves):
    """Linija sa brojevima poteza: iz nje se vidi ko igra koji potez (2.Bb6 beli, 2...a4 crni)."""
    b, out = board.copy(stack=False), []
    for i, mv in enumerate(moves):
        if b.turn == chess.WHITE:
            out.append(f"{b.fullmove_number}.{b.san(mv)}")
        else:
            out.append((f"{b.fullmove_number}..." if i == 0 else "") + b.san(mv))
        b.push(mv)
    return " ".join(out)


def move_facts(b, mv):
    """Jedan potez rečima, izračunato na tabli: ko igra, šta uzima, šta figura posle toga napada i da li visi."""
    side, pc = b.turn, b.piece_at(mv.from_square)
    no = f"{b.fullmove_number}." if side == chess.WHITE else f"{b.fullmove_number}..."
    t = f"{no}{b.san(mv)}: {SIDE[side]} {NAME[pc.piece_type]} {chess.square_name(mv.from_square)} ide na {chess.square_name(mv.to_square)}"
    if b.is_castling(mv):
        t = f"{no}{b.san(mv)}: {SIDE[side]} rokira"
    if b.is_en_passant(mv):
        t += ", uzima pešaka u prolazu"
    elif b.is_capture(mv):
        t += f", uzima {ACC[b.piece_at(mv.to_square).piece_type]}"
    if mv.promotion:
        t += f", pešak postaje {NAME[mv.promotion]}"
    a = b.copy(stack=False)
    a.push(mv)
    if a.is_checkmate():
        return t + ". MAT.", a
    if a.is_check():
        t += ", ŠAH"
    to = mv.to_square
    hits = []
    for sq in a.attacks(to):
        q = a.piece_at(sq)
        if q and q.color != side and q.piece_type != chess.KING:
            hits.append(f"{ACC[q.piece_type]} {chess.square_name(sq)} ({'branjen' if a.is_attacked_by(not side, sq) else 'NEBRANJEN'})")
    t += (". Sa tog polja napada: " + ", ".join(hits) + "." if hits else ".")
    if a.is_attacked_by(not side, to):
        t += " Ta figura je sada napadnuta" + (" i branjena." if a.is_attacked_by(side, to) else " i NIJE branjena.")
    return t, a


def line_facts(board, moves, boards=None):
    """Cela linija, potez po potez, sa materijalom na kraju. `boards` skuplja sve pozicije (za proveru odgovora)."""
    b, out = board.copy(stack=False), []
    for mv in moves:
        t, b = move_facts(b, mv)
        out.append("  " + t)
        if boards is not None:
            boards.append(b)
    d = material(b) - material(board)
    if d == 0:
        out.append("  Materijal na kraju linije: isti kao sada.")
    else:
        out.append(f"  Materijal na kraju linije: {'beli' if d > 0 else 'crni'} je dobio {abs(d)} "
                   "(linija može da se završi usred razmene).")
    return out


def san_tokens(text):
    import re
    return [m.group(0) for m in re.finditer(r"(?<![A-Za-z0-9])(?:" + SAN_RE + r")(?![a-z0-9])", text or "")]


PIECE_WORD = {"kralj": chess.KING, "dam": chess.QUEEN, "top": chess.ROOK, "lovac": chess.BISHOP, "lovc": chess.BISHOP,
              "skakač": chess.KNIGHT, "pešak": chess.PAWN, "pešac": chess.PAWN}


def check_answer(text, boards):
    """Greške u odgovoru koje mogu da se provere na tabli: figura na polju gde je nema ni u jednoj poziciji
    iz podataka, i potez koji nije moguć ni u jednoj od tih pozicija."""
    import re
    probs = []
    stems = "|".join(PIECE_WORD)
    for m in re.finditer(rf"\b({stems})\w*\s+(?:na|sa)\s+([a-h][1-8](?:(?:\s*,\s*|\s+i\s+)[a-h][1-8])*)", text, re.I):
        pt = PIECE_WORD[m.group(1).lower()]
        for sq in re.findall(r"[a-h][1-8]", m.group(2)):
            s = chess.parse_square(sq)
            if not any((p := b.piece_at(s)) and p.piece_type == pt for b in boards):
                probs.append(f"Pominješ figuru „{NAME[pt]}“ na polju {sq}, a ona tamo ne stoji ni u jednoj poziciji iz podataka.")
    for tok in set(san_tokens(text)):
        if re.fullmatch(r"[a-h][1-8]", tok):      # može biti i samo ime polja
            continue
        ok = False
        for b in boards:
            try:
                b.parse_san(tok)
                ok = True
                break
            except ValueError:
                pass
        if not ok:
            probs.append(f"Potez {tok} nije moguć ni u jednoj poziciji iz podataka.")
    return list(dict.fromkeys(probs))


def build_prompt(question, fen, engine_lines, facts, ctx, history, detail=None):
    """Poruka za model: pozicija, Stockfish podaci, kontekst partije, prethodna pitanja i novo pitanje."""
    p = ["POZICIJA", describe(fen), f"Materijal sada: {mat_text(material(chess.Board(fen)))}.", f"FEN: {fen}", ""]
    if ctx:
        p.append("KONTEKST")
        for k, label in (("who", "Igrač"), ("game", "Partija"), ("played", "U partiji je ovde odigrano"),
                         ("best", "Stockfish je predlagao"), ("change", "Promena šanse igrača"),
                         ("refutation", "Najbolji odgovor protivnika na odigrani potez"),
                         ("motif", "Automatsko objašnjenje"), ("time", "Vreme"), ("note", "Napomena")):
            if ctx.get(k):
                p.append(f"{label}: {ctx[k]}")
        p.append("")
    p.append("STOCKFISH: SVI DOZVOLJENI POTEZI U OVOJ POZICIJI (šansa igrača na potezu posle tog poteza, pa nastavak)")
    for l in engine_lines:
        p.append(f"{l['san']}: {l['win']}% ({l['eval']}) nastavak: {l['line']}")
    p.append("")
    if facts:
        p.append("ŠTA VISI")
        p.append("Figure igrača na potezu koje protivnik može da uzme sa dobitkom: "
                 + ("; ".join(x["text"] for x in facts["threats_to_me"]) or "nijedna") + ".")
        p.append("Protivnikove figure koje mogu da se uzmu sa dobitkom: "
                 + ("; ".join(x["text"] for x in facts["hanging_for_him"]) or "nijedna") + ".")
        p.append("")
    if detail:
        p.append("ŠTA KOJI POTEZ RADI (izračunato na tabli, ovo je pouzdano; koristi ovo umesto sopstvene procene)")
        p.extend(detail)
        p.append("")
    if history:
        p.append("RANIJE U RAZGOVORU")
        for h in history[-6:]:
            p.append(("Igrač: " if h.get("role") == "user" else "Trener: ") + str(h.get("text", ""))[:1200])
        p.append("")
    p.append("PITANJE IGRAČA")
    p.append(question.strip()[:1500])
    return "\n".join(p)
