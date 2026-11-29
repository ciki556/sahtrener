"""Objašnjenja za „Finalnu analizu“ u pregledaču partija.

Za svaki tvoj potez koji je izgubio bar MIN_DROP% šanse: šta se desilo (motiv), koja je bolja linija,
i kako se inače igra u takvoj poziciji (pravilo za motiv + faza partije + plan za tvoje otvaranje).
Svi zaključci se izvode iz pozicije (python-chess) i Stockfish linija iz keša, ništa se ne izmišlja.
"""
import chess

import chess_coach as cc
import openings

MIN_DROP = 5  # netačnost i gore
VAL = cc.PIECE_VAL
NAMES = {chess.PAWN: "pešak", chess.KNIGHT: "skakač", chess.BISHOP: "lovac",
         chess.ROOK: "top", chess.QUEEN: "dama", chess.KING: "kralj"}
ACC = {chess.PAWN: "pešaka", chess.KNIGHT: "skakača", chess.BISHOP: "lovca",
       chess.ROOK: "topa", chess.QUEEN: "damu", chess.KING: "kralja"}
PHASE_SR = {"opening": "otvaranje", "middlegame": "sredina partije", "endgame": "završnica"}

TITLES = {
    "allowed_mate": "Dozvolio si mat",
    "missed_mate": "Propustio si mat",
    "ignored_threat": "Nisi odgovorio na pretnju",
    "moved_into": "Figura na napadnuto polje",
    "removed_guard": "Skinuo si zaštitu",
    "left_hanging": "Figura bez zaštite",
    "missed_capture": "Propustio si materijal",
    "missed_tactic": "Propustio si šah ili uzimanje",
    "king_attack": "Otvorio si svog kralja",
    "punished": "Nisi video protivnikov odgovor",
    "trade": "Menjaj kad si u prednosti",
    "pawn_attack": "Napadni figuru pešakom",
    "castle": "Rokada",
    "queen_early": "Dama prerano",
    "development": "Razvoj figura",
    "king_active": "Aktivan kralj u završnici",
    "passed_pawn": "Slobodan pešak",
    "positional": "Bolji plan",
}

RULES = {
    "allowed_mate": "Pre poteza pogledaj koje šahove protivnik ima posle njega, naročito na zadnjem redu i oko kralja bez pešaka ispred.",
    "missed_mate": "Kad je protivnički kralj otkriven, prvo prođi kroz sve šahove, i one koji izgledaju kao žrtva. Mat je važniji od svega.",
    "ignored_threat": "Prvo pitanje pre svakog poteza: šta je protivnik napao svojim poslednjim potezom? Ako ti nešto visi, prvo to reši: skloni figuru, zaštiti je ili uzmi nešto vrednije.",
    "moved_into": "Pre klika proveri ko napada polje na koje ideš i ko ga čuva. Ako ga napada jeftinija figura ili ga napada više figura nego što ga čuvaš, ne ideš tamo.",
    "removed_guard": "Pre nego što pomeriš figuru, pitaj se šta ona trenutno čuva. Figura koja je jedina zaštita nečega nije slobodna.",
    "left_hanging": "Posle svakog poteza proveri da li ti je ostala neka figura koju niko ne čuva. Nebranjene figure su prva meta taktike.",
    "missed_capture": "Posle svakog protivnikovog poteza pitaj: šta mu je ostalo nebranjeno? Ako možeš besplatno da uzmeš figuru, proveri samo njegov odgovor i uzmi.",
    "missed_tactic": "Pre tihog poteza prođi redom: moji šahovi, moja uzimanja, moje pretnje. Tu se kriju taktike.",
    "king_attack": "Ne otvaraj linije ka svom kralju i ne skidaj pešake ispred njega dok protivnik ima figure u blizini.",
    "punished": "Pre poteza zamisli protivnikov najjači odgovor, ne samo njegova uzimanja. Pitaj se: šta on želi da uradi posle mog poteza i mogu li to da sprečim?",
    "trade": "Kad imaš više materijala, menjaj figure (posebno dame). Što manje figura ostane, protivnik ima manje šansi za napad i trik.",
    "pawn_attack": "Kad protivnička figura stoji tamo gde pešak može da je napadne, uradi to. Figura mora da beži, a ti dobijaš vreme i prostor.",
    "castle": "Rokiraj rano, najkasnije oko 10. poteza. Kralj u centru postaje meta čim se otvori neka linija.",
    "queen_early": "Dama ne izlazi rano bez konkretnog razloga: protivnik je juri lakim figurama i usput se razvija, a ti gubiš poteze.",
    "development": "U otvaranju svaka figura ide jednom, dok se sve ne razviju. Ne pomeraj istu figuru dvaput ako ti druge stoje kod kuće.",
    "king_active": "U završnici kralj je jaka figura: dovedi ga u centar ili ka pešacima, ne čuvaj ga u uglu.",
    "passed_pawn": "Slobodne pešake treba gurati. Svaki korak napred tera protivnika da troši figure na odbranu.",
    "positional": "Kad nema taktike, nađi svoju najlošiju figuru i postavi je na bolje polje, ili napadni slabog protivnikovog pešaka.",
}

PHASE_RULES = {
    "opening": "Otvaranje: lake figure prema centru, rokada, topovi se povezuju. Pešake na krilima ne diraj bez razloga.",
    "middlegame": "Sredina partije: prvo proveri pretnje (šahovi, uzimanja, napadi), pa tek onda plan. Napadaj tamo gde imaš više figura.",
    "endgame": "Završnica: kralj u centar, slobodni pešaci napred, top iza slobodnog pešaka. Kad si u prednosti menjaj figure, ne pešake.",
}

def opening_plan(op_id):
    """Plan za otvaranje iz openings.py (razvrstano po prvim potezima partije)."""
    o = openings.BY_ID.get(op_id)
    if not o or not o["line"]:
        return None
    return {"title": o["title"], "text": o["plan"] + (" Pazi: " + o["watch"][0] if o["watch"] else ""), "id": o["id"]}


def hanging_squares(board, color):
    """Polja figura boje `color` (osim kralja) koje protivnik može da uzme sa dobitkom."""
    out = []
    for sq, p in board.piece_map().items():
        if p.color != color or p.piece_type == chess.KING:
            continue
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        defenders = board.attackers(color, sq)
        cheapest = min(VAL[board.piece_type_at(a)] if board.piece_type_at(a) != chess.KING else 99 for a in attackers)
        if not defenders or cheapest < VAL[p.piece_type]:
            out.append(sq)
    return out


def hanging(board, color):
    out = []
    for sq in hanging_squares(board, color):
        p = board.piece_at(sq)
        why = g(p.piece_type, "napadnut, nebranjen", "napadnuta, nebranjena") if not board.attackers(color, sq) else g(p.piece_type, "napada ga jeftinija figura", "napada je jeftinija figura")
        out.append({"sq": chess.square_name(sq), "text": f"{NAMES[p.piece_type]} na {chess.square_name(sq)} ({why})"})
    return out


def seq_from(board, first, line):
    """Lista koraka {san, uci, fen posle} za liniju (SAN tekst), sa opcionim prvim potezom."""
    b = board.copy()
    out = []
    moves = []
    if first is not None:
        moves.append(first)
    toks = (line or "").split()
    for mv in moves:
        out.append({"san": b.san(mv), "uci": mv.uci(), "fen": None})
        b.push(mv)
        out[-1]["fen"] = b.fen()
    for t in toks:
        try:
            mv = b.parse_san(t)
        except ValueError:
            break
        out.append({"san": t, "uci": mv.uci(), "fen": None})
        b.push(mv)
        out[-1]["fen"] = b.fen()
    return out


def g(pt, masc, fem):
    """Rod: dama je ženskog roda, ostale figure muškog."""
    return fem if pt == chess.QUEEN else masc


def rest(line):
    return " ".join((line or "").split()[1:])


def home_left(n):
    return "stoji još jedna laka figura" if n == 1 else f"stoje još {n} lake figure"


def mat_diff(board, color):
    return cc.material(board, color) - cc.material(board, not color)


def mate_in(cp):
    return max(1, round((10000 - abs(cp)) / 10))


def is_passed(board, sq, color):
    f, r = chess.square_file(sq), chess.square_rank(sq)
    for s in board.pieces(chess.PAWN, not color):
        ff, rr = chess.square_file(s), chess.square_rank(s)
        if abs(ff - f) <= 1 and ((rr > r) if color == chess.WHITE else (rr < r)):
            return False
    return True


def home_minors(board, color):
    homes = [chess.B1, chess.G1, chess.C1, chess.F1] if color == chess.WHITE else [chess.B8, chess.G8, chess.C8, chess.F8]
    n = 0
    for sq in homes:
        p = board.piece_at(sq)
        if p and p.color == color and p.piece_type in (chess.KNIGHT, chess.BISHOP):
            n += 1
    return n


def castled(board, color):
    k = board.king(color)
    return k in ((chess.G1, chess.H1, chess.C1, chess.B1) if color == chess.WHITE else (chess.G8, chess.H8, chess.C8, chess.B8))


def item(key, what):
    return {"key": key, "title": TITLES[key], "what": what, "rule": RULES[key]}


def explain(p, color, opening):
    """`opening` je ID otvaranja iz openings.py (ili None)."""
    me = chess.WHITE if color == "white" else chess.BLACK
    b = chess.Board(p["fen"])
    mv = chess.Move.from_uci(p["uci"])
    best = chess.Move.from_uci(p["best_uci"]) if p.get("best_uci") else None
    a = b.copy()
    a.push(mv)
    san = p["san"]
    ph = cc.phase(b, p["move_no"])
    ref = (p.get("refutation") or {}).get("line", "")
    ref_seq = seq_from(b, mv, ref)          # tvoj potez + najbolji odgovor protivnika
    best_seq = seq_from(b, None, p.get("best_line", ""))
    ref_move = chess.Move.from_uci(ref_seq[1]["uci"]) if len(ref_seq) > 1 else None
    moved = b.piece_at(mv.from_square)

    tactic = None
    # 1) matovi
    if p["cp_after"] <= -9000 < p["cp_before"]:
        tactic = item("allowed_mate", f"Posle {san} protivnik ima mat u {mate_in(p['cp_after'])}: {ref}.")
    elif p["cp_before"] >= 9000 > p["cp_after"]:
        tactic = item("missed_mate", f"Imao si mat u {mate_in(p['cp_before'])}: {p.get('best_line', '')}.")
    # 2) protivnik uzima nešto što ti visi
    if tactic is None and ref_move is not None and a.is_capture(ref_move) and not a.is_en_passant(ref_move):
        sq = ref_move.to_square
        victim = a.piece_at(sq)
        a2 = a.copy()
        a2.push(ref_move)
        lost = mat_diff(b, me) - mat_diff(a2, me)  # neto gubitak posle tvog poteza i njegovog uzimanja (izmena = 0)
        if victim and victim.color == me and sq in hanging_squares(a, me) and lost >= 1 \
                and (VAL[victim.piece_type] >= 3 or p["drop"] >= 10):
            vt, mt = victim.piece_type, moved.piece_type
            vn, sqn = NAMES[vt], chess.square_name(sq)
            if sq != mv.to_square and sq in hanging_squares(b, me) and b.piece_at(sq) == victim:
                tactic = item("ignored_threat", f"{g(vt, 'Tvoj', 'Tvoja')} {vn} na {sqn} je već {g(vt, 'bio napadnut', 'bila napadnuta')}, a ti si odigrao {san}. Protivnik {g(vt, 'ga', 'je')} uzima: {ref}.")
            elif sq == mv.to_square:
                tactic = item("moved_into", f"{NAMES[mt].capitalize()} je {g(mt, 'otišao', 'otišla')} na {sqn}, gde {g(mt, 'ga', 'je')} protivnik uzima: {ref}.")
            elif mv.from_square in b.attackers(me, sq):
                tactic = item("removed_guard", f"{NAMES[mt].capitalize()} sa {chess.square_name(mv.from_square)} je {g(mt, 'čuvao', 'čuvala')} {ACC[vt]} na {sqn}. Kad si {g(mt, 'ga', 'je')} pomerio, {vn} je {g(vt, 'ostao', 'ostala')} bez zaštite: {ref}.")
            else:
                tactic = item("left_hanging", f"Posle {san} ostaje {g(vt, 'nezaštićen', 'nezaštićena')} {vn} na {sqn}. Protivnik {g(vt, 'ga', 'je')} uzima: {ref}.")
    # 3) propušteno uzimanje / taktika
    if tactic is None and best is not None and best != mv:
        if b.is_capture(best) and not b.is_en_passant(best):
            v = b.piece_at(best.to_square)
            if v and best.to_square in hanging_squares(b, not me) and VAL[v.piece_type] >= 1:
                vt = v.piece_type
                how = g(vt, "niko ga nije čuvao", "niko je nije čuvao") if not b.attackers(not me, best.to_square) else g(vt, "napadao si ga jeftinijom figurom", "napadao si je jeftinijom figurom")
                tactic = item("missed_capture", f"{g(vt, 'Protivnikov', 'Protivnikova')} {NAMES[vt]} na {chess.square_name(best.to_square)} {g(vt, 'je bio slab', 'je bila slaba')} ({how}). Mogao si da {g(vt, 'ga', 'je')} uzmeš: {p['best_san']}.")
        if tactic is None and p["drop"] >= 10 and ((p.get("best_check") and not b.gives_check(mv))
                                                   or (p.get("best_capture") and not b.is_capture(mv))):
            kind = "šah" if p.get("best_check") else "uzimanje"
            tactic = item("missed_tactic", f"Najjači potez je bio {kind} {p['best_san']}" + (f", posle toga: {rest(p.get('best_line'))}." if rest(p.get('best_line')) else "."))
    if tactic is None and ref_move is not None and a.gives_check(ref_move) and p["drop"] >= 10:
        tactic = item("king_attack", f"Posle {san} protivnik dobija napad na tvog kralja: {ref}.")
    if tactic is None and p["drop"] >= 15 and ref:
        tactic = item("punished", f"Posle {san} protivnik ima jak odgovor: {ref}. Bolje je bilo {p['best_san']}"
                      + (f" ({p['best_san']} {rest(p.get('best_line'))})." if rest(p.get('best_line')) else "."))

    plan = None
    if best is not None and best != mv:
        bp = b.piece_at(best.from_square)
        c = b.copy()
        c.push(best)
        if b.is_castling(best):
            plan = item("castle", f"Stockfish ovde rokira ({p['best_san']}), a tvoj kralj je još u centru.")
        elif bp.piece_type == chess.PAWN and not b.is_capture(best):
            targets = [s for s in chess.SquareSet(c.attacks(best.to_square))
                       if c.piece_at(s) and c.piece_at(s).color != me and c.piece_at(s).piece_type not in (chess.PAWN, chess.KING)]
            if targets:
                t = targets[0]
                plan = item("pawn_attack", f"{p['best_san']} napada pešakom {ACC[c.piece_type_at(t)]} na {chess.square_name(t)}.")
            elif ph != "opening" and is_passed(c, best.to_square, me):
                plan = item("passed_pawn", f"{p['best_san']} gura slobodnog pešaka napred.")
        elif ph == "endgame" and bp.piece_type == chess.KING and moved.piece_type != chess.KING:
            plan = item("king_active", f"Bolje je {p['best_san']}: kralj ide u igru.")
        elif mat_diff(b, me) >= 2 and len(best_seq) >= 3 and best_seq[1]["uci"][2:4] == best.uci()[2:4] \
                and best_seq[2]["uci"][2:4] == best.uci()[2:4]:
            plan = item("trade", f"Imaš više materijala, a {p['best_san']} nudi izmenu: {' '.join(s['san'] for s in best_seq[:3])}.")
        if plan is None and ph == "opening":
            if moved.piece_type == chess.QUEEN and not b.is_capture(mv) and p["move_no"] <= 10 and home_minors(b, me) >= 1:
                plan = item("queen_early", f"Pomerio si damu ({san}), a kod kuće ti {home_left(home_minors(b, me))}.")
            elif moved.piece_type in (chess.KNIGHT, chess.BISHOP) and home_minors(b, me) >= 2 \
                    and chess.square_rank(mv.from_square) not in (0, 7):
                plan = item("development", f"Igraš figurom koja je već izašla, a kod kuće ti {home_left(home_minors(b, me))}.")
            elif bp.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(best.from_square) in (0, 7):
                plan = item("development", f"{p['best_san']} razvija novu figuru.")
        if plan is None and tactic is None:
            if b.gives_check(best):
                why = "je jači šah" if b.gives_check(mv) else "daje šah i drži inicijativu"
            elif bp.piece_type == chess.PAWN and chess.square_file(best.to_square) in (3, 4):
                why = "zauzima centar"
            elif bp.piece_type == chess.ROOK and not any(chess.square_file(s) == chess.square_file(best.to_square) for s in b.pieces(chess.PAWN, me)):
                why = "stavlja topa na otvorenu liniju"
            elif bp.piece_type in (chess.KNIGHT, chess.BISHOP) and 2 <= chess.square_file(best.to_square) <= 5 and 2 <= chess.square_rank(best.to_square) <= 5:
                why = "stavlja figuru na aktivnije polje u centru"
            else:
                why = "je bolji plan"
            plan = item("positional", f"Nema jednostavne taktike, ali {p['best_san']} {why}." + (f" Stockfish nastavlja: {rest(p.get('best_line'))}." if rest(p.get('best_line')) else ""))

    motifs = [m for m in (tactic, plan) if m]
    general = []
    for m in motifs:
        if m["rule"] not in general:
            general.append(m["rule"])
    if p["win_before"] >= 80:
        general.append(f"Bio si u velikoj prednosti ({round(p['win_before'])}%). Tada igraj sigurno: prvo odbrana od protivnikovih šahova i uzimanja, menjaj figure, bez rizika.")
    elif p["win_before"] <= 20:
        general.append(f"Bio si u lošoj poziciji ({round(p['win_before'])}%). Tada traži šahove, pretnje i zamke, a izbegavaj izmene koje pojednostavljuju partiju protivniku.")
    if p.get("clock") is not None and p["clock"] < 30:
        general.append(f"Imao si samo {int(p['clock'])} s. Ranije štedi vreme: otvaranje igraj brzo po planu, a razmišljaj u kritičnim pozicijama.")
    general.append(PHASE_RULES[ph])

    diff = cc.material(b, me) - cc.material(b, not me)
    mat = "materijal jednak" if diff == 0 else (f"materijal +{diff} za tebe" if diff > 0 else f"materijal {diff} za tebe")
    king = "kralj rokiran" if castled(b, me) else "kralj nije rokiran"
    return {
        "k": p["k"], "phase": PHASE_SR[ph], "context": f"{PHASE_SR[ph]} · {mat} · {king}",
        "motifs": motifs, "general": general,
        "plan": opening_plan(opening) if p["move_no"] <= 15 else None,
        "best_seq": best_seq, "ref_seq": ref_seq,
    }


def final_analysis(res):
    color = res["color"]
    side = "w" if color == "white" else "b"
    opening = openings.classify([p["san"] for p in res["plies"][:16]], color)
    return [explain(p, color, opening) for p in res["plies"]
            if p["side"] == side and p["drop"] >= MIN_DROP and p.get("best_uci") and p["uci"] != p["best_uci"]]
