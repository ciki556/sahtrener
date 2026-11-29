"""Chess coach: fetch chess.com games and analyze them with Stockfish.

Usage:
    python chess_coach.py fetch            # download all games -> data/games.json
    python chess_coach.py analyze [N]      # analyze the N oldest not-yet-analyzed games (default 10)
    python chess_coach.py analyze N recent # analyze the N newest games instead (first big report)
    python chess_coach.py status           # how many new games are waiting for analysis
"""
import io
import json
import math
import re
import sys
import time
import urllib.request
from pathlib import Path

import chess
import chess.engine
import chess.pgn

USERNAME = "ciki_sigma"
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ENGINE_PATH = Path("/opt/homebrew/bin/stockfish")
UA = {"User-Agent": "personal-chess-coach-script/1.0"}
TIME_PER_POS = 0.25  # seconds of Stockfish per position

DATA.mkdir(exist_ok=True)
GAMES_FILE = DATA / "games.json"
ANALYZED_FILE = DATA / "analyzed.json"  # url -> analysis


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def fetch():
    archives = get_json(f"https://api.chess.com/pub/player/{USERNAME}/games/archives")["archives"]
    games = {g["url"]: g for g in load(GAMES_FILE, [])}
    # old months never change; always re-fetch the last two
    have_months = {re.search(r"/(\d{4}/\d{2})$", a).group(1) for a in archives}
    fetched_months = set(load(DATA / "months.json", []))
    for a in archives:
        m = re.search(r"/(\d{4}/\d{2})$", a).group(1)
        if m in fetched_months and a not in archives[-2:]:
            continue
        for g in get_json(a).get("games", []):
            if g.get("rules") == "chess" and g.get("pgn"):
                games[g["url"]] = g
        fetched_months.add(m)
        time.sleep(0.3)
    lst = sorted(games.values(), key=lambda g: g.get("end_time", 0))
    save(GAMES_FILE, lst)
    save(DATA / "months.json", sorted(fetched_months & have_months))
    print(f"{len(lst)} games stored")
    return lst


def win_pct(cp):
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def score_cp(score, pov):
    s = score.pov(pov)
    if s.is_mate():
        m = s.mate()
        return 10000 - abs(m) * 10 if m > 0 else -10000 + abs(m) * 10
    return s.score()


PIECE_VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def material(board, color):
    return sum(PIECE_VAL[p.piece_type] for p in board.piece_map().values() if p.color == color)


def phase(board, move_no):
    total = material(board, chess.WHITE) + material(board, chess.BLACK)
    if move_no <= 12:
        return "opening"
    if total <= 26:
        return "endgame"
    return "middlegame"


def parse_clock(comment):
    m = re.search(r"\[%clk (\d+):(\d+):(\d+(?:\.\d+)?)\]", comment or "")
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def tc_parts(tc):
    """(početno vreme, dodatak po potezu) u sekundama iz chess.com time_control; (None, 0) za dopisne partije."""
    tc = str(tc or "")
    if "/" in tc or not tc:
        return None, 0
    base, _, inc = tc.partition("+")
    try:
        return int(base), int(inc or 0)
    except ValueError:
        return None, 0


def add_spent(g):
    """Dodaj svakom tvom potezu `spent`: koliko sekundi si potrošio na njega (iz sata u PGN-u)."""
    prev, inc = tc_parts(g.get("time_control"))
    for m in g["moves"]:
        c = m.get("clock")
        m["spent"] = round(max(0.0, prev - c + inc), 1) if c is not None and prev is not None else None
        if c is not None:
            prev = c
    return g


def san_line(board, pv, n=6):
    b = board.copy()
    out = []
    for mv in pv[:n]:
        out.append(b.san(mv))
        b.push(mv)
    return " ".join(out)


def analyze_game(engine, g):
    pgn = chess.pgn.read_game(io.StringIO(g["pgn"]))
    me_white = g["white"]["username"].lower() == USERNAME
    me = chess.WHITE if me_white else chess.BLACK
    mine, opp = (g["white"], g["black"]) if me_white else (g["black"], g["white"])
    board = pgn.board()
    limit = chess.engine.Limit(time=TIME_PER_POS)

    info = engine.analyse(board, limit)
    moves = []
    node = pgn
    while node.variations:
        nxt = node.variations[0]
        mv = nxt.move
        mover = board.turn
        move_no = board.fullmove_number
        best_pv = info.get("pv", [])
        before_cp = score_cp(info["score"], mover)
        san = board.san(mv)
        best_san = board.san(best_pv[0]) if best_pv else None
        best_line = san_line(board, best_pv)
        fen_before = board.fen()
        ph = phase(board, move_no)
        mat_diff = material(board, mover) - material(board, not mover)
        is_capture = board.is_capture(mv)
        best_is_capture = bool(best_pv) and board.is_capture(best_pv[0])
        best_gives_check = bool(best_pv) and board.gives_check(best_pv[0])
        board.push(mv)
        clock = parse_clock(nxt.comment)
        if board.is_game_over():
            outcome = board.outcome()
            if outcome.winner is None:
                after_cp = 0
            else:
                after_cp = 10000 if outcome.winner == mover else -10000
            info = {"score": None, "pv": []}
        else:
            info = engine.analyse(board, limit)
            after_cp = score_cp(info["score"], mover)
        opp_pv = info.get("pv", [])
        opp_reply = san_line(board, opp_pv, 4) if opp_pv else ""
        opp_reply_capture = bool(opp_pv) and board.is_capture(opp_pv[0])
        if mover == me:
            drop = win_pct(before_cp) - win_pct(after_cp)
            cls = None
            if drop >= 20:
                cls = "blunder"
            elif drop >= 10:
                cls = "mistake"
            elif drop >= 5:
                cls = "inaccuracy"
            moves.append({
                "ply": len(moves), "move_no": move_no, "san": san, "best": best_san,
                "best_line": best_line, "opp_punish": opp_reply,
                "opp_punish_is_capture": opp_reply_capture,
                "best_is_capture": best_is_capture, "best_gives_check": best_gives_check,
                "played_capture": is_capture,
                "cp_before": before_cp, "cp_after": after_cp,
                "win_before": round(win_pct(before_cp), 1), "win_after": round(win_pct(after_cp), 1),
                "drop": round(drop, 1), "class": cls, "phase": ph, "clock": clock,
                "material_diff": mat_diff, "fen": fen_before,
            })
        node = nxt

    hdr = pgn.headers
    my_moves = [m for m in moves]
    acc_vals = [max(0, 103.1668 * math.exp(-0.04354 * max(0, m["drop"])) - 3.1669) for m in my_moves]
    return add_spent({
        "url": g["url"], "end_time": g.get("end_time"), "time_class": g.get("time_class"),
        "time_control": g.get("time_control"), "color": "white" if me_white else "black",
        "my_rating": mine.get("rating"), "opp_rating": opp.get("rating"), "opp_name": opp.get("username"),
        "result": mine.get("result"), "opp_result": opp.get("result"),
        "opening": (hdr.get("ECOUrl", "").rsplit("/", 1)[-1]).replace("-", " "),
        "eco": hdr.get("ECO"), "termination": hdr.get("Termination"),
        "n_moves": len(my_moves),
        "accuracy": round(sum(acc_vals) / len(acc_vals), 1) if acc_vals else None,
        "counts": {c: sum(1 for m in my_moves if m["class"] == c) for c in ("blunder", "mistake", "inaccuracy")},
        "moves": my_moves,
    })


def pending(games, analyzed):
    """Games newer than the newest analyzed game (old history is not counted as 'new')."""
    last = max((a["end_time"] or 0 for a in analyzed.values()), default=0)
    return [g for g in games if g["url"] not in analyzed and g.get("end_time", 0) > last]


def analyze(n, recent=False):
    games = load(GAMES_FILE, [])
    analyzed = load(ANALYZED_FILE, {})
    todo = pending(games, analyzed)
    todo = todo[-n:] if recent else todo[:n]  # default oldest first; "recent" = newest n games
    if not todo:
        print("nothing new")
        return
    live = load(DATA / "live_analyzed.json", {})  # partije koje je pregledač već analizirao u pozadini
    with chess.engine.SimpleEngine.popen_uci(str(ENGINE_PATH)) as engine:
        engine.configure({"Threads": 4, "Hash": 256})
        for i, g in enumerate(todo, 1):
            t = time.time()
            res = live.get(g["url"]) or analyze_game(engine, g)
            analyzed[g["url"]] = res
            save(ANALYZED_FILE, analyzed)
            print(f"[{i}/{len(todo)}] {res['time_class']} {res['color']} vs {res['opp_name']} "
                  f"{res['result']} acc={res['accuracy']} {res['counts']} ({time.time()-t:.0f}s)")
    batch = [g["url"] for g in todo]
    batches = load(DATA / "batches.json", [])
    batches.append({"created": int(time.time()), "games": batch})
    save(DATA / "batches.json", batches)


def batch_metrics(games):
    bad = [m for g in games for m in g["moves"] if m["class"] in ("blunder", "mistake")]
    early_q = sum(1 for g in games for m in g["moves"] if m["move_no"] <= 10 and m["san"].startswith("Q"))
    clk20 = [m["clock"] for g in games if g["time_class"] == "rapid" for m in g["moves"]
             if m["move_no"] == 20 and m["clock"] is not None]
    return {
        "games": len(games),
        "wins": sum(g["result"] == "win" for g in games),
        "avg_accuracy": round(sum(g["accuracy"] for g in games) / len(games), 1),
        "blunders": sum(g["counts"]["blunder"] for g in games),
        "mistakes": sum(g["counts"]["mistake"] for g in games),
        "bad_when_winning_gt70": sum(m["win_before"] > 70 for m in bad),
        "bad_where_opp_can_capture": sum(m["opp_punish_is_capture"] for m in bad),
        "bad_queen_moves": sum(m["san"].startswith("Q") for m in bad),
        "queen_moves_before_move_10": early_q,
        "avg_clock_at_move_20_rapid_s": round(sum(clk20) / len(clk20)) if clk20 else None,
        "time_losses": sum(g["result"] == "timeout" for g in games),
        "phase": {p: sum(m["phase"] == p for m in bad) for p in ("opening", "middlegame", "endgame")},
    }


def dump(batch_idx):
    """Print everything needed to write a report for one batch (default: latest) + previous batch metrics."""
    analyzed = load(ANALYZED_FILE, {})
    batches = load(DATA / "batches.json", [])
    b = batches[batch_idx]
    idx = batch_idx % len(batches)
    games = sorted((analyzed[u] for u in b["games"]), key=lambda g: g["end_time"])
    print(f"BATCH index={idx}")
    print("METRICS", json.dumps(batch_metrics(games)))
    if idx > 0:
        prev = [analyzed[u] for u in batches[idx - 1]["games"]]
        print("PREVIOUS BATCH METRICS", json.dumps(batch_metrics(prev)))
    import trener as tr  # ovde, da chess_coach ostane upotrebljiv i bez trener.py
    allg = tr.games()
    urls = set(b["games"])
    pool = [g for g in allg if g["url"] in urls]
    mo = tr.motifs()
    titles = tr.ex.TITLES
    print("MOTIFS (big errors by motif)", json.dumps({titles[k]: n for k, n in tr.motif_counts(pool).most_common()}, ensure_ascii=False))
    if idx > 0:
        prev_urls = set(batches[idx - 1]["games"])
        print("PREVIOUS BATCH MOTIFS", json.dumps({titles[k]: n for k, n in tr.motif_counts([g for g in allg if g["url"] in prev_urls]).most_common()}, ensure_ascii=False))
    f = tr.focus(pool, last=len(pool))
    if f:
        print(f"FOCUS CANDIDATE {f['title']}: {f['count']} in {f['games']} games = {f['per10']} per 10 games; target for next 10: at most {f['target']}")
    print("TIME", json.dumps(tr.speed(pool)))
    print("HABITS")
    for c in tr.habits(pool_urls=urls)["cards"]:
        print(f"  {c['title']}: {c['value']} | {c['detail']}")
    rp = tr.repeated(pool)[:6]
    if rp:
        print("REPEATED OPENING ERRORS")
        for r in rp:
            print(f"  move {r['move_no']} {r['color']}: played {r['san']} {r['count']}x (avg -{r['drop']}%), best {r['best']} | fen {r['fen']}")
    for i, g in enumerate(games, 1):
        print(f"=== G{i} {g['time_class']} {g['color']} {g['my_rating']} vs {g['opp_rating']} {g['opp_name']} "
              f"res={g['result']}/{g['opp_result']} acc={g['accuracy']} {g['opening']} moves={g['n_moves']}")
        add_spent(g)
        for j, m in enumerate(g["moves"]):
            if m["class"] in ("blunder", "mistake"):
                motif = titles.get(mo.get((tr.gid(g["url"]), j)), "-")
                print(f"  {m['move_no']:>2} {m['class'][:4]} {m['phase'][:3]} played {m['san']:7} best {m['best'] or '-':7} "
                      f"win {m['win_before']}->{m['win_after']} clk {m['clock']} spent {m['spent']} mat {m['material_diff']:+} "
                      f"| motif: {motif} | best: {m['best_line']} | opp: {m['opp_punish']} | fen {m['fen']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "fetch":
        fetch()
    elif cmd == "analyze":
        analyze(int(sys.argv[2]) if len(sys.argv) > 2 else 10, "recent" in sys.argv[3:])
    elif cmd == "status":
        games = fetch()
        print(f"{len(pending(games, load(ANALYZED_FILE, {})))} games not analyzed yet")
    elif cmd == "dump":
        dump(int(sys.argv[2]) if len(sys.argv) > 2 else -1)
