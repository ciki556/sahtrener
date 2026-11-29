# Šah trener (chess coach for chess.com user ciki_sigma)

Setup: see README.md (needs Python + `pip install -r requirements.txt`; Stockfish is bundled for Windows).

Personal chess coach. Every 10 new games: analyze them with Stockfish, find recurring patterns, and add a
new report to the top of the user's report page. The user writes Serbian (Latin script): every report text
is in Serbian Latin, plain and concrete, addressed to the user as "ti".

Report page: the local file `report.html` (opened in a browser). This copy has no Artifact link; publish as an Artifact only if the user asks for it.

## Files
- `chess_coach.py`: `status` (fetch games + count new ones), `analyze 10`, `dump` (print the latest batch for writing the report).
- `data/`: games.json, analyzed.json (per-move Stockfish analysis), batches.json (one entry per analyzed batch of 10).
- `reports/report_NN.json`: the written content of each report. `report_example.json` (in the folder root, from another account) is the reference for schema and tone.
- `build_report.py` + `report_template.html` + `boards.py`: render all reports into `report.html` (newest first).
- `stockfish/`: Stockfish 19 binary.
- `viewer.py` + `viewer.html` (start with `pokreni_pregled.bat`, opens http://localhost:8765): local step-by-step game viewer with live Stockfish. Not part of the report workflow. Per-game analyses are cached in `data/viewer/`.
  Moves also get "great" (!, only good move: 2nd-best is ≥20% worse) and "brilliant" (!!, near-best move that sacrifices ≥2 points of material and stays ≥50%) via `special_class` in `viewer.py`. Bump `SPECIAL_V` after changing those rules so cached games get re-marked.
- "Finalna analiza" mode in the viewer (button, key A, or `finalna_analiza.bat` which opens `/#finalna`): steps only through the user's moves that lost ≥5% win chance. `explain.py` builds the text for each one: motif (what happened), better line, general rules, and a plan for the user's opening.

- `trener.py` + `trener.js` + `trener.css`: the viewer's extra modes. All of them read `data/analyzed.json` (plus `data/live_analyzed.json`, games the viewer analyzed itself in the background; it never touches `batches.json`, so the every-10-games count stays intact).
  - **Trening**: every blunder (drop ≥20%, position not already lost) is a puzzle; first attempt counts. Wrong answers come back after 1, 3, 7 (then 21, 60) days. State is in `data/training.json`.
  - **Otvaranja**: `openings.py` holds one lesson per opening the user actually meets (what the opponent wants, plan, what to watch, a model line to drill on the board). Games are classified by their first moves (`openings.classify`), not by the chess.com name. Every model line and trap claim there was checked with Stockfish; re-check after editing. Each game in a lesson shows the chess.com opening name and first moves. "Igraj protiv bota" (`/api/bot`, `bot_turn` in `viewer.py`, `bot_book_move` in `trener.py`): the bot plays the opponent's side, first from the moves real opponents played in the user's games (or one chosen game via "Vežbaj"), then Stockfish weakened by `BOT_LEVELS`; every user move is graded.
  - **Navike**: one focus motif with a target for the next 10 games, error types per 10-game window, and habit cards (tempo, loss streaks, first game, resignations, fast moves, errors while winning).
  - **!! counter** (top right of the viewer): total of the user's `!!` moves on the account. A background scan stores them in `data/brilliant.json`; bump `SCAN_V` in `viewer.py` to rescan. Show only the icon and the number there, never the word.
  - **Pitaj trenera**: chat card under the coach card. Stockfish evaluates every legal move, then the local Claude Code CLI (`claude -p`, the user's Claude subscription, no API key) explains in Serbian. The CLI needs a one-time sign-in: `prijava_trener.command`. Do not switch this to an API key. The model is bad at reading the board, so `viewer.ask` feeds it board-computed facts (`trener.line_facts`: who moves, what each move captures and attacks, material at the end of each line; moves named in the question are found inside the lines and analysed deeper) and `trener.check_answer` rejects answers that put a piece on a square where it never stands or name an impossible move (one retry). Fix wrong coach answers there, not by adding chess knowledge to the prompt.
- Each analyzed move has `spent` (seconds used, from the clock). `dump` prints it, plus motif per error, motif counts, a focus candidate, time stats, habit numbers and repeated opening errors.
- On macOS start the viewer with `pokreni_pregled.command` (the `.bat` files are for Windows).
- Viewer top bar: only `☰ Partije` and the `🧰 Alati` dropdown (Trening, Otvaranja, Navike), plus the `!!` counter at the right. It must stay on one row at every width. "Finalna analiza" is a two-way switch under the board (`#bWhole` / `#bFinal`), not in the top bar.

## Web version (GitHub Pages, Safari)
The same front end also runs with no server: https://ciki556.github.io/sahtrener/ (repo `ciki556/sahtrener`, Pages from `main` `/docs`).
- `export_static.py` rebuilds `docs/` from `viewer.html`, `trener.js`, `trener.css`, `static_api.js`, `web/` and `data/`. It only exports games already in `data/viewer/`; `--analyze` analyses the rest first. Never edit `docs/` by hand.
- `static_api.js` is the in-browser replacement for the server: `window.STATIC_API.get('/api/...')`, called by `api()` in `viewer.html` when present. It ports `try_move`, `special_class`, `facts`, `bot_turn` and the training logic to JS on top of `web/vendor/chess.min.js` and Stockfish 10 WASM (`web/vendor/stockfish.wasm.js`). When you change one of those Python functions, change the JS port too. Training progress lives in `localStorage` (`sahtrener.training`). Contempt is switched off in the WASM engine; leave it off or tried moves look 5–7% worse than they are.
- Not in the web version: "Pitaj trenera" (fixed message) and "Učitaj nove partije" (hidden).
- All URLs in the front end are relative (the site lives under `/sahtrener/`); keep them relative. The `<!--STATIC-->` marker in `viewer.html` is where the exporter injects the static scripts.
- `publish.py` + the "⬆ Analiziraj i objavi na veb" button in the Partije drawer (local version only; `POST /api/publish`, progress on `/api/publish/status`): fetch new games, wait for the background analysis, analyse them move by move, run `export_static.py`, then `git add -A`, commit and push. Commits use the repo-local identity `ciki556@users.noreply.github.com`. `stockfish/` and `.claude/` are git-ignored.

## Workflow for a new report
1. `python chess_coach.py status`. If fewer than 10 new games: stop, and only say how many new games there are (x/10).
2. `python chess_coach.py analyze 10` (takes about 3 minutes; run in the background).
3. `python chess_coach.py dump`: shows metrics for this batch and the previous one, plus every blunder and mistake with FEN, best line, and the opponent's punishing line.
4. Write `reports/report_NN.json` (NN = next number, starting at 01, `batch` = the BATCH index from dump). Rules:
   - Find **patterns** across games, not a list of single moves. Each lesson needs: a finding with numbers and game references, `when` (what the position looks like), `do` (a concrete rule of thumb), and an example board (`example: {game, move}`) or a clock chart (`chart: game`).
   - `game` numbers are 1–10 in chronological order within the batch (G1..G10 from dump).
   - First compare against the previous report's `next` list: did those problems shrink or grow? Open with that.
   - 3–5 puzzles from positions with a clear single best move (big win% drop). Puzzle text says who is on move.
   - Verify every claim (move numbers, counts, what happened) against the dump. Do not invent.
   - Optional `focus: {title, text, target, rule}`: the one thing to fix in the next 10 games, with a number to beat. If you leave it out, `build_report.py` fills it from the most frequent tactical motif (FOCUS CANDIDATE in dump). The "Vrste grešaka" and "Navike" sections are generated from data; do not write them by hand, but do use those numbers in the lessons.
5. `python build_report.py`, which regenerates `report.html`. Tell the user to open it in the browser.
6. Reply in Serbian with 3–5 sentences: the main takeaway plus the path to `report.html`.
