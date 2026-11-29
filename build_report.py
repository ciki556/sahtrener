"""Build report.html from data/analyzed.json + reports/report_*.json (newest report first)."""
import datetime
import html
import json
from pathlib import Path

import trener as tr
from boards import board_svg, puzzle_svg

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "report.html"

E = html.escape
DRAWS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}
HOW = {"checkmated": "mat", "resigned": "predaja", "timeout": "vreme", "abandoned": "napustio"}


def result_label(g):
    r = g["result"]
    if r == "win":
        return "Pobeda", "win", HOW.get(g["opp_result"], "")
    if r in DRAWS:
        return "Remi", "draw", ""
    return "Poraz", "loss", HOW.get(r, r)


def tempo_note(games):
    names = {"rapid": "rapid", "blitz": "blitz", "bullet": "bullet", "daily": "dnevni"}
    groups = {}
    for i, g in enumerate(games, 1):
        groups.setdefault(names.get(g["time_class"], g["time_class"]), []).append(str(i))
    return "; ".join(f"{k}: partije {', '.join(v)}" for k, v in groups.items())


def find_move(game, move_no):
    return next(m for m in game["moves"] if m["move_no"] == move_no)


def clock_chart(game):
    pts = [(m["move_no"], m["clock"]) for m in game["moves"] if m["clock"] is not None]
    blunders = [(m["move_no"], m["clock"]) for m in game["moves"] if m["class"] == "blunder" and m["clock"] is not None]
    w, h, pl, pb, pt, pr = 560, 220, 44, 30, 12, 12
    max_mv = max(p[0] for p in pts)
    max_t = 600

    def x(mv):
        return pl + (mv - 1) / (max_mv - 1) * (w - pl - pr)

    def y(t):
        return pt + (1 - t / max_t) * (h - pt - pb)

    grid = []
    for t in (0, 120, 240, 360, 480, 600):
        grid.append(f'<line x1="{pl}" x2="{w-pr}" y1="{y(t):.1f}" y2="{y(t):.1f}" class="grid"/>'
                    f'<text x="{pl-8}" y="{y(t)+4:.1f}" text-anchor="end" class="ax">{t//60}:00</text>')
    for mv in range(5, max_mv + 1, 5):
        grid.append(f'<text x="{x(mv):.1f}" y="{h-8}" text-anchor="middle" class="ax">{mv}</text>')
    line = " ".join(f"{x(a):.1f},{y(b):.1f}" for a, b in pts)
    area = f"{x(pts[0][0]):.1f},{y(0):.1f} " + line + f" {x(pts[-1][0]):.1f},{y(0):.1f}"
    dots = "".join(f'<circle cx="{x(a):.1f}" cy="{y(b):.1f}" r="4.5" class="bl"><title>{a}. potez, {int(b)} s</title></circle>' for a, b in blunders)
    return (f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="Vreme na satu po potezu">'
            f'{"".join(grid)}<polygon points="{area}" class="area"/><polyline points="{line}" class="ln"/>{dots}'
            f'<text x="{w-pr}" y="{h-8}" text-anchor="end" class="ax" dy="-14">potez</text></svg>')


def best_rapid():
    raw = json.loads((DATA / "games.json").read_text(encoding="utf-8"))
    r = [(g["white"] if g["white"]["username"].lower() == tr.cc.USERNAME else g["black"]).get("rating", 0)
         for g in raw if g.get("time_class") == "rapid"]
    return max(r) if r else None


def auto_sections(rep, batch_urls, prev_urls):
    """Fokus, vrste grešaka i navike: računaju se iz podataka, ne pišu se ručno."""
    urls = set(batch_urls)
    pool = [g for g in tr.games() if g["url"] in urls]
    if not pool:
        return "", ""
    counts = tr.motif_counts(pool)
    prev = tr.motif_counts([g for g in tr.games() if g["url"] in set(prev_urls)]) if prev_urls else None
    f = tr.focus(pool, last=len(pool))
    focus = ""
    written = rep.get("focus") or {}
    if f or written:
        title = written.get("title") or f["title"]
        text = written.get("text") or (f"U ovih {f['games']} partija to ti se desilo {f['count']} puta, oko "
                                       f"{str(f['per10']).replace('.', ',')} na 10 partija.")
        target = written.get("target", f["target"] if f else None)
        rule = written.get("rule") or (f["rule"] if f else "")
        focus = f"""
    <div class="focus"><p class="eyebrow">Jedan fokus za sledećih 10 partija</p>
      <h3>{E(title)}</h3><p>{E(text)}{f' Cilj: najviše <b>{target}</b> u sledećih 10 partija.' if target is not None else ''}</p>
      <p class="frule">{E(rule)}</p></div>"""
    rows = "".join(
        f'<tr><td>{E(tr.ex.TITLES[k])}</td><td class="num">{n}</td>'
        + (f'<td class="num">{prev[k]}</td>' if prev is not None else "") + "</tr>"
        for k, n in counts.most_common(8))
    motifs = f"""
    <h3 class="sec">Vrste grešaka</h3>
    <p class="muted">Svaka velika greška razvrstana je po tome šta se desilo na tabli.</p>
    <div class="tablewrap"><table><thead><tr><th>Šta se desilo</th><th>Ove partije</th>{'<th>Prethodnih 10</th>' if prev is not None else ''}</tr></thead>
      <tbody>{rows}</tbody></table></div>"""
    cards = "".join(
        f'<div class="hab {c["tone"]}"><span class="hv">{E(c["value"])}</span><b>{E(c["title"])}</b>'
        f'<p>{E(c["detail"])}</p><p class="frule">{E(c["rule"])}</p></div>'
        for c in tr.habits(pool_urls=urls)["cards"])
    habits = f"""
    <h3 class="sec">Navike</h3>
    <p class="muted">Ovo nisu potezi nego način na koji igraš: tempo, nizovi poraza, brzina.</p>
    <div class="habits">{cards}</div>""" if cards else ""
    return focus, motifs + habits


def render_report(rep, games_by_url, batch_urls, prev_urls=None):
    games = [games_by_url[u] for u in batch_urls]
    games.sort(key=lambda g: g["end_time"])
    G = {i + 1: g for i, g in enumerate(games)}

    wins = sum(1 for g in games if g["result"] == "win")
    draws = sum(1 for g in games if g["result"] in DRAWS)
    losses = len(games) - wins - draws
    acc = sum(g["accuracy"] for g in games) / len(games)
    blunders = sum(g["counts"]["blunder"] for g in games)
    mistakes = sum(g["counts"]["mistake"] for g in games)
    rapid = [g for g in games if g["time_class"] == "rapid"]
    rating = rapid[-1]["my_rating"] if rapid else games[-1]["my_rating"]

    tiles = f"""
    <div class="tiles">
      <div class="tile"><span class="k">Rezultat</span><span class="v">{wins}–{losses}{f'–{draws}' if draws else ''}</span><span class="s">pobede – porazi</span></div>
      <div class="tile"><span class="k">Rapid rejting</span><span class="v">{rating}</span><span class="s">{f'najbolji: {best_rapid()}' if best_rapid() else ''}</span></div>
      <div class="tile"><span class="k">Preciznost</span><span class="v">{acc:.1f}%</span><span class="s">prosek po partiji</span></div>
      <div class="tile"><span class="k">Velike greške</span><span class="v">{blunders + mistakes}</span><span class="s">{blunders} blundera, {mistakes} grešaka</span></div>
    </div>"""

    rows = []
    for i, g in G.items():
        lab, cls, how = result_label(g)
        d = datetime.datetime.fromtimestamp(g["end_time"]).strftime("%d.%m.")
        color = "beli" if g["color"] == "white" else "crni"
        c = g["counts"]
        rows.append(
            f'<tr><td class="num">{i}</td><td class="num">{d}</td><td><span class="pc {g["color"]}"></span>{color}</td>'
            f'<td>{E(g["opp_name"])} <span class="muted">({g["opp_rating"]})</span></td>'
            f'<td><span class="res {cls}">{lab}</span> <span class="muted">{how}</span></td>'
            f'<td class="op">{E(g["opening"])}</td><td class="num">{g["accuracy"]}</td>'
            f'<td class="num"><span class="bdot">{c["blunder"]}</span> / {c["mistake"]}</td>'
            f'<td><a href="{E(g["url"])}" target="_blank" rel="noopener">otvori</a></td></tr>')
    table = f"""
    <div class="tablewrap"><table>
      <thead><tr><th>#</th><th>Datum</th><th>Boja</th><th>Protivnik</th><th>Rezultat</th><th>Otvaranje</th><th>Preciznost</th><th>Blunderi / greške</th><th></th></tr></thead>
      <tbody>{''.join(rows)}</tbody></table></div>
    <p class="note">Tempo: {E(tempo_note(games))}. Preciznost računam po Stockfishu, pa se malo razlikuje od broja koji pokazuje chess.com.</p>"""

    lessons = []
    for n, L in enumerate(rep["lessons"], 1):
        if "chart" in L:
            fig = clock_chart(G[L["chart"]])
        else:
            g = G[L["example"]["game"]]
            m = find_move(g, L["example"]["move"])
            fig = board_svg(m["fen"], m["san"], m["best"], g["color"] == "black")
        lessons.append(f"""
      <article class="lesson">
        <div class="ltext">
          <span class="eyebrow">Pravilo {n}</span>
          <h3>{E(L['title'])}</h3>
          <p>{E(L['finding'])}</p>
          <dl class="rule">
            <div><dt>Kad vidiš</dt><dd>{E(L['when'])}</dd></div>
            <div><dt>Uradi</dt><dd>{E(L['do'])}</dd></div>
          </dl>
        </div>
        <figure class="lfig {'wide' if 'chart' in L else ''}">{fig}<figcaption>{E(L['caption'])}</figcaption></figure>
      </article>""")

    puzzles = []
    for n, P in enumerate(rep["puzzles"], 1):
        g = G[P["game"]]
        m = find_move(g, P["move"])
        flip = g["color"] == "black"
        puzzles.append(f"""
      <div class="puzzle">
        <div class="pboard">{puzzle_svg(m['fen'], flip)}</div>
        <p class="ptitle"><b>Zadatak {n}</b> <span class="muted">· partija {P['game']}, {P['move']}. potez</span></p>
        <p>{E(P['prompt'])}</p>
        <details><summary>Prikaži rešenje</summary>
          <div class="pboard">{board_svg(m['fen'], m['san'], m['best'], flip)}</div>
          <p>{E(P['answer'])}</p>
        </details>
      </div>""")

    nxt = "".join(f"<li>{E(x)}</li>" for x in rep["next"])
    first, last = G[1], G[len(G)]
    span = (datetime.datetime.fromtimestamp(first["end_time"]).strftime("%d.%m.") + " – " +
            datetime.datetime.fromtimestamp(last["end_time"]).strftime("%d.%m.%Y."))

    focus_html, auto_html = auto_sections(rep, batch_urls, prev_urls)
    return f"""
  <section class="report" id="izvestaj-{rep['number']}">
    <header class="rhead">
      <p class="eyebrow">Izveštaj {rep['number']} · {E(rep['date'])} · partije od {span}</p>
      <h2>{E(rep['headline'])}</h2>
      <p class="lead">{E(rep['intro'])}</p>
    </header>
    {tiles}
    {focus_html}
    <h3 class="sec">Pravila za tvoju igru</h3>
    <p class="legend"><span class="sw green"></span>najbolji potez <span class="sw red"></span>potez koji si odigrao</p>
    <div class="lessons">{''.join(lessons)}</div>
    <h3 class="sec">Zadaci iz tvojih partija</h3>
    <p class="muted">Ovo su pozicije u kojima si pogrešio. Pokušaj da nađeš potez pre nego što otvoriš rešenje.</p>
    <div class="puzzles">{''.join(puzzles)}</div>
    <p class="note">Sve svoje grube greške možeš da rešavaš u pregledaču: dugme „Trening“. Pogrešno rešene pozicije vraćaju se posle 1, 3 i 7 dana.</p>
    {auto_html}
    <h3 class="sec">Partije</h3>
    {table}
    <h3 class="sec">Šta pratim u sledećih 10 partija</h3>
    <ul class="next">{nxt}</ul>
  </section>"""


def main():
    analyzed = json.loads((DATA / "analyzed.json").read_text(encoding="utf-8"))
    batches = json.loads((DATA / "batches.json").read_text(encoding="utf-8"))
    reps = sorted((json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "reports").glob("report_*.json")),
                  key=lambda r: -r["number"])
    body = "".join(render_report(r, analyzed, batches[r["batch"]]["games"],
                                 batches[r["batch"] - 1]["games"] if r["batch"] > 0 else None) for r in reps)
    tpl = (ROOT / "report_template.html").read_text(encoding="utf-8")
    OUT.write_text(tpl.replace("{{BODY}}", body), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
