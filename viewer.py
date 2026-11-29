"""Lokalni pregledač partija sa Stockfish-om: korak po korak kroz tvoje partije.

Pokretanje:  python viewer.py      (zatim otvori http://localhost:8765)
             python viewer.py --finalna   (otvara odmah Finalnu analizu: samo potezi gde si imao bolju opciju)
Sve radi samo na tvom računaru: Stockfish iz stockfish/ i partije iz data/games.json.
"""
import io
import json
import math
import random
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import chess
import chess.engine
import chess.pgn

import chess_coach as cc
import explain as ex
import openings as op
import publish as pub
import trener as tr
from explain import hanging

PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
ROOT = cc.ROOT
CACHE = cc.DATA / "viewer"
CACHE.mkdir(exist_ok=True)
TIME_PER_POS = 0.3
NAMES = {chess.PAWN: "pešak", chess.KNIGHT: "skakač", chess.BISHOP: "lovac",
         chess.ROOK: "top", chess.QUEEN: "dama", chess.KING: "kralj"}
VAL = cc.PIECE_VAL

ENGINE = None
ENGINE_LOCK = threading.Lock()
GAMES = []  # newest first, each: dict with id, raw game, summary


def engine():
    global ENGINE
    if ENGINE is None:
        ENGINE = chess.engine.SimpleEngine.popen_uci(str(cc.ENGINE_PATH))
        ENGINE.configure({"Threads": 4, "Hash": 256})
    return ENGINE


def load_games():
    raw = cc.load(cc.GAMES_FILE, [])
    raw.sort(key=lambda g: g.get("end_time", 0), reverse=True)
    out = []
    for i, g in enumerate(raw):
        me_white = g["white"]["username"].lower() == cc.USERNAME
        mine, opp = (g["white"], g["black"]) if me_white else (g["black"], g["white"])
        hdr = chess.pgn.read_headers(io.StringIO(g["pgn"]))
        opening = (hdr.get("ECOUrl", "").rsplit("/", 1)[-1]).replace("-", " ")
        r = mine.get("result")
        res = "win" if r == "win" else ("draw" if r in {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"} else "loss")
        out.append({"id": i, "raw": g, "color": "white" if me_white else "black",
                    "summary": {"id": i, "end_time": g.get("end_time"), "color": "white" if me_white else "black",
                                "opp": opp.get("username"), "opp_rating": opp.get("rating"),
                                "my_rating": mine.get("rating"), "result": res,
                                "time_class": g.get("time_class"), "opening": opening,
                                "time_control": g.get("time_control"),
                                "cached": (CACHE / f"{g['uuid']}.json").exists()}})
    return out


def refresh_games():
    """Povuci nove partije sa chess.com, upisi ih u data/games.json i ponovo ucitaj listu."""
    global GAMES
    before = len(GAMES)
    cc.fetch()
    GAMES = load_games()
    start_background()
    return {"total": len(GAMES), "new": len(GAMES) - before}


def pov_cp(info, color):
    return cc.score_cp(info["score"], color)


def san_pv(board, pv, n=6):
    return cc.san_line(board, pv, n)


def facts(fen):
    """Kontrolna lista za igrača na potezu: šta meni preti, šta njemu visi, šahovi i uzimanja."""
    b = chess.Board(fen)
    me = b.turn
    threats = hanging(b, me)
    targets = hanging(b, not me)
    checks, caps = [], []
    for mv in b.legal_moves:
        san = b.san(mv)
        if b.gives_check(mv):
            checks.append(san)
        elif b.is_capture(mv):
            caps.append(san)
    return {"turn": "w" if me == chess.WHITE else "b", "in_check": b.is_check(),
            "threats_to_me": threats, "hanging_for_him": targets,
            "checks": checks[:10], "captures": caps[:10], "legal": b.legal_moves.count()}


def pieces_css():
    """CSS sa figurama (SVG iz python-chess) kao data-URI pozadine: .p-wK, .p-bQ ..."""
    from urllib.parse import quote
    import chess.svg
    css = []
    for sym, g in chess.svg.PIECES.items():
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">{g}</svg>'
        css.append(f".p-{'w' if sym.isupper() else 'b'}{sym.upper()}{{background-image:url(\"data:image/svg+xml,{quote(svg)}\")}}")
    return "\n".join(css)


def classify(drop, played_is_best):
    if played_is_best:
        return "best"
    if drop < 2:
        return "excellent"
    if drop < 5:
        return "good"
    if drop < 10:
        return "inaccuracy"
    if drop < 20:
        return "mistake"
    return "blunder"


SEE_VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
SPECIAL_V = 1          # verzija oznaka great/brilliant u kešu; povećaj kad promeniš pravila
GREAT_GAP = 20         # potez je "sjajan" kad je drugi najbolji potez bar ovoliko % lošiji
BRILLIANT_SAC = 2      # najmanja žrtva (u pešacima) da bi potez bio "briljantan"


def see(board, sq):
    """Koliko materijala strana na potezu dobija nizom uzimanja na polju sq (0 ako joj se ne isplati)."""
    b = board.copy(stack=False)
    target = b.piece_at(sq)
    if target is None:
        return 0
    gains, val = [], SEE_VAL[target.piece_type]
    while True:
        att = b.attackers(b.turn, sq)
        if not att:
            break
        a = min(att, key=lambda s: SEE_VAL[b.piece_type_at(s)])
        piece = b.remove_piece_at(a)
        b.set_piece_at(sq, piece)
        if piece.piece_type == chess.KING and b.attackers(not b.turn, sq):
            break  # kralj ne sme da uzme branjeno polje
        gains.append(val)
        val = SEE_VAL[piece.piece_type]
        b.turn = not b.turn
    res = 0
    for gn in reversed(gains):
        res = max(0, gn - res)
    return res


def sacrifice(board, mv, reply):
    """Koliko materijala igrač daje ovim potezom (0 ako nije žrtva). `reply` je najbolji odgovor protivnika."""
    me = board.turn
    piece = board.piece_at(mv.from_square)
    taken = 0
    if board.is_en_passant(mv):
        taken = 1
    elif board.is_capture(mv):
        taken = SEE_VAL[board.piece_type_at(mv.to_square)]
    b = board.copy(stack=False)
    b.push(mv)
    if b.is_game_over():
        return 0
    best = 0
    # 1) figura koja je odigrala ostaje da se uzme
    if piece.piece_type not in (chess.PAWN, chess.KING):
        best = see(b, mv.to_square) - taken
    # 2) ostavio je drugu figuru da visi, a protivnik je stvarno uzima u najboljoj varijanti
    if reply is not None and b.is_capture(reply) and reply.to_square != mv.to_square:
        p = b.piece_at(reply.to_square)
        if p and p.color == me and p.piece_type not in (chess.PAWN, chess.KING):
            before = see(_flip(board), reply.to_square)  # da li je visila i pre poteza
            best = max(best, see(b, reply.to_square) - taken - before)
    return max(0, best)


def _flip(board):
    b = board.copy(stack=False)
    b.turn = not b.turn
    return b


def special_class(board, mv, lines, win_after, prev_move=None):
    """'brilliant', 'great' ili None. `lines` su multipv rezultati (bar 2) za poziciju pre poteza."""
    me = board.turn
    if board.legal_moves.count() < 2 or not lines:
        return None
    wins = [(l["pv"][0], cc.win_pct(pov_cp(l, me))) for l in lines if l.get("pv")]
    if not wins:
        return None
    played = next((w for m, w in wins if m == mv), None)
    alt = max((w for m, w in wins if m != mv), default=None)
    if played is None:
        played = win_after
    if wins[0][1] - played >= 2:  # nije (skoro) najbolji potez
        return None
    reply = None
    line = next((l for l in lines if l.get("pv") and l["pv"][0] == mv), None)
    if line and len(line["pv"]) > 1:
        reply = line["pv"][1]
    sac = sacrifice(board, mv, reply)
    if sac >= BRILLIANT_SAC and win_after >= 50 and (alt is None or alt < 90):
        return "brilliant"
    if alt is None or played - alt < GREAT_GAP or wins[0][0] != mv:
        return None
    # ne računaj očigledne poteze: bežanje kraljem iz šaha, sklanjanje napadnute figure,
    # povratno uzimanje i uzimanje figure koja visi
    if board.is_check() and board.piece_type_at(mv.from_square) == chess.KING:
        return None
    if see(_flip(board), mv.from_square) >= 2:
        return None
    if prev_move is not None and board.is_capture(mv) and mv.to_square == prev_move.to_square:
        return None
    if board.is_capture(mv) and not board.is_en_passant(mv):
        c = board.copy(stack=False)
        if see(c, mv.to_square) >= 2:
            return None
    return "great"


def annotate_special(res):
    """Dodaj oznake 'special' (great/brilliant) svakom potezu; radi i za stare keširane partije."""
    if res.get("special_v") == SPECIAL_V:
        return False
    eng = engine()
    limit = chess.engine.Limit(time=TIME_PER_POS)
    prev = None
    with ENGINE_LOCK:
        for p in res["plies"]:
            b = chess.Board(p["fen"])
            mv = chess.Move.from_uci(p["uci"])
            p["special"] = None
            if p["drop"] < 2 and b.legal_moves.count() >= 2:
                lines = eng.analyse(b, limit, multipv=2)
                if isinstance(lines, dict):
                    lines = [lines]
                p["special"] = special_class(b, mv, lines, cc.win_pct(p["cp_after"]), prev)
            prev = mv
    res["special_v"] = SPECIAL_V
    return True


def analyze_game(idx):
    g = GAMES[idx]["raw"]
    cache_file = CACHE / f"{g['uuid']}.json"
    if cache_file.exists():
        res = json.loads(cache_file.read_text(encoding="utf-8"))
        if annotate_special(res):
            cache_file.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        return res
    pgn = chess.pgn.read_game(io.StringIO(g["pgn"]))
    board = pgn.board()
    nodes = []
    node = pgn
    while node.variations:
        node = node.variations[0]
        nodes.append(node)
    eng = engine()
    limit = chess.engine.Limit(time=TIME_PER_POS)
    plies = []
    with ENGINE_LOCK:
        info = eng.analyse(board, limit)
        for k, nd in enumerate(nodes):
            mv = nd.move
            mover = board.turn
            best_pv = info.get("pv", [])
            before_cp = pov_cp(info, mover)
            best_uci = best_pv[0].uci() if best_pv else None
            best_san = board.san(best_pv[0]) if best_pv else None
            best_line = san_pv(board, best_pv)
            fen_before = board.fen()
            san = board.san(mv)
            played_capture = board.is_capture(mv)
            best_capture = bool(best_pv) and board.is_capture(best_pv[0])
            best_check = bool(best_pv) and board.gives_check(best_pv[0])
            move_no = board.fullmove_number
            board.push(mv)
            if board.is_game_over():
                o = board.outcome()
                after_cp = 0 if o.winner is None else (10000 if o.winner == mover else -10000)
                info = {"score": None, "pv": []}
            else:
                info = eng.analyse(board, limit)
                after_cp = pov_cp(info, mover)
            opp_pv = info.get("pv", [])
            refut = None
            if opp_pv:
                b2 = board.copy()
                cap = None
                if b2.is_capture(opp_pv[0]):
                    if b2.is_en_passant(opp_pv[0]):
                        cap = "pešak"
                    else:
                        cap = NAMES[b2.piece_type_at(opp_pv[0].to_square)] + " na " + chess.square_name(opp_pv[0].to_square)
                refut = {"line": san_pv(board, opp_pv, 4), "capture": cap, "check": b2.gives_check(opp_pv[0])}
            drop = cc.win_pct(before_cp) - cc.win_pct(after_cp)
            played_best = best_uci == mv.uci()
            plies.append({
                "k": k, "move_no": move_no, "side": "w" if mover == chess.WHITE else "b",
                "fen": fen_before, "san": san, "uci": mv.uci(), "best_uci": best_uci, "best_san": best_san,
                "best_line": best_line, "best_capture": best_capture, "best_check": best_check,
                "played_capture": played_capture,
                "win_before": round(cc.win_pct(before_cp), 1), "win_after": round(cc.win_pct(after_cp), 1),
                "cp_before": before_cp, "cp_after": after_cp,
                "drop": round(max(0, drop), 1), "cls": classify(drop, played_best),
                "refutation": refut, "hangs_after": hanging(board, mover),
                "clock": cc.parse_clock(nd.comment),
            })
    final_fen = board.fen()
    res = {"color": GAMES[idx]["color"], "final_fen": final_fen, "plies": plies,
           "summary": GAMES[idx]["summary"]}
    annotate_special(res)
    cache_file.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    GAMES[idx]["summary"]["cached"] = True
    return res


def live_eval(fen, ms, multipv):
    b = chess.Board(fen)
    if b.is_game_over():
        return {"over": True, "lines": []}
    with ENGINE_LOCK:
        infos = engine().analyse(b, chess.engine.Limit(time=ms / 1000), multipv=multipv)
    if isinstance(infos, dict):
        infos = [infos]
    lines = []
    for inf in infos:
        pv = inf.get("pv", [])
        cp = pov_cp(inf, b.turn)
        lines.append({"uci": pv[0].uci() if pv else None, "san": b.san(pv[0]) if pv else None,
                      "line": san_pv(b, pv, 7), "cp": cp, "win": round(cc.win_pct(cp), 1)})
    return {"over": False, "lines": lines}


def try_move(fen, uci):
    b = chess.Board(fen)
    mv = chess.Move.from_uci(uci)
    if mv not in b.legal_moves:
        # promocija bez oznake figure -> dama
        mv2 = chess.Move.from_uci(uci + "q")
        if mv2 in b.legal_moves:
            mv = mv2
        else:
            return {"legal": False}
    san = b.san(mv)
    mover = b.turn
    with ENGINE_LOCK:
        e = engine()
        lim = chess.engine.Limit(time=0.6)
        lines = e.analyse(b, lim, multipv=2)
        if isinstance(lines, dict):
            lines = [lines]
        before = lines[0]
        best_pv = before.get("pv", [])
        best_cp = pov_cp(before, mover)
        best_san = b.san(best_pv[0]) if best_pv else None
        best_line = san_pv(b, best_pv)
        played_best = bool(best_pv) and best_pv[0] == mv
        b0 = b.copy(stack=False)
        b.push(mv)
        if b.is_game_over():
            o = b.outcome()
            after_cp = 0 if o.winner is None else 10000
            reply = ""
        else:
            after = e.analyse(b, lim)
            after_cp = pov_cp(after, mover)
            reply = san_pv(b, after.get("pv", []), 4)
    drop = max(0, cc.win_pct(best_cp) - cc.win_pct(after_cp))
    special = special_class(b0, mv, lines, cc.win_pct(after_cp)) if drop < 2 else None
    return {"legal": True, "san": san, "uci": mv.uci(), "best_uci": best_pv[0].uci() if best_pv else None,
            "best_san": best_san, "best_line": best_line, "reply": reply,
            "win_after": round(cc.win_pct(after_cp), 1), "win_best": round(cc.win_pct(best_cp), 1),
            "drop": round(drop, 1), "cls": special or classify(drop, played_best),
            "hangs_after": hanging(b, mover)}


# ---------------------------------------------------------------- bot za vežbanje otvaranja
# nivo -> (broj kandidata, „temperatura“ u % šanse za pobedu). Veća temperatura = češće bira slabiji potez.
BOT_LEVELS = {"easy": (8, 20.0), "mid": (5, 7.0), "hard": (1, 0.0)}


def over_text(b):
    if not b.is_game_over():
        return None
    o = b.outcome()
    if o.termination == chess.Termination.CHECKMATE:
        return {"kind": "mate", "winner": "white" if o.winner else "black"}
    return {"kind": "stalemate" if o.termination == chess.Termination.STALEMATE else "draw", "winner": None}


def bot_engine_move(b, level):
    n, temp = BOT_LEVELS.get(level, BOT_LEVELS["easy"])
    with ENGINE_LOCK:
        infos = engine().analyse(b, chess.engine.Limit(time=0.3), multipv=n)
    if isinstance(infos, dict):
        infos = [infos]
    cands = [(inf["pv"][0], cc.win_pct(pov_cp(inf, b.turn))) for inf in infos if inf.get("pv")]
    if n == 1 or len(cands) == 1:
        return cands[0][0]
    top = cands[0][1]
    # mat u jednom potezu bot ne propušta ni na najlakšem nivou
    for mv, _ in cands:
        b.push(mv)
        mate = b.is_checkmate()
        b.pop()
        if mate:
            return mv
    w = [math.exp(-(top - win) / temp) for _, win in cands]
    return random.choices([mv for mv, _ in cands], weights=w)[0]


def bot_turn(oid, fen, uci, level, pref):
    """Tvoj potez (ako ga ima) dobija ocenu, pa bot odgovara: iz knjige tvojih partija ili Stockfish-om."""
    if oid not in op.BY_ID:
        return {"error": "nepoznato otvaranje"}
    out = {"legal": True, "you": None}
    b = chess.Board(fen)
    if uci:
        r = try_move(fen, uci)
        if not r["legal"]:
            return {"legal": False}
        out["you"] = r
        b.push(chess.Move.from_uci(r["uci"]))
        out["fen_mid"] = b.fen()
    out["over"] = over_text(b)
    if out["over"]:
        out["fen"] = b.fen()
        return out
    bk = tr.bot_book_move(oid, b.fen(), pref)
    if bk:
        mv, src, cnt = b.parse_san(bk[0]), bk[1], bk[2]
    else:
        mv, src, cnt = bot_engine_move(b, level), "engine", 0
    out["bot"] = {"uci": mv.uci(), "san": b.san(mv), "src": src, "n": cnt}
    b.push(mv)
    out["fen"] = b.fen()
    out["over"] = over_text(b)
    return out


# ---------------------------------------------------------------- rad u pozadini i brojač !!
BRILL_FILE = cc.DATA / "brilliant.json"
SCAN_V = 2             # verzija pozadinskog brojača; povećaj da se sve partije ponovo pregledaju
SCAN_TIME = 0.6        # sekundi Stockfish-a po kandidatu (malo ih je, pa može dublje)
BG = {"running": False, "phase": "", "done": 0, "total": 0}
BG_LOCK = threading.Lock()
_brill_mem = {}


def may_sacrifice(board, mv):
    """Brza provera bez motora: da li posle poteza neka tvoja figura može da se uzme sa dobitkom ≥2?"""
    me = board.turn
    piece = board.piece_at(mv.from_square)
    taken = 0
    if board.is_en_passant(mv):
        taken = 1
    elif board.is_capture(mv):
        taken = SEE_VAL[board.piece_type_at(mv.to_square)]
    b = board.copy(stack=False)
    b.push(mv)
    if b.is_game_over():
        return False
    if piece.piece_type not in (chess.PAWN, chess.KING) and see(b, mv.to_square) - taken >= BRILLIANT_SAC:
        return True
    flipped = _flip(board)
    for sq, p in b.piece_map().items():
        if p.color == me and p.piece_type not in (chess.PAWN, chess.KING) and sq != mv.to_square:
            if see(b, sq) - taken - see(flipped, sq) >= BRILLIANT_SAC:
                return True
    return False


def background():
    """Analiziraj partije koje još nisu analizirane i pronađi !! poteze u svim partijama (poseban Stockfish)."""
    eng = None
    try:
        analyzed = cc.load(cc.ANALYZED_FILE, {})
        live = cc.load(tr.LIVE_FILE, {})
        todo = [g["raw"] for g in GAMES if g["raw"]["url"] not in analyzed and g["raw"]["url"] not in live]
        scan = cc.load(BRILL_FILE, {})
        if scan.get("v") != SPECIAL_V or scan.get("sv") != SCAN_V:
            scan = {"v": SPECIAL_V, "sv": SCAN_V, "games": {}}
        if todo:
            eng = chess.engine.SimpleEngine.popen_uci(str(cc.ENGINE_PATH))
            eng.configure({"Threads": 2, "Hash": 128})
            BG.update(phase="analiza", done=0, total=len(todo))
            for g in todo:
                live[g["url"]] = cc.analyze_game(eng, g)
                cc.save(tr.LIVE_FILE, live)
                BG["done"] += 1
        pending = [g for g in tr.games() if g["url"] not in scan["games"]]
        BG.update(phase="brojač", done=0, total=len(pending))
        limit = chess.engine.Limit(time=SCAN_TIME)
        for n, g in enumerate(pending, 1):
            found = []
            for i, m in enumerate(g["moves"]):
                if m["drop"] >= 2 or m["win_after"] < 50:
                    continue
                b = chess.Board(m["fen"])
                mv = b.parse_san(m["san"])
                if b.legal_moves.count() < 2 or not may_sacrifice(b, mv):
                    continue
                if eng is None:
                    eng = chess.engine.SimpleEngine.popen_uci(str(cc.ENGINE_PATH))
                    eng.configure({"Threads": 2, "Hash": 128})
                lines = eng.analyse(b, limit, multipv=2)
                if isinstance(lines, dict):
                    lines = [lines]
                if special_class(b, mv, lines, m["win_after"]) == "brilliant":
                    found.append({"move_no": m["move_no"], "san": m["san"]})
            scan["games"][g["url"]] = found
            BG["done"] = n
            if n % 20 == 0:
                cc.save(BRILL_FILE, scan)
        cc.save(BRILL_FILE, scan)
    except Exception as e:  # pozadinski posao ne sme da sruši pregledač
        BG["error"] = f"{type(e).__name__}: {e}"
    finally:
        if eng is not None:
            eng.quit()
        BG.update(running=False, phase="")


def start_background():
    with BG_LOCK:
        if BG["running"]:
            return
        BG.update(running=True, phase="start", done=0, total=0)
        BG.pop("error", None)
    threading.Thread(target=background, daemon=True).start()


def scan_marks(url):
    """Potezi koje je pozadinski brojač označio sa !! u jednoj partiji: skup (broj poteza, SAN)."""
    return {(x["move_no"], x["san"]) for x in cc.load(BRILL_FILE, {}).get("games", {}).get(url, [])}


def brilliant_total():
    """Svi tvoji !! potezi: ono što je našao pozadinski brojač, plus ono što je našla analiza otvorenih partija."""
    scan = cc.load(BRILL_FILE, {}).get("games", {})
    items = []
    for G in GAMES:
        raw, s = G["raw"], G["summary"]
        side = "w" if G["color"] == "white" else "b"
        f = CACHE / f"{raw['uuid']}.json"
        found = None
        if f.exists():
            mt = f.stat().st_mtime
            hit = _brill_mem.get(raw["uuid"])
            if hit and hit[0] == mt:
                found = hit[1]
            else:
                res = json.loads(f.read_text(encoding="utf-8"))
                if res.get("special_v") == SPECIAL_V:
                    found = [{"move_no": p["move_no"], "san": p["san"]} for p in res["plies"]
                             if p["side"] == side and p.get("special") == "brilliant"]
                    _brill_mem[raw["uuid"]] = (mt, found)
        seen = {(x["move_no"], x["san"]) for x in found or []}
        found = (found or []) + [x for x in scan.get(raw["url"], []) if (x["move_no"], x["san"]) not in seen]
        for x in found:
            items.append({"gid": G["id"], "move_no": x["move_no"], "san": x["san"], "opp": s["opp"],
                          "end_time": s["end_time"], "ply": (x["move_no"] - 1) * 2 + (1 if side == "w" else 2)})
    return {"count": len(items), "items": items, "scanning": BG["running"], "phase": BG["phase"],
            "done": BG["done"], "total": BG["total"]}


def with_gid(obj):
    """Dodaj `gid` (indeks partije u pregledaču) svuda gde se pominje partija po URL-u."""
    ids = {g["raw"]["url"]: g["id"] for g in GAMES}

    def walk(o):
        if isinstance(o, dict):
            if "url" in o and "opp" in o:
                o["gid"] = ids.get(o["url"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return obj


def ev_text(cp):
    if abs(cp) >= 9000:
        return ("mat u " if cp > 0 else "prima mat u ") + str(max(1, round((10000 - abs(cp)) / 10)))
    return f"{cp / 100:+.1f}"


def ask(body):
    """Pitaj trenera: Stockfish oceni sve poteze, tabla izračuna šta koji potez radi, a Claude to objasni rečima.
    Odgovor se zatim proverava na tabli; ako pominje figuru ili potez kojih nema, traži se ispravka."""
    fen = str(body.get("fen", ""))
    question = str(body.get("question", "")).strip()
    if not question:
        return {"error": "empty"}
    b = chess.Board(fen)
    ctx = body.get("ctx") if isinstance(body.get("ctx"), dict) else {}
    hist = body.get("history") if isinstance(body.get("history"), list) else []
    lines, detail, boards, pvs = [], [], [b], {}
    if not b.is_game_over():
        n = min(b.legal_moves.count(), 40)
        with ENGINE_LOCK:
            infos = engine().analyse(b, chess.engine.Limit(time=2.0), multipv=n)
        if isinstance(infos, dict):
            infos = [infos]
        for inf in infos:
            pv = inf.get("pv", [])
            if not pv:
                continue
            cp = pov_cp(inf, b.turn)
            san = b.san(pv[0])
            pvs[san.rstrip("+#")] = pv
            lines.append({"san": san, "win": round(cc.win_pct(cp)), "eval": ev_text(cp),
                          "line": tr.num_line(b, pv[:6])})
        # potezi o kojima se verovatno priča: najbolja tri, odigrani, predloženi i oni iz pitanja
        asked = tr.san_tokens(question) + [t for h in hist[-2:] for t in tr.san_tokens(str(h.get("text", "")))]
        named = [str(ctx.get(k, "")).split(" ")[0].rstrip("+#") for k in ("played", "best")]
        want = list(dict.fromkeys([x for x in named if x in pvs] + [t.rstrip("+#") for t in asked if t.rstrip("+#") in pvs]
                                  + [l["san"].rstrip("+#") for l in lines[:3]]))[:6]
        for san in want:
            pv = deepen(b, pvs[san][:1], 12)
            pvs[san] = pv
            detail.append(f"Linija posle {san} (cela: {tr.num_line(b, pv)})")
            detail.extend(tr.line_facts(b, pv, boards))
        # potez iz pitanja koji nije moguć odmah, nego kasnije u nekoj liniji (npr. „šta dobija od Bb6“ posle a5)
        for tok in dict.fromkeys(t.rstrip("+#") for t in tr.san_tokens(question)):
            if tok in pvs:
                continue
            hit = find_later(b, tok, [pvs[s] for s in want] + [pv for s, pv in pvs.items() if s not in want])
            if hit:
                pv = deepen(b, hit, 12)
                detail.append(f"POTEZ IZ PITANJA: {tok} dolazi u liniji {tr.num_line(b, hit)}. Dublja analiza te linije "
                              f"(cela: {tr.num_line(b, pv)})")
                detail.extend(tr.line_facts(b, pv, boards))
    prompt = tr.build_prompt(question, fen, lines, facts(fen), ctx, hist, detail)
    r = tr.ask_claude(prompt)
    if r.get("answer"):
        probs = tr.check_answer(r["answer"], boards)
        if probs:
            fix = (prompt + "\n\nTVOJ PRVI ODGOVOR\n" + r["answer"] + "\n\nPROVERA NA TABLI JE NAŠLA GREŠKE\n"
                   + "\n".join(probs) + "\n\nNapiši ispravljen odgovor na isto pitanje. Bez izvinjenja i bez "
                   "pominjanja prvog odgovora. Drži se dela ŠTA KOJI POTEZ RADI.")
            r2 = tr.ask_claude(fix)
            if r2.get("answer"):
                left = tr.check_answer(r2["answer"], boards)
                r = {"answer": r2["answer"] + ("\n\nNapomena: ovaj odgovor nisam uspeo do kraja da proverim na tabli. "
                                               "Isprobaj poteze na tabli pre nego što mu poveruješ." if left else ""),
                     "checked": not left, "retried": True}
    return r


def deepen(b, moves, total):
    """Produži liniju Stockfish-ovim najboljim potezima do `total` poluPoteza (motor često vrati kratku liniju)."""
    moves = list(moves)
    a = b.copy(stack=False)
    for mv in moves:
        a.push(mv)
    for _ in range(5):
        if a.is_game_over() or len(moves) >= total:
            break
        with ENGINE_LOCK:
            inf = engine().analyse(a, chess.engine.Limit(time=0.4))
        pv = list(inf.get("pv", []))[:total - len(moves)]
        if not pv:
            break
        for mv in pv:
            a.push(mv)
        moves += pv
    return moves


def find_later(b, tok, pvs):
    """Nađi liniju u kojoj se potez `tok` (SAN) pojavljuje posle prvog poteza; vrati poteze do njega uključno."""
    for pv in pvs:
        a = b.copy(stack=False)
        for i, mv in enumerate(pv):
            if i and a.san(mv).rstrip("+#") == tok:
                return list(pv[:i + 1])
            a.push(mv)
    # nije u linijama: probaj kao odgovor na najbolji nastavak svake linije (dva poluPoteza unapred)
    for pv in pvs[:8]:
        a = b.copy(stack=False)
        a.push(pv[0])
        try:
            return [pv[0], a.parse_san(tok)]
        except ValueError:
            continue
    return None


def ply_spent(res):
    """Koliko je sekundi potrošeno na svaki potez (oba igrača), iz sata."""
    base, inc = cc.tc_parts(res["summary"].get("time_control"))
    prev = {"w": base, "b": base}
    out = []
    for p in res["plies"]:
        c, pr = p.get("clock"), prev[p["side"]]
        out.append(round(max(0.0, pr - c + inc), 1) if c is not None and pr is not None else None)
        if c is not None:
            prev[p["side"]] = c
    return out


STATIC = {"/trener.js": ("trener.js", "application/javascript; charset=utf-8"),
          "/trener.css": ("trener.css", "text/css; charset=utf-8"),
          # ikonica i manifest: da Safari može da doda pregledač kao aplikaciju (Add to Dock / Home Screen)
          "/manifest.webmanifest": ("web/manifest.webmanifest", "application/manifest+json; charset=utf-8"),
          "/icon-180.png": ("web/icon-180.png", "image/png"),
          "/icon-512.png": ("web/icon-512.png", "image/png")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/":
                data = (ROOT / "viewer.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/pieces.css":
                data = pieces_css().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/css; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path in STATIC:
                name, ctype = STATIC[u.path]
                data = (ROOT / name).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/api/brilliant":
                self.send_json(brilliant_total())
            elif u.path == "/api/train/next":
                self.send_json(with_gid(tr.train_next(extra=q.get("extra", ["0"])[0] == "1")))
            elif u.path == "/api/train/answer":
                key = q["key"][0]
                if q.get("giveup", ["0"])[0] == "1":
                    r, ok = None, False
                else:
                    r = try_move(tr.train_fen(key), q["uci"][0])
                    if not r["legal"]:
                        self.send_json({"legal": False})
                        return
                    ok = r["drop"] < 5
                days = tr.train_record(key, ok)
                self.send_json({"legal": True, "ok": ok, "try": r, "solution": tr.train_solution(key),
                                "days": days, "stats": tr.train_stats()})
            elif u.path == "/api/openings":
                self.send_json(with_gid(tr.openings_overview()))
            elif u.path == "/api/opening":
                self.send_json(with_gid(tr.opening_detail(q["id"][0])))
            elif u.path == "/api/bot":
                pref = q.get("pref", [""])[0].split()
                self.send_json(bot_turn(q["id"][0], q["fen"][0], q.get("uci", [""])[0], q.get("level", ["easy"])[0], pref))
            elif u.path == "/api/habits":
                self.send_json(with_gid({"habits": tr.habits(), "trend": tr.motif_trend(), "focus": tr.focus(),
                                         "train": tr.train_stats()}))
            elif u.path == "/api/publish/status":
                self.send_json(pub.status())
            elif u.path == "/api/refresh":
                self.send_json(refresh_games())
            elif u.path == "/api/games":
                self.send_json([g["summary"] for g in GAMES])
            elif u.path == "/api/game":
                idx = int(q["id"][0])
                res = analyze_game(idx)
                res = dict(res)
                res["summary"] = GAMES[idx]["summary"]
                marks = scan_marks(GAMES[idx]["raw"]["url"])  # da prikaz i brojač uvek kažu isto
                side = "w" if res["color"] == "white" else "b"
                for p in res["plies"]:
                    if p["side"] == side and (p["move_no"], p["san"]) in marks and p["drop"] < 5:
                        p["special"] = "brilliant"
                res["facts"] = [facts(p["fen"]) for p in res["plies"]]
                res["final"] = ex.final_analysis(res)
                res["spent"] = ply_spent(res)
                res["op"] = op.classify([p["san"] for p in res["plies"][:16]], res["color"])
                res["op_title"] = op.BY_ID[res["op"]]["title"]
                self.send_json(res)
            elif u.path == "/api/eval":
                self.send_json(live_eval(q["fen"][0], int(q.get("ms", ["1500"])[0]), int(q.get("multipv", ["3"])[0])))
            elif u.path == "/api/try":
                self.send_json(try_move(q["fen"][0], q["uci"][0]))
            elif u.path == "/api/facts":
                self.send_json(facts(q["fen"][0]))
            else:
                self.send_json({"error": "not found"}, 404)
        except Exception as e:  # prikaži grešku pregledaču umesto da server pukne
            self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)


    def do_POST(self):
        try:
            # samo JSON sa iste stranice: tuđa veb strana ne može da pošalje ovakav zahtev bez dozvole
            path = urlparse(self.path).path
            if path not in ("/api/ask", "/api/publish") or "application/json" not in self.headers.get("Content-Type", ""):
                self.send_json({"error": "not found"}, 404)
                return
            if path == "/api/publish":      # analiziraj nove partije, napravi docs/ i pošalji na GitHub
                self.send_json(pub.start(sys.modules[__name__]))
                return
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(min(n, 200000)).decode("utf-8"))
            self.send_json(ask(body))
        except Exception as e:
            self.send_json({"error": "failed", "detail": f"{type(e).__name__}: {e}"}, 500)


def main():
    global GAMES
    GAMES = load_games()
    start_background()
    print(f"{len(GAMES)} partija ucitano. Otvori http://localhost:{PORT}")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{PORT}" + ("/#finalna" if "--finalna" in sys.argv else ""))).start()
    try:
        srv.serve_forever()
    finally:
        if ENGINE is not None:
            ENGINE.quit()


if __name__ == "__main__":
    main()
