"""Otvaranja koja ciki_sigma stvarno igra i sreće (iz data/games.json), sa planom za svako.

Svaka stavka opisuje otvaranje iz TVOG ugla: šta protivnik hoće, šta ti radiš, na šta paziš i
jedna uzorna linija koju možeš da odigraš na tabli u pregledaču (režim „Otvaranja“).
Partija se razvrstava po prvim potezima (`classify`), ne po imenu sa chess.com, jer isto
otvaranje tamo dobija različita imena zavisno od redosleda poteza.
"""
import chess

# id, boja kojom TI igraš, naslov, šta protivnik hoće, tvoj plan, na šta paziš, uzorna linija (SAN)
OPENINGS = [
    {"id": "w_open", "color": "white", "title": "Otvorena igra: 1.e4 e5 2.Nf3 Nc6",
     "them": "Crni brani pešaka e5 skakačem i sprema ...Bc5 ili ...Nf6. Često vreba trikove: ...Nd4, vezivanje ...Bg4 ili skok ...Ng4 na f2.",
     "plan": "Igraj italijansku postavku: Bc4, c3, d3, rokada, Re1, pa skakač b1-d2-f1-g3. Kad završiš razvoj, udari u centar sa d4. Igraj h3 kad crni lovac može na g4.",
     "watch": ["Na 3...Nd4 ne uzimaj pešaka e5: posle 4.Nxe5? Qg5 upadaš u zamku. Igraj 4.Nxd4 exd4 5.O-O.",
               "Ne skači sa Ng5 dok se nisi razvio, osim ako f7 stvarno pada.",
               "Pre nego što pomeriš skakača sa f3, proveri da li ti dama ostaje pod udarom lovca sa g4."],
     "line": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7"},
    {"id": "w_philidor", "color": "white", "title": "Filidorova odbrana: 1.e4 e5 2.Nf3 d6",
     "them": "Crni čuva e5 pešakom d6. Pozicija mu je čvrsta, ali tesna, a lovac f8 ostaje zatvoren.",
     "plan": "Odmah 3.d4. Posle ...exd4 uzmi skakačem, razvij Nc3 i Be2, rokiraj. Imaš više prostora, pa ne menjaj figure bez razloga.",
     "watch": ["Na 3...Bg4 igraj 4.dxe5: posle 4...Bxf3 5.Qxf3 dxe5 6.Bc4 pretiš mat na f7.",
               "Ne igraj rano Bc4 i Ng5 bez d4: crni mirno odgovori ...Be7 i ...Nf6, a ti si izgubio vreme."],
     "line": "e4 e5 Nf3 d6 d4 exd4 Nxd4 Nf6 Nc3 Be7 Be2 O-O O-O"},
    {"id": "w_petrov", "color": "white", "title": "Ruska odbrana (Petrov): 1.e4 e5 2.Nf3 Nf6",
     "them": "Crni ne brani e5, nego napada tvog pešaka e4. Želi simetričnu, mirnu poziciju.",
     "plan": "Uzmi 3.Nxe5. Posle 3...d6 vrati skakača na f3, pa posle ...Nxe4 igraj d4, Bd3 i rokadu. Ti si potez ispred u razvoju.",
     "watch": ["Posle 3.Nxe5 Nxe4? igraj 4.Qe2. Ako skakač pobegne sa 4...Nf6??, dolazi 5.Nc6+ i pada dama.",
               "Posle 3...d6 skakač ide nazad na f3. Žrtvu 4.Nxf7 ne moraš da znaš."],
     "line": "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5 Bd3"},
    {"id": "w_scandi", "color": "white", "title": "Skandinavska odbrana: 1.e4 d5",
     "them": "Crni odmah menja centralnog pešaka i izvodi damu. Dama mu je rano u igri i to je tvoja prilika.",
     "plan": "Uvek 2.exd5. Posle 2...Qxd5 igraj 3.Nc3 sa tempom na damu, pa d4, Nf3, Bc4, Bd2 i rokada. Posle 2...Nf6 igraj 3.d4 i mirno uzmi centar; pešaka d5 ne moraš da čuvaš.",
     "watch": ["Ne igraj 2.Nc3: posle 2...d4 tvoj skakač mora da beži i crni dobija prostor. To ti se desilo u više partija.",
               "Kad je crna dama na a5, tvoj lovac na d2 sprema otkriveni napad: gledaj Nd5 ili Ne4.",
               "Ne juri damu pešacima po celoj tabli. Razvijaj figure sa tempom."],
     "line": "e4 d5 exd5 Qxd5 Nc3 Qa5 d4 Nf6 Nf3 c6 Bc4 Bf5 Bd2 e6"},
    {"id": "w_pirc", "color": "white", "title": "Pirc i Moderna: 1.e4 g6 ili 1...d6",
     "them": "Crni ti prepušta centar, stavlja lovca na g7 i kasnije udara sa ...c5 ili ...e5.",
     "plan": "Uzmi centar sa oba pešaka: e4 i d4. Zatim Nc3, Nf3, Be2, rokada, pa Be3 i Qd2. Kad crni udari u centar, ne žuri sa izmenama.",
     "watch": ["Igraj 2.d4, ne 2.Nf3: besplatan centar se ne odbija.",
               "Lovac sa g7 gleda niz dijagonalu na d4 i b2. Pre nego što pomeriš skakača sa c3 ili f3, proveri da li d4 ostaje branjen.",
               "Na ...Bg4 odgovori Be3 ili h3, da d4 ne oslabi."],
     "line": "e4 g6 d4 Bg7 Nc3 d6 Nf3 Nf6 Be2 O-O O-O"},
    {"id": "w_sicilian", "color": "white", "title": "Sicilijanska odbrana: 1.e4 c5",
     "them": "Crni sa ...c5 napada polje d4 i želi da zameni svog krilnog pešaka za tvog centralnog.",
     "plan": "2.Nf3 pa 3.d4. Posle ...cxd4 uzmi skakačem, razvij Nc3, Be2 i Be3, rokiraj. Imaš brži razvoj i više prostora, pa igraj aktivno.",
     "watch": ["Pešaka e4 više ne čuva pešak: brani ga sa Nc3.",
               "Pazi na ...Qa5+ i ...Qb6 sa napadom na skakača d4 i pešaka b2.",
               "Ne igraj rano Bc4 pa Ng5: crni sa ...e6 zatvori dijagonalu i ti gubiš vreme."],
     "line": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be2 e6 O-O Be7"},
    {"id": "w_french", "color": "white", "title": "Francuska odbrana: 1.e4 e6",
     "them": "Crni gradi lanac e6-d5 i napada tvoj centar sa ...c5. Njegov lovac c8 ostaje zatvoren iza pešaka.",
     "plan": "Igraj 2.d4, pa najjednostavnije menjaj: 3.exd5 exd5. Pozicija je otvorena i simetrična, a ti si na potezu: Nf3, Bd3, rokada, Re1, c3.",
     "watch": ["Bez pešaka na d4 crni sa ...d5 i ...c5 preuzima centar. Zato 2.d4.",
               "Posle izmene pazi na vezivanje ...Bg4: odgovori h3 ili Be2.",
               "Ako ipak igraš e5, pešaka d4 moraš da čuvaš sa c3 i Nf3."],
     "line": "e4 e6 d4 d5 exd5 exd5 Nf3 Nf6 Bd3 Bd6 O-O O-O"},
    {"id": "w_caro", "color": "white", "title": "Karo-Kan: 1.e4 c6",
     "them": "Crni sprema ...d5 uz podršku pešaka c6, pa izvodi lovca na f5 ili g4 pre nego što igra ...e6.",
     "plan": "Izmena: 2.d4 d5 3.exd5 cxd5, pa 4.Bd3 (sprečava ...Bf5), c3, Bf4, Nf3 i rokada. Tvoj plan je skakač na e5 i igra na kraljevom krilu.",
     "watch": ["Lovca stavi na d3 pre nego što crni stigne na f5.",
               "Kad crni igra ...Bg4, dama na b3 napada b7 i d5 u isto vreme.",
               "Ne žuri sa c4 dok se nisi rokirao."],
     "line": "e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3 Nf6 Bf4 Bg4 Qb3"},
    {"id": "w_rare", "color": "white", "title": "Ređe odbrane: 1...Nf6, 1...Nc6 i druge",
     "them": "Crni te izaziva da gurneš pešake predaleko (Aljehin: 1...Nf6) ili igra figurom ispred svog c-pešaka (1...Nc6).",
     "plan": "Protiv 1...Nf6: 2.e5 Nd5 3.d4 d6 4.Nf3, drži centar i ne guraj pešake dalje. Protiv 1...Nc6: 2.d4, a posle 2...d5 najjednostavnije je 3.e5. U oba slučaja važi isto: centar, lake figure, rokada.",
     "watch": ["Ne juri skakača sa c4 i f4 odjednom: previše pešaka napred znači slabosti iza njih.",
               "Kad crni igra ...Bg4, odgovori Be2 i rokiraj."],
     "line": "e4 Nf6 e5 Nd5 d4 d6 Nf3 Bg4 Be2 e6 O-O"},
    {"id": "w_other", "color": "white", "title": "Partije u kojima nisi počeo sa 1.e4",
     "them": "Ovde si ti izabrao drugačiji prvi potez (1.e3, 1.c4...).",
     "plan": "Tvoj glavni prvi potez je 1.e4 i tu imaš najviše iskustva. Drži se jednog prvog poteza dok ne postane rutina.",
     "watch": [], "line": ""},

    {"id": "b_italian", "color": "black", "title": "Italijanska partija: 1.e4 e5 2.Nf3 Nc6 3.Bc4",
     "them": "Beli cilja f7 lovcem sa c4 i često dodaje Ng5 ili d4. Na tvom nivou mnogi probaju brzi napad.",
     "plan": "Igraj 3...Bc5: tada Ng5 ne radi jer dama uzima skakača. Zatim ...Nf6, ...d6, rokada, ...a6 (da lovac ima polje a7) i ...h6 protiv Bg5.",
     "watch": ["Ako igraš 3...Nf6 i dođe 4.Ng5, jedini dobar odgovor je 4...d5 5.exd5 Na5. Nikad 5...Nxd5 zbog žrtve na f7.",
               "Na 4.d4 uzmi pešakom: 4...exd4.",
               "Ne menjaj lovca za skakača na f3 bez razloga: lovački par ti vredi."],
     "line": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7"},
    {"id": "b_four", "color": "black", "title": "Četiri skakača i Škotska: Nc3, d4",
     "them": "Beli razvija oba skakača i često otvara centar sa d4. Igra je otvorena i brza.",
     "plan": "Na d4 uvek uzmi: ...exd4. Posle Nxd4 igraj ...Bb4 (vezuješ skakača c3 i pritiskaš e4), rokiraj, pa ...d5. Kad beli igra Bc4 umesto d4, razvij ...Bc5 i igraj kao u italijanskoj.",
     "watch": ["Ne ostavljaj pešaka e5 da visi posle d4: uzmi odmah.",
               "Posle 4.Bc4 radi trik 4...Nxe4 5.Nxe4 d5 i vraćaš figuru sa dobrom igrom.",
               "Rokiraj pre nego što se e-linija otvori: kralj na e8 naspram topa na e1 je loša kombinacija."],
     "line": "e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4 Nxd4 Bb4 Nxc6 bxc6 Bd3 d5 exd5 cxd5 O-O O-O"},
    {"id": "b_ruy", "color": "black", "title": "Španska partija: 1.e4 e5 2.Nf3 Nc6 3.Bb5",
     "them": "Beli lovcem sa b5 pritiska skakača koji čuva e5. Pretnja Bxc6 pa Nxe5 još ne radi, ali kasnije može.",
     "plan": "Igraj 3...a6. Na 4.Ba4 nastavi ...Nf6, ...Be7, rokada, ...b5 i ...d6. Na 4.Bxc6 uzmi d-pešakom (...dxc6): dobijaš lovački par i otvorenu d-liniju.",
     "watch": ["Posle 4.Bxc6 dxc6 5.Nxe5 vraćaš pešaka sa 5...Qd4.",
               "Kad beli rokira i igra Re1, pešak e5 stvarno visi: tada ga brani sa ...b5 pa ...d6.",
               "Drži se postavke ...Nf6, ...Be7; ne izmišljaj drugu svaki put."],
     "line": "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O"},
    {"id": "b_bishop", "color": "black", "title": "Lovčevo otvaranje: 1.e4 e5 2.Bc4",
     "them": "Beli izvodi lovca na c4 pre skakača i često sprema Qh5 ili Qf3 sa matom na f7.",
     "plan": "Igraj 2...Nf6: napadaš e4 i zatvaraš dami put na h5. Zatim ...Nc6, ...Bc5, ...d6 i rokada, kao u italijanskoj.",
     "watch": ["Posle 2...Nc6 3.Qh5 moraš da znaš odbranu (3...g6). Sa 2...Nf6 taj problem ne postoji.",
               "Na 3.d4 uzmi 3...exd4, a na 4.e5 odgovori 4...d5.",
               "Na 3.Nc3 mirno 3...Nc6 je dovoljno."],
     "line": "e4 e5 Bc4 Nf6 d3 Nc6 Nf3 Bc5 O-O d6 c3 O-O"},
    {"id": "b_queen", "color": "black", "title": "Rana dama: 2.Qh5 ili Qf3 (školski mat)",
     "them": "Beli hoće mat na f7 u četiri poteza, damom i lovcem. Ako se odbraniš, njegova dama stoji loše i gubi vreme.",
     "plan": "Prvo zaštiti e5: 2...Nc6. Na 3.Bc4 igraj 3...g6 i zatvori damu. Na 4.Qf3 igraj 4...Nf6. Zatim ...Bg7 i rokada, a damu juri razvojnim potezima (...Nd4, ...d5).",
     "watch": ["Nikad 2...g6?: dama uzima e5 sa šahom i pada top na h8.",
               "Posle 3.Bc4 ne igraj 3...Nf6??: Qxf7 je mat.",
               "Kad se odbraniš, ne juri damu pešacima. Razvijaj figure sa tempom."],
     "line": "e4 e5 Qh5 Nc6 Bc4 g6 Qf3 Nf6 Ne2 Bg7 Nbc3 O-O"},
    {"id": "b_vienna", "color": "black", "title": "Bečka partija: 1.e4 e5 2.Nc3",
     "them": "Beli razvija skakača na c3 i često sprema f4, kao odloženi kraljev gambit.",
     "plan": "Igraj 2...Nf6. Na 3.f4 odmah udari u centar: 3...d5. Na 3.Bc4 nastavi ...Nc6, ...Bc5, ...d6 i ...h6 pre rokade, kao u italijanskoj.",
     "watch": ["Na 3.f4 ne uzimaj 3...exf4: posle 4.e5 skakač mora nazad na g8.",
               "Kad beli veže skakača f6 sa Bg5, a sprema Nd5, pozicija je opasna. Zato ...h6 na vreme.",
               "Na 3.g3 igraj mirno ...d5 ili ...Bc5 i rokadu."],
     "line": "e4 e5 Nc3 Nf6 Bc4 Nc6 d3 Bc5 Nf3 d6 O-O h6"},
    {"id": "b_kg", "color": "black", "title": "Kraljev gambit: 1.e4 e5 2.f4",
     "them": "Beli žrtvuje pešaka f4 da otvori f-liniju i brzo napadne f7. Njegov kralj pritom ostaje otkriven.",
     "plan": "Uzmi pešaka: 2...exf4. Na 3.Nf3 odmah 3...d5: posle 4.exd5 Nf6 razvijaš se brzo. Zatim ...Be7 i rokada. Ne pokušavaj da po svaku cenu sačuvaš pešaka f4.",
     "watch": ["Ti najčešće odbijaš gambit sa 2...d6 ili 2...Nc6. To se može igrati, ali je pasivno: beli zadržava centar i inicijativu, a ti nemaš pešaka više.",
               "Šah ...Qh4+ radi samo kad beli nema Nf3. Posle 3.Nf3 ga nema.",
               "Pazi na f7: lovac sa c4 i top na f-liniji gledaju u isto polje."],
     "line": "e4 e5 f4 exf4 Nf3 d5 exd5 Nf6 Bc4 Nxd5 O-O Be7 d4 O-O"},
    {"id": "b_london", "color": "black", "title": "Londonski sistem: 1.d4 d5 sa Bf4",
     "them": "Beli gradi istu postavku protiv svega: d4, Bf4, e3, c3, Nf3, Bd3. Čvrsto je, ali sporo, a pešak b2 ostaje bez lovca koji ga čuva.",
     "plan": "Ne zatvaraj c-pešaka skakačem. Igraj ...Nf6, ...c5, ...Nc6, ...e6, pa ...Bd6 da zameniš njegovog dobrog lovca, i rokadu. Dama na b6 napada b2.",
     "watch": ["Ti često igraš 2...Nc6: skakač tada stoji ispred c-pešaka i nemaš čime da napadneš centar.",
               "Pre ...Qxb2 proveri da li ti dama ima povratak (pazi na Nb5 i Rb1).",
               "Kad beli stavi skakača na e5, zameni ga ili ga oteraj sa ...Nd7 i ...f6."],
     "line": "d4 d5 Bf4 Nf6 e3 c5 c3 Nc6 Nd2 e6 Ngf3 Bd6 Bg3 O-O"},
    {"id": "b_qg", "color": "black", "title": "Damin gambit: 1.d4 d5 2.c4",
     "them": "Beli nudi pešaka c4 da odvuče tvog pešaka sa d5 i zauzme centar sa e4.",
     "plan": "Drži d5: 2...e6. Zatim ...Nf6, ...Be7, rokada, ...Nbd7, pa ...c5 ili ...dxc4 praćeno sa ...c5.",
     "watch": ["Ako uzmeš na c4, ne brani tog pešaka sa ...b5: beli ga vraća sa a4 i tvoje krilo se raspada.",
               "Na Bg5 igraj ...Be7, da vezivanje skakača f6 ne smeta.",
               "Posle cxd5 uzmi pešakom (...exd5), da zadržiš pešaka u centru."],
     "line": "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 Nbd7"},
    {"id": "b_d4", "color": "black", "title": "Ostale postavke posle 1.d4 (bez c4 i Bf4)",
     "them": "Beli igra mirno: gradi čvrst centar i sprema e4 ili napad figurama na kraljevom krilu.",
     "plan": "Zdrava postavka: ...d5, ...Nf6, ...e6, ...c5, ...Nc6, ...Bd6, rokada. Lovca c8 možeš da izvedeš na f5 pre ...e6.",
     "watch": ["Na 2.Nc3 i Bf4 pazi na skok Nb5 sa napadom na c7.",
               "Kad beli igra Bd3 i Ne5, sprema napad na h7: drži skakača na f6."],
     "line": "d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3 Nc6 Nbd2 Bd6 O-O O-O"},
    {"id": "b_flank", "color": "black", "title": "Krilna i neobična otvaranja: 1.Nf3, 1.c4, 1.b3, 1.g4...",
     "them": "Beli ne zauzima centar pešacima. Čeka da ti pogrešiš ili sprema fijanketo.",
     "plan": "Zauzmi centar: ...d5 i ...e5 ako ti dozvoli, pa skakači na f6 i c6, lovci, rokada. Ne traži kaznu odmah: tvoja nagrada je bolji centar.",
     "watch": ["Protiv 1.g4 igraj ...d5. Pešaka g4 smeš da uzmeš lovcem, ali posle c4 i Qb3 pazi na b7 i d5: odgovori ...c6.",
               "Fijanketirani lovac (g2 ili b2) gleda u tvoj ugao: pazi na topa i pešake na toj dijagonali.",
               "Protiv 1.h4 ili 1.a4 samo se razvijaj; ne menjaj plan zbog čudnog poteza."],
     "line": "Nf3 d5 g3 Nf6 Bg2 c6 O-O Bf5 d3 e6 Nbd2 h6"},
    {"id": "b_other", "color": "black", "title": "Partije u kojima nisi odgovorio 1...e5 ili 1...d5",
     "them": "Ovde si ti izabrao ređu odbranu (1...e6, 1...Nf6, 1...Nc6...).",
     "plan": "Tvoji glavni odgovori su 1...e5 na 1.e4 i 1...d5 na 1.d4 i tu imaš najviše iskustva. Drži se njih dok ne postanu rutina.",
     "watch": [], "line": ""},
]
BY_ID = {o["id"]: o for o in OPENINGS}


def classify(sans, color):
    """ID otvaranja po prvim potezima partije (`sans` = SAN potezi od početka)."""
    w, b = sans[0::2], sans[1::2]
    at = lambda lst, i: lst[i] if len(lst) > i else ""
    if color == "white":
        if at(w, 0) != "e4":
            return "w_other"
        b1 = at(b, 0)
        if b1 == "e5":
            if at(w, 1) == "Nf3":
                if at(b, 1) == "d6":
                    return "w_philidor"
                if at(b, 1) == "Nf6":
                    return "w_petrov"
            return "w_open"
        return {"d5": "w_scandi", "c5": "w_sicilian", "e6": "w_french", "c6": "w_caro",
                "g6": "w_pirc", "d6": "w_pirc"}.get(b1, "w_rare")
    w1 = at(w, 0)
    if w1 == "e4":
        if at(b, 0) != "e5":
            return "b_other"
        w2, w3 = at(w, 1), at(w, 2)
        if w2 in ("Qh5", "Qf3") or w3 in ("Qh5", "Qf3"):
            return "b_queen"
        if w2 == "f4":
            return "b_kg"
        if w2 == "Bc4":
            return "b_italian" if w3 == "Nf3" and at(b, 1) == "Nc6" else "b_bishop"
        if w2 == "Nc3":
            return "b_four" if w3 == "Nf3" else "b_vienna"
        if w2 == "d4":
            return "b_four"
        if w2 == "Nf3":
            return {"Bc4": "b_italian", "Bb5": "b_ruy", "Nc3": "b_four", "d4": "b_four"}.get(w3, "b_italian")
        return "b_flank"
    if w1 == "d4":
        if at(b, 0) != "d5":
            return "b_other"
        if "c4" in w[:3]:
            return "b_qg"
        if "Bf4" in w[:4]:
            return "b_london"
        return "b_d4"
    return "b_flank"


def line_seq(op):
    """Uzorna linija kao lista koraka {san, uci, fen pre, fen posle, mine}."""
    b = chess.Board()
    me = chess.WHITE if op["color"] == "white" else chess.BLACK
    out = []
    for t in op["line"].split():
        mv = b.parse_san(t)
        step = {"san": t, "uci": mv.uci(), "fen_before": b.fen(), "mine": b.turn == me,
                "no": b.fullmove_number, "side": "w" if b.turn == chess.WHITE else "b"}
        b.push(mv)
        step["fen"] = b.fen()
        out.append(step)
    return out
