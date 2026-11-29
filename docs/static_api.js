/* Šah trener, veb verzija bez servera: zamena za viewer.py u pregledaču.
   Definiše window.STATIC_API.get(path): vraća isti JSON koji bi vratio Python server za GET /api/...

   Gotovi podaci (partije, otvaranja, navike, špil za trening) čitaju se iz data/*.json koje pravi
   export_static.py. Sve što traži motor (ocena poteza, bot, analiza uživo) računa Stockfish u Web Worker-u.

   Biblioteke u web/vendor/ (izvor: cdnjs):
     chess.js 0.10.3       https://cdnjs.cloudflare.com/ajax/libs/chess.js/0.10.3/chess.min.js           -> vendor/chess.min.js
     stockfish.js 10.0.2   https://cdnjs.cloudflare.com/ajax/libs/stockfish.js/10.0.2/stockfish.wasm.js  -> vendor/stockfish.wasm.js
                           https://cdnjs.cloudflare.com/ajax/libs/stockfish.js/10.0.2/stockfish.wasm     -> vendor/stockfish.wasm
                           https://cdnjs.cloudflare.com/ajax/libs/stockfish.js/10.0.2/stockfish.js       -> vendor/stockfish.js
   Worker se pravi od vendor/stockfish.wasm.js. Taj fajl traži "stockfish.wasm" bez putanje (locateFile vraća
   samo ime), a fetch u worker-u računa adresu od adrese same skripte, pa .wasm mora da stoji pored nje u vendor/.
   vendor/stockfish.js je asm.js rezerva za pregledač bez WebAssembly-ja.
   Plain ES2017, bez modula i bez koraka izgradnje. Svi URL-ovi su relativni (sajt živi pod /sahtrener/). */
(function () {
  'use strict';

  var ENGINE_ERR = 'Stockfish nije mogao da se učita u ovom pregledaču.';
  var NO_GAME = 'Ova partija još nije pripremljena za veb verziju. Otvori je u verziji na računaru.';
  var NO_DATA = 'Podaci nisu mogli da se učitaju. Proveri internet vezu, pa osveži stranicu.';
  var BAD_FEN = 'Neispravna pozicija.';
  var LS_KEY = 'sahtrener.training';

  /* ------------------------------------------------------------------ podaci iz data/ */
  var JSON_CACHE = {};
  var NEW_DATA = 'Stigli su novi podaci. Stranica se osvežava…';
  var META = null;             // obećanje za data/meta.json sa kojim je stranica učitana
  var lastCheck = 0;

  // meta.json se uvek čita sa mreže (bez keša pregledača): njegov "stamp" je oznaka izvoza.
  function fetchMeta() {
    return fetch('data/meta.json', { cache: 'no-store' }).then(function (r) {
      if (!r.ok) throw new Error(NO_DATA);
      return r.json();
    });
  }

  function meta() {
    if (!META) {
      var p = fetchMeta().catch(function () { if (META === p) META = null; return {}; });
      META = p;
      lastCheck = Date.now();
    }
    return META;
  }

  // Id partije je njen redni broj u listi, pa se posle svakog novog izvoza svi id-jevi pomere.
  // Ako je sajt u međuvremenu dobio nov izvoz, stara lista i novi fajlovi partija ne idu zajedno:
  // tada se stranica učitava iz početka. Vraća true ako je pokrenuto osvežavanje.
  function checkBuild(force) {
    if (!META) return Promise.resolve(false);
    if (!force && Date.now() - lastCheck < 60000) return Promise.resolve(false);
    lastCheck = Date.now();
    return Promise.all([META, fetchMeta()]).then(function (a) {
      var old = a[0] && a[0].stamp, now = a[1] && a[1].stamp;
      if (!old || !now || old === now) return false;
      try {                     // najviše jedno osvežavanje u pola minuta, da ne bude petlje
        var t = parseInt(window.sessionStorage.getItem('sahtrener.reload') || '0', 10);
        if (Date.now() - t < 30000) return false;
        window.sessionStorage.setItem('sahtrener.reload', String(Date.now()));
      } catch (e) { /* bez sessionStorage: osveži svejedno */ }
      JSON_CACHE = {};
      window.location.reload();
      return true;
    }, function () { return false; });   // nema mreže: ostaje ono što je učitano
  }

  function getJson(rel, keep) {
    if (keep && JSON_CACHE[rel]) return JSON_CACHE[rel];
    // ?v=<stamp> vezuje sve fajlove za jedan izvoz i zaobilazi keš pregledača posle novog izvoza
    var p = meta().then(function (m) {
      return fetch(m && m.stamp ? rel + '?v=' + encodeURIComponent(m.stamp) : rel);
    }).then(function (r) {
      if (!r.ok) { var e = new Error(NO_DATA); e.status = r.status; throw e; }
      return r.json();
    }, function () { var e = new Error(NO_DATA); e.status = 0; throw e; });
    if (keep) {
      JSON_CACHE[rel] = p;
      p.catch(function () { if (JSON_CACHE[rel] === p) delete JSON_CACHE[rel]; });
    }
    return p;
  }

  /* ------------------------------------------------------------------ ocene (isto kao chess_coach.py) */
  function winPct(cp) { return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1); }
  function r1(x) { return Math.round(x * 10) / 10; }

  // Ocena jedne linije u centipešacima. Motor daje ocenu iz ugla strane na potezu;
  // `flip` je true kad nam treba ugao igrača koji je upravo odigrao (score_cp sa pov = protivnik strane na potezu).
  function lineCp(l, flip) {
    var s = l.score;
    if (s.mate !== undefined) {
      var m = flip ? -s.mate : s.mate;
      return m > 0 ? 10000 - Math.abs(m) * 10 : -10000 + Math.abs(m) * 10;
    }
    return flip ? 0 - s.cp : s.cp;
  }

  function classify(drop, playedIsBest) {
    if (playedIsBest) return 'best';
    if (drop < 2) return 'excellent';
    if (drop < 5) return 'good';
    if (drop < 10) return 'inaccuracy';
    if (drop < 20) return 'mistake';
    return 'blunder';
  }

  /* ------------------------------------------------------------------ tabla: ono što python-chess daje sam */
  var NAMES = { p: 'pešak', n: 'skakač', b: 'lovac', r: 'top', q: 'dama', k: 'kralj' };
  var VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };          // explain.VAL (kralj 0)
  var SEE_VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 100 };    // viewer.SEE_VAL
  var GREAT_GAP = 20;
  var BRILLIANT_SAC = 2;
  var KNIGHT_D = [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]];
  var KING_D = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
  var PROMO_ORDER = { q: 0, r: 1, b: 2, n: 3 };

  function other(c) { return c === 'w' ? 'b' : 'w'; }
  function sqIdx(name) { return 'abcdefgh'.indexOf(name.charAt(0)) + 8 * (parseInt(name.charAt(1), 10) - 1); }
  function sqName(i) { return 'abcdefgh'.charAt(i & 7) + ((i >> 3) + 1); }

  // Chess objekat iz FEN-a; baca grešku za neispravan FEN.
  function loadFen(fen) {
    var ch = new Chess();
    if (!fen || !ch.load(fen)) throw new Error(BAD_FEN);
    return ch;
  }

  // Prosta tabla za brojanje napada: a[0..63] (a1 = 0, h8 = 63, kao u python-chess) i strana na potezu.
  function parseBoard(fen) {
    var parts = fen.split(' '), rows = parts[0].split('/'), a = new Array(64), i, j, f, ch, low;
    for (i = 0; i < 64; i++) a[i] = null;
    for (i = 0; i < 8 && i < rows.length; i++) {
      f = 0;
      for (j = 0; j < rows[i].length; j++) {
        ch = rows[i].charAt(j);
        if (ch >= '1' && ch <= '8') { f += parseInt(ch, 10); continue; }
        low = ch.toLowerCase();
        if (f < 8) a[(7 - i) * 8 + f] = { t: low, c: ch === low ? 'b' : 'w' };
        f++;
      }
    }
    return { a: a, turn: parts[1] === 'b' ? 'b' : 'w' };
  }

  function flipBoard(bd) { return { a: bd.a, turn: other(bd.turn) }; }

  // Polja sa kojih figure boje `color` napadaju polje sq (rastuće). Vezane figure se računaju,
  // isto kao u python-chess attackers(); uzimanje u prolazu se ne računa.
  function attackers(bd, color, sq) {
    var a = bd.a, out = [], f = sq & 7, r = sq >> 3, i, p, ff, rr, d, diag;
    function at(x, y) { return (x < 0 || x > 7 || y < 0 || y > 7) ? null : a[y * 8 + x]; }
    // pešaci: beli pešak napada red iznad sebe, pa napadač stoji red ispod polja
    rr = color === 'w' ? r - 1 : r + 1;
    for (i = -1; i <= 1; i += 2) {
      p = at(f + i, rr);
      if (p && p.c === color && p.t === 'p') out.push(rr * 8 + f + i);
    }
    for (i = 0; i < 8; i++) {
      ff = f + KNIGHT_D[i][0]; rr = r + KNIGHT_D[i][1];
      p = at(ff, rr);
      if (p && p.c === color && p.t === 'n') out.push(rr * 8 + ff);
    }
    for (i = 0; i < 8; i++) {
      d = KING_D[i];
      ff = f + d[0]; rr = r + d[1];
      p = at(ff, rr);
      if (p && p.c === color && p.t === 'k') out.push(rr * 8 + ff);
      // dalekometne figure u istom pravcu: do prve figure na liniji
      diag = d[0] !== 0 && d[1] !== 0;
      while (ff >= 0 && ff <= 7 && rr >= 0 && rr <= 7) {
        p = a[rr * 8 + ff];
        if (p) {
          if (p.c === color && (p.t === 'q' || p.t === (diag ? 'b' : 'r'))) out.push(rr * 8 + ff);
          break;
        }
        ff += d[0]; rr += d[1];
      }
    }
    out.sort(function (x, y) { return x - y; });
    return out;
  }

  // viewer.see: koliko materijala strana na potezu dobija nizom uzimanja na polju sq.
  function see(bd0, sq) {
    var b = { a: bd0.a.slice(), turn: bd0.turn };
    var target = b.a[sq];
    if (!target) return 0;
    var gains = [], val = SEE_VAL[target.t], att, pick, i, piece, res;
    for (;;) {
      att = attackers(b, b.turn, sq);
      if (!att.length) break;
      pick = att[0];
      for (i = 1; i < att.length; i++) if (SEE_VAL[b.a[att[i]].t] < SEE_VAL[b.a[pick].t]) pick = att[i];
      piece = b.a[pick];
      b.a[pick] = null;
      b.a[sq] = piece;
      if (piece.t === 'k' && attackers(b, other(b.turn), sq).length) break;  // kralj ne sme da uzme branjeno polje
      gains.push(val);
      val = SEE_VAL[piece.t];
      b.turn = other(b.turn);
    }
    res = 0;
    for (i = gains.length - 1; i >= 0; i--) res = Math.max(0, gains[i] - res);
    return res;
  }

  // explain.hanging: figure boje `color` (osim kralja) koje protivnik može da uzme sa dobitkom.
  function hanging(bd, color) {
    var out = [], sq, p, att, def, cheapest, i, t, v, why, name;
    for (sq = 63; sq >= 0; sq--) {                       // isti redosled kao piece_map(): od h8 ka a1
      p = bd.a[sq];
      if (!p || p.c !== color || p.t === 'k') continue;
      att = attackers(bd, other(color), sq);
      if (!att.length) continue;
      def = attackers(bd, color, sq);
      cheapest = 99;
      for (i = 0; i < att.length; i++) {
        t = bd.a[att[i]].t;
        v = t === 'k' ? 99 : VAL[t];
        if (v < cheapest) cheapest = v;
      }
      if (def.length && !(cheapest < VAL[p.t])) continue;
      if (!def.length) why = p.t === 'q' ? 'napadnuta, nebranjena' : 'napadnut, nebranjen';
      else why = p.t === 'q' ? 'napada je jeftinija figura' : 'napada ga jeftinija figura';
      name = sqName(sq);
      out.push({ sq: name, text: NAMES[p.t] + ' na ' + name + ' (' + why + ')' });
    }
    return out;
  }

  function isCapture(m) { return m.flags.indexOf('c') >= 0 || m.flags.indexOf('e') >= 0; }
  function isEnPassant(m) { return m.flags.indexOf('e') >= 0; }
  function moveUci(m) { return m.from + m.to + (m.promotion || ''); }
  function mvObj(uci) {
    var o = { from: uci.slice(0, 2), to: uci.slice(2, 4) };
    if (uci.length > 4) o.promotion = uci.charAt(4);
    return o;
  }

  // FEN kakav piše python-chess: polje za uzimanje u prolazu samo kad je to uzimanje stvarno moguće.
  // (chess.js 0.10.3 ga upisuje posle svakog dvokoraka, pa se ključevi knjige ne bi poklopili.)
  function pyFen(ch) {
    var f = ch.fen().split(' ');
    if (f[3] !== '-') {
      var ms = ch.moves({ verbose: true }), ep = false, i;
      for (i = 0; i < ms.length; i++) if (isEnPassant(ms[i])) { ep = true; break; }
      if (!ep) f[3] = '-';
    }
    return f.join(' ');
  }

  function fenKey(fen) { return fen.split(/\s+/).slice(0, 4).join(' '); }

  // has_insufficient_material iz python-chess, za jednu boju
  function insufficientSide(bd, color) {
    var own = 0, knights = false, bishops = false, anyPawn = false, anyKnight = false,
      bishopDark = false, bishopLight = false, oppOther = false, i, p;
    for (i = 0; i < 64; i++) {
      p = bd.a[i];
      if (!p) continue;
      if (p.t === 'p') anyPawn = true;
      if (p.t === 'n') anyKnight = true;
      if (p.t === 'b') { if (((i & 7) + (i >> 3)) % 2 === 0) bishopDark = true; else bishopLight = true; }
      if (p.c === color) {
        own++;
        if (p.t === 'p' || p.t === 'r' || p.t === 'q') return false;
        if (p.t === 'n') knights = true;
        if (p.t === 'b') bishops = true;
      } else if (p.t !== 'k' && p.t !== 'q') oppOther = true;
    }
    if (knights) return own <= 2 && !oppOther;
    if (bishops) return (!bishopDark || !bishopLight) && !anyPawn && !anyKnight;
    return true;
  }

  // Kraj partije kao board.outcome() u python-chess (bez ponavljanja pozicije: tabla se uvek pravi iz FEN-a).
  // Vraća null ili {kind, winner} u obliku koji daje viewer.over_text.
  function outcome(ch) {
    if (ch.in_checkmate()) return { kind: 'mate', winner: ch.turn() === 'w' ? 'black' : 'white' };
    var fen = ch.fen(), bd = parseBoard(fen);
    if (insufficientSide(bd, 'w') && insufficientSide(bd, 'b')) return { kind: 'draw', winner: null };
    if (ch.in_stalemate()) return { kind: 'stalemate', winner: null };
    if (parseInt(fen.split(' ')[4], 10) >= 150) return { kind: 'draw', winner: null };   // pravilo 75 poteza
    return null;
  }

  // Dozvoljeni potezi u redosledu u kom ih nabraja python-chess (da liste šahova i uzimanja budu iste).
  function legalSorted(ch) {
    var ms = ch.moves({ verbose: true }), inCheck = ch.in_check(), i, m, from, to, pr, k;
    for (i = 0; i < ms.length; i++) {
      m = ms[i];
      from = sqIdx(m.from); to = sqIdx(m.to);
      pr = m.promotion ? PROMO_ORDER[m.promotion] : 0;
      if (m.flags.indexOf('k') >= 0) k = [1, 0, 0, 0];
      else if (m.flags.indexOf('q') >= 0) k = [1, 1, 0, 0];
      else if (m.piece !== 'p') k = [inCheck && m.piece === 'k' ? -1 : 0, -from, -to, 0];
      else if (isEnPassant(m)) k = [5, -from, -to, 0];
      else if (m.flags.indexOf('c') >= 0) k = [2, -from, -to, pr];
      else if (m.flags.indexOf('b') >= 0) k = [4, -to, 0, 0];
      else k = [3, -to, pr, 0];
      m._k = k;
    }
    ms.sort(function (x, y) {
      for (var j = 0; j < 4; j++) if (x._k[j] !== y._k[j]) return x._k[j] - y._k[j];
      return 0;
    });
    return ms;
  }

  // Dozvoljen potez za dati UCI; promocija bez oznake figure znači damu (kao u viewer.try_move).
  function findLegal(ch, uci) {
    if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(uci || '')) return null;
    var from = uci.slice(0, 2), to = uci.slice(2, 4), pr = uci.slice(4) || null;
    var ms = ch.moves({ verbose: true }), queen = null, i, m;
    for (i = 0; i < ms.length; i++) {
      m = ms[i];
      if (m.from !== from || m.to !== to) continue;
      if ((m.promotion || null) === pr) return m;
      if (!pr && m.promotion === 'q') queen = m;
    }
    return queen;
  }

  // Potez zapisan u SAN-u (prvo strogo, pa popustljivo kao parse_san); vraća odigran potez ili null.
  function pushSan(ch, san) { return ch.move(san) || ch.move(san, { sloppy: true }); }

  // cc.san_line: prvih n poteza linije (UCI) u SAN-u
  function sanLine(fen, pv, n) {
    var ch = loadFen(fen), out = [], i, m;
    for (i = 0; i < pv.length && i < n; i++) {
      m = ch.move(mvObj(pv[i]));
      if (!m) break;
      out.push(m.san);
    }
    return out;
  }

  /* ------------------------------------------------------------------ Stockfish u Web Worker-u */
  var E = { w: null, ready: null, job: null, chain: Promise.resolve() };

  function engErr() { var e = new Error(ENGINE_ERR); e.engine = true; return e; }

  // Ugasi worker; sledeći poziv pokušava da ga pokrene iz početka.
  function engKill() {
    if (E.w) { try { E.w.terminate(); } catch (x) { /* već ugašen */ } }
    E.w = null;
    E.ready = null;
    var j = E.job;
    E.job = null;
    if (j) { clearTimeout(j.timer); j.reject(engErr()); }
  }

  function engLine(line) {
    var j = E.job;
    if (!j) return;
    var t = line.split(/\s+/), i;
    if (t[0] === 'info') {
      var k = 1, score = null, pv = null;
      for (i = 1; i < t.length; i++) {
        if (t[i] === 'multipv') { k = parseInt(t[i + 1], 10); i++; }
        else if (t[i] === 'score') {
          if (t[i + 1] === 'cp') score = { cp: parseInt(t[i + 2], 10) };
          else if (t[i + 1] === 'mate') score = { mate: parseInt(t[i + 2], 10) };
          i += 2;
        }
        else if (t[i] === 'pv') { pv = t.slice(i + 1); break; }
        else if (t[i] === 'string') break;
      }
      if (pv && pv.length && score && k >= 1) {
        // Kad vreme istekne usred dubine, Stockfish 10 za tu liniju pošalje samo početak varijante (jedan ili dva
        // poteza). Ako je to početak varijante koju već imamo za isti prvi potez, ostaje duža: ocena je nova,
        // a nastavak je onaj iz prethodne dubine. Bez ovoga „Odgovor protivnika“ i linije uživo ostanu bez nastavka.
        var old = j.pvs[pv[0]];
        if (old && old.length > pv.length && old.slice(0, pv.length).join(' ') === pv.join(' ')) pv = old;
        else j.pvs[pv[0]] = pv;
        j.lines[k] = { score: score, pv: pv };   // pamti se poslednja po broju linije
      }
    } else if (t[0] === 'bestmove') {
      clearTimeout(j.timer);
      E.job = null;
      var ks = Object.keys(j.lines).map(Number).sort(function (x, y) { return x - y; });
      var out = ks.map(function (n) { return j.lines[n]; });
      // bez ijedne "info" linije nema ocene: lista ostaje prazna (pozivalac javlja grešku, kao viewer.pov_cp).
      // Sam potez se pamti posebno, samo za bota, kome ocena ne treba.
      if (t[1] && t[1] !== '(none)') out.best = t[1];
      if (E.w) E.w.postMessage('setoption name MultiPV value 1');   // vrati podrazumevanu vrednost
      j.resolve(out);
    }
  }

  function engStart() {
    if (E.ready) return E.ready;
    var p = new Promise(function (resolve, reject) {
      var w, done = false, timer;
      try {
        w = new Worker(typeof WebAssembly === 'object' ? 'vendor/stockfish.wasm.js' : 'vendor/stockfish.js');
      } catch (x) { reject(engErr()); return; }
      E.w = w;
      // ako .wasm ne stigne, worker samo ćuti; zato čekamo "uciok" najviše 45 s
      timer = setTimeout(function () {
        if (done) return;
        done = true;
        if (E.w === w) engKill(); else { try { w.terminate(); } catch (x) { /* nema veze */ } }
        reject(engErr());
      }, 45000);
      w.onmessage = function (ev) {
        var lines = String(ev.data).split('\n'), i, line;
        for (i = 0; i < lines.length; i++) {
          line = lines[i].trim();
          if (!line) continue;
          if (!done) {
            if (line === 'uciok') {
              done = true;
              clearTimeout(timer);
              // Stockfish 10 podrazumevano ima Contempt 24: strani na potezu dodaje oko četvrt pešaka.
              // Pozicija pre poteza (ja na potezu) i posle poteza (protivnik na potezu) tada se ne mere istim
              // merilom, pa i najbolji potez „gubi“ 5 do 7%. Sa 0 su obe ocene uporedive (kao kod Stockfish-a 19).
              w.postMessage('setoption name Contempt value 0');
              w.postMessage('setoption name Analysis Contempt value Off');
              resolve();
            }
            continue;
          }
          engLine(line);
        }
      };
      w.onerror = function (ev) {
        if (ev && ev.preventDefault) ev.preventDefault();
        var first = !done;
        done = true;
        clearTimeout(timer);
        if (E.w === w) engKill();
        if (first) reject(engErr());
      };
      w.postMessage('uci');
    });
    E.ready = p;
    p.catch(function () { if (E.ready === p) E.ready = null; });
    return p;
  }

  // Jedna pretraga. Vraća linije poređane po multipv: [{score: {cp} | {mate}, pv: [uci, ...]}, ...].
  // Pretrage idu jedna po jedna (red čekanja), kao pod ENGINE_LOCK u viewer.py.
  function analyse(fen, ms, multipv) {
    ms = Math.max(50, ms | 0);
    var n = Math.max(1, multipv | 0);
    function run() {
      return engStart().then(function () {
        return new Promise(function (resolve, reject) {
          if (!E.w) { reject(engErr()); return; }
          var j = { lines: {}, pvs: {}, resolve: resolve, reject: reject, timer: null };
          E.job = j;
          j.timer = setTimeout(function () { if (E.job === j) engKill(); }, ms + 20000);
          E.w.postMessage('setoption name MultiPV value ' + n);
          E.w.postMessage('position fen ' + fen);
          E.w.postMessage('go movetime ' + ms);
        });
      });
    }
    var p = E.chain.then(run, run);
    E.chain = p.catch(function () { /* greška ide pozivaocu, red čekanja ide dalje */ });
    return p;
  }

  /* ------------------------------------------------------------------ ! i !! (viewer.special_class) */
  // viewer.sacrifice: koliko materijala igrač daje potezom m; `reply` je najbolji odgovor protivnika (UCI ili null).
  function sacrifice(fen, bd, m, uci, reply) {
    var me = bd.turn, to = sqIdx(m.to), taken = 0;
    if (isEnPassant(m)) taken = 1;
    else if (isCapture(m)) taken = SEE_VAL[bd.a[to].t];
    var ch = loadFen(fen);
    ch.move(mvObj(uci));
    if (outcome(ch)) return 0;
    var b = parseBoard(ch.fen()), best = 0;
    // 1) figura koja je odigrala ostaje da se uzme
    if (m.piece !== 'p' && m.piece !== 'k') best = see(b, to) - taken;
    // 2) ostavio je drugu figuru da visi, a protivnik je stvarno uzima u najboljoj varijanti
    if (reply) {
      var rt = sqIdx(reply.slice(2, 4));
      if (rt !== to) {
        var p = b.a[rt];
        if (p && p.c === me && p.t !== 'p' && p.t !== 'k') {
          var before = see(flipBoard(bd), rt);            // da li je visila i pre poteza
          best = Math.max(best, see(b, rt) - taken - before);
        }
      }
    }
    return Math.max(0, best);
  }

  // 'brilliant', 'great' ili null. `ch` i `bd` su pozicija pre poteza, `lines` multipv linije za nju.
  function specialClass(fen, ch, bd, m, uci, lines, winAfter, prevUci) {
    if (ch.moves().length < 2 || !lines.length) return null;
    var wins = [], i, l;
    for (i = 0; i < lines.length; i++) {
      l = lines[i];
      if (l.pv && l.pv.length) wins.push([l.pv[0], winPct(lineCp(l, false))]);
    }
    if (!wins.length) return null;
    var played = null, alt = null;
    for (i = 0; i < wins.length; i++) {
      if (wins[i][0] === uci) { if (played === null) played = wins[i][1]; }
      else if (alt === null || wins[i][1] > alt) alt = wins[i][1];
    }
    if (played === null) played = winAfter;
    if (wins[0][1] - played >= 2) return null;             // nije (skoro) najbolji potez
    var reply = null;
    for (i = 0; i < lines.length; i++) {
      l = lines[i];
      if (l.pv && l.pv.length && l.pv[0] === uci) { if (l.pv.length > 1) reply = l.pv[1]; break; }
    }
    var sac = sacrifice(fen, bd, m, uci, reply);
    if (sac >= BRILLIANT_SAC && winAfter >= 50 && (alt === null || alt < 90)) return 'brilliant';
    if (alt === null || played - alt < GREAT_GAP || wins[0][0] !== uci) return null;
    // ne računaj očigledne poteze: bežanje kraljem iz šaha, sklanjanje napadnute figure,
    // povratno uzimanje i uzimanje figure koja visi
    if (ch.in_check() && m.piece === 'k') return null;
    if (see(flipBoard(bd), sqIdx(m.from)) >= 2) return null;
    if (prevUci && isCapture(m) && m.to === prevUci.slice(2, 4)) return null;
    if (isCapture(m) && !isEnPassant(m) && see(bd, sqIdx(m.to)) >= 2) return null;
    return 'great';
  }

  /* ------------------------------------------------------------------ /api/try, /api/eval, /api/facts */
  async function tryMove(fen, uciIn) {
    var ch = loadFen(fen);
    var m = findLegal(ch, uciIn);
    if (!m) return { legal: false };
    var uci = moveUci(m), bd0 = parseBoard(fen), mover = bd0.turn;
    var lines = await analyse(fen, 600, 2);
    if (!lines.length) throw engErr();
    var bestPv = lines[0].pv, bestCp = lineCp(lines[0], false);
    var bestLine = sanLine(fen, bestPv, 6);
    var playedBest = bestPv[0] === uci;
    var ch2 = loadFen(fen);
    ch2.move(mvObj(uci));
    var fenAfter = pyFen(ch2), over = outcome(ch2), afterCp, reply;
    if (over) {
      afterCp = over.winner ? 10000 : 0;
      reply = '';
    } else {
      var after = await analyse(fenAfter, 600, 1);
      if (!after.length) throw engErr();
      afterCp = lineCp(after[0], true);
      reply = sanLine(fenAfter, after[0].pv, 4).join(' ');
    }
    var drop = Math.max(0, winPct(bestCp) - winPct(afterCp));
    var special = drop < 2 ? specialClass(fen, ch, bd0, m, uci, lines, winPct(afterCp), null) : null;
    return {
      legal: true, san: m.san, uci: uci, best_uci: bestPv[0] || null,
      best_san: bestLine.length ? bestLine[0] : null, best_line: bestLine.join(' '), reply: reply,
      win_after: r1(winPct(afterCp)), win_best: r1(winPct(bestCp)),
      drop: r1(drop), cls: special || classify(drop, playedBest),
      hangs_after: hanging(parseBoard(fenAfter), mover)
    };
  }

  async function liveEval(fen, ms, multipv) {
    var ch = loadFen(fen);
    if (outcome(ch)) return { over: true, lines: [] };
    var infos = await analyse(fen, ms, multipv);
    if (!infos.length) throw engErr();
    return {
      over: false,
      lines: infos.map(function (inf) {
        var cp = lineCp(inf, false), line = sanLine(fen, inf.pv, 7);
        return { uci: inf.pv[0] || null, san: line.length ? line[0] : null, line: line.join(' '), cp: cp, win: r1(winPct(cp)) };
      })
    };
  }

  // Kontrolna lista za igrača na potezu: šta meni preti, šta njemu visi, šahovi i uzimanja.
  function facts(fen) {
    var ch = loadFen(fen), bd = parseBoard(fen), me = bd.turn;
    var ms = legalSorted(ch), checks = [], caps = [], i, m;
    for (i = 0; i < ms.length; i++) {
      m = ms[i];
      if (/[+#]$/.test(m.san)) checks.push(m.san);
      else if (isCapture(m)) caps.push(m.san);
    }
    return {
      turn: me, in_check: ch.in_check(),
      threats_to_me: hanging(bd, me), hanging_for_him: hanging(bd, other(me)),
      checks: checks.slice(0, 10), captures: caps.slice(0, 10), legal: ms.length
    };
  }

  /* ------------------------------------------------------------------ bot za vežbanje otvaranja */
  // nivo -> [broj kandidata, „temperatura“ u % šanse za pobedu]
  var BOT_LEVELS = { easy: [8, 20.0], mid: [5, 7.0], hard: [1, 0.0] };

  function weighted(items, weights) {
    var total = 0, i, r;
    for (i = 0; i < weights.length; i++) total += weights[i];
    r = Math.random() * total;
    for (i = 0; i < items.length; i++) {
      r -= weights[i];
      if (r < 0) return items[i];
    }
    return items[items.length - 1];
  }

  // trener.bot_book_move: potez iz izabrane partije (pref), pa iz svih partija otvaranja, pa iz uzorne linije.
  // Vraća [potez, izvor, broj partija] ili null.
  function bookMove(op, fen, pref) {
    var key = fenKey(fen), b, i, m, san;
    function legal(s) { return pushSan(loadFen(fen), s); }
    if (pref.length) {
      b = new Chess();
      for (i = 0; i < pref.length; i++) {
        if (fenKey(pyFen(b)) === key) { m = legal(pref[i]); return m ? [m, 'game', 1] : null; }
        if (!pushSan(b, pref[i])) break;
      }
    }
    var c = op.book && op.book[key];
    if (c) {
      var sans = Object.keys(c);
      if (sans.length) {
        san = weighted(sans, sans.map(function (s) { return c[s]; }));
        m = legal(san);
        if (m) return [m, 'book', c[san]];
      }
    }
    var ls = op.line_sans || [];
    if (ls.length) {
      b = new Chess();
      for (i = 0; i < ls.length; i++) {
        if (fenKey(pyFen(b)) === key) { m = legal(ls[i]); return m ? [m, 'line', 0] : null; }
        if (!pushSan(b, ls[i])) break;
      }
    }
    return null;
  }

  async function botEngineMove(fen, level) {
    var lv = BOT_LEVELS[level] || BOT_LEVELS.easy, n = lv[0], temp = lv[1];
    var infos = await analyse(fen, 300, n), cands = [], i, c;
    for (i = 0; i < infos.length; i++) {
      if (infos[i].pv && infos[i].pv.length) cands.push([infos[i].pv[0], winPct(lineCp(infos[i], false))]);
    }
    if (!cands.length) {
      if (infos.best) return infos.best;
      throw engErr();
    }
    if (n === 1 || cands.length === 1) return cands[0][0];
    var top = cands[0][1];
    // mat u jednom potezu bot ne propušta ni na najlakšem nivou
    for (i = 0; i < cands.length; i++) {
      c = loadFen(fen);
      if (c.move(mvObj(cands[i][0])) && c.in_checkmate()) return cands[i][0];
    }
    return weighted(cands.map(function (x) { return x[0]; }),
      cands.map(function (x) { return Math.exp(-(top - x[1]) / temp); }));
  }

  // Tvoj potez (ako ga ima) dobija ocenu, pa bot odgovara: iz knjige tvojih partija ili Stockfish-om.
  async function botTurn(q) {
    var oid = q.get('id') || '', fen = q.get('fen'), uci = q.get('uci') || '', level = q.get('level') || 'easy';
    var pref = (q.get('pref') || '').split(/\s+/).filter(Boolean);
    var op;
    try { op = await getJson('data/opening/' + encodeURIComponent(oid) + '.json', true); }
    catch (e) { return { error: e.status === 404 ? 'nepoznato otvaranje' : NO_DATA }; }
    var out = { legal: true, you: null }, ch = loadFen(fen);
    if (uci) {
      var r = await tryMove(fen, uci);
      if (!r.legal) return { legal: false };
      out.you = r;
      ch.move(mvObj(r.uci));
      out.fen_mid = pyFen(ch);
    }
    out.over = outcome(ch);
    if (out.over) { out.fen = pyFen(ch); return out; }
    var cur = pyFen(ch), bk = bookMove(op, cur, pref), mv, src, cnt;
    if (bk) { mv = bk[0]; src = bk[1]; cnt = bk[2]; }
    else {
      mv = findLegal(ch, await botEngineMove(cur, level));
      if (!mv) throw engErr();
      src = 'engine'; cnt = 0;
    }
    var played = ch.move(mvObj(moveUci(mv)));
    if (!played) throw engErr();
    out.bot = { uci: moveUci(played), san: played.san, src: src, n: cnt };
    out.fen = pyFen(ch);
    out.over = outcome(ch);
    return out;
  }

  /* ------------------------------------------------------------------ trening (ponavljanje sa razmakom) */
  var MEM = { cards: {} };     // rezerva kad localStorage ne radi (privatni režim)

  function loadTrain() {
    try {
      var s = window.localStorage.getItem(LS_KEY);
      if (s) {
        var j = JSON.parse(s);
        if (j && j.cards && typeof j.cards === 'object') MEM = j;
      }
    } catch (e) { /* ostaje ono što je u memoriji */ }
    return MEM;
  }

  var askedPersist = false;

  function saveTrain(st) {
    MEM = st;
    try { window.localStorage.setItem(LS_KEY, JSON.stringify(st)); } catch (e) { /* samo u memoriji */ }
    // zamoli pregledač da ne briše podatke sajta (Safari u kartici inače briše posle 7 dana bez posete)
    if (!askedPersist) {
      askedPersist = true;
      try {
        if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function () { /* nije dozvoljeno */ });
      } catch (e) { /* stariji pregledač */ }
    }
  }

  // Da li je sajt otvoren kao instalirana aplikacija (početni ekran / Dock)? Samo tada Safari trajno čuva napredak.
  function installed() {
    try {
      return window.navigator.standalone === true ||
        (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches);
    } catch (e) { return false; }
  }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function isoDate(d) { return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
  function todayIso() { return isoDate(new Date()); }                 // lokalni datum, kao date.today()
  function plusDays(n) { var d = new Date(); return isoDate(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)); }

  function trainData() { return getJson('data/train.json', true); }

  function deckIndex(T) {
    if (!T._by) {
      var by = {}, i;
      for (i = 0; i < T.cards.length; i++) by[T.cards[i].key] = T.cards[i];
      T._by = by;
    }
    return T._by;
  }

  // trener.train_stats
  function trainStats(T, st) {
    var today = todayIso(), by = {}, order = [], seen = 0, learned = 0, due = 0, tod = 0, todOk = 0, newToday = 0;
    T.cards.forEach(function (card) {
      var c = st.cards[card.key];
      if (!c) return;
      seen++;
      if (c.step >= 3) learned++;
      if (c.due <= today) due++;
      if (c.last === today) { tod++; if (c.last_ok) todOk++; }
      if (c.first === today) newToday++;
      var k = card.motif || 'positional';
      if (!by[k]) { by[k] = [0, 0]; order.push(k); }
      by[k][0] += c.ok || 0;
      by[k][1] += (c.ok || 0) + (c.fail || 0);
    });
    var titles = T.titles || {};
    var motifs = order.filter(function (k) { return by[k][1] > 0; }).map(function (k) {
      return { key: k, title: titles[k] || k, ok: by[k][0], n: by[k][1] };
    });
    motifs.sort(function (a, b) { return a.ok / a.n - b.ok / b.n; });
    // store_hint: trener.js tada u Treningu pokaže savet da se aplikacija instalira
    return { total: T.cards.length, seen: seen, learned: learned, due: due, today: tod, today_ok: todOk,
             new_today: newToday, motifs: motifs, store_hint: !installed() };
  }

  // trener.train_next
  async function trainNext(extra) {
    var T = await trainData(), st = loadTrain(), today = todayIso(), by = deckIndex(T);
    var stats = trainStats(T, st), dueKey = null, dueDate = null, nextDue = null, newLeft = 0, k, c;
    var keys = Object.keys(st.cards).sort();
    for (var i = 0; i < keys.length; i++) {
      k = keys[i]; c = st.cards[k];
      if (!by[k]) continue;
      if (nextDue === null || c.due < nextDue) nextDue = c.due;
      if (c.due <= today && (dueDate === null || c.due < dueDate)) { dueDate = c.due; dueKey = k; }
    }
    if (dueKey !== null) return { card: Object.assign({}, by[dueKey].card, { kind: 'due' }), stats: stats };
    if (stats.new_today < (T.new_per_day || 8) || extra) {
      var foc = T.focus || null;
      var fresh = T.cards.filter(function (x) { return !st.cards[x.key]; });
      var rank = function (x) { return (x.recent && (x.motif || 'positional') === foc) ? 0 : 1; };
      fresh.sort(function (a, b) {
        return (rank(a) - rank(b)) || ((b.end_time || 0) - (a.end_time || 0)) || (a.i - b.i);
      });
      if (fresh.length) return { card: Object.assign({}, fresh[0].card, { kind: 'new' }), stats: stats };
    }
    T.cards.forEach(function (x) { if (!st.cards[x.key]) newLeft++; });
    return { card: null, stats: stats, next_due: nextDue, new_left: newLeft };
  }

  // trener.train_record: upiši rezultat i zakaži sledeće ponavljanje; vraća za koliko dana se pozicija vraća.
  function trainRecord(T, key, ok) {
    var st = loadTrain(), today = todayIso(), steps = T.steps || [1, 3, 7, 21, 60];
    var c = st.cards[key];
    if (c && c.last === today && c.locked === today) return c.days;   // danas je već ocenjena
    if (!c) c = { step: ok ? 2 : 0, ok: 0, fail: 0, first: today };
    else c.step = ok ? Math.min((c.step || 0) + 1, steps.length - 1) : 0;
    if (ok) c.ok = (c.ok || 0) + 1; else c.fail = (c.fail || 0) + 1;
    c.days = steps[c.step];
    c.due = plusDays(c.days);
    c.last = today;
    c.last_ok = !!ok;
    c.locked = today;
    st.cards[key] = c;
    saveTrain(st);
    return c.days;
  }

  async function trainAnswer(q) {
    var T = await trainData(), key = q.get('key'), card = deckIndex(T)[key];
    if (!card) return { error: 'Ova pozicija više nije u treningu. Osveži stranicu.' };
    var r = null, ok = false;
    if (q.get('giveup') !== '1') {
      r = await tryMove(card.card.fen, q.get('uci') || '');
      if (!r.legal) return { legal: false };
      // Rešenje kartice je iz dublje analize na računaru (Stockfish 19). Stockfish 10 u pregledaču je slabiji
      // i za 0,6 s ponekad ne vidi istu grešku (na proveri: 1 od 20 pozicija). Zato za dva poteza koja kartica
      // već zna važe njeni brojevi: potez iz partije je greška, a najbolji potez je tačan odgovor.
      var s = card.solution || {};
      if (s.uci && r.uci === s.uci && s.drop >= 5) {
        r.drop = s.drop;
        r.cls = classify(s.drop, false);
        if (s.win_after !== undefined) r.win_after = s.win_after;
        if (s.win_before !== undefined) r.win_best = s.win_before;
      } else if (s.best_uci && r.uci === s.best_uci && r.drop >= 5) {
        r.drop = 0;
        r.cls = 'best';
        r.win_after = r.win_best;
      }
      ok = r.drop < 5;
    }
    var days = trainRecord(T, key, ok);
    return { legal: true, ok: ok, 'try': r, solution: card.solution, days: days, stats: trainStats(T, loadTrain()) };
  }

  /* ------------------------------------------------------------------ rutiranje */
  async function route(path) {
    var qi = path.indexOf('?');
    var name = qi < 0 ? path : path.slice(0, qi);
    var q = new URLSearchParams(qi < 0 ? '' : path.slice(qi + 1));
    switch (name) {
      case '/api/games':
        return getJson('data/games.json', true);
      case '/api/game':
        if (await checkBuild(false)) return { error: NEW_DATA };
        try { return await getJson('data/game/' + encodeURIComponent(q.get('id')) + '.json', false); }
        catch (e) { return { error: e.status === 404 ? NO_GAME : NO_DATA }; }
      case '/api/brilliant':
        return Object.assign({}, await getJson('data/brilliant.json', true), { scanning: false });
      case '/api/openings':
        return getJson('data/openings.json', true);
      case '/api/opening':
        return getJson('data/opening/' + encodeURIComponent(q.get('id')) + '.json', true);
      case '/api/habits': {
        var h = await getJson('data/habits.json', true);
        try { h = Object.assign({}, h, { train: trainStats(await trainData(), loadTrain()) }); }
        catch (e) { /* ostaje brojka iz izvoza */ }
        return h;
      }
      case '/api/train/next':
        return trainNext(q.get('extra') === '1');
      case '/api/train/answer':
        return trainAnswer(q);
      case '/api/eval':
        return liveEval(q.get('fen'), parseInt(q.get('ms') || '1500', 10) || 1500, parseInt(q.get('multipv') || '3', 10) || 3);
      case '/api/try':
        return tryMove(q.get('fen'), q.get('uci') || '');
      case '/api/facts':
        return facts(q.get('fen'));
      case '/api/bot':
        return botTurn(q);
      case '/api/refresh':
        return { error: 'Nove partije se dodaju u verziji na računaru.' };
      default:
        return { error: 'not found' };
    }
  }

  window.STATIC_API = {
    get: function (path) {
      return route(String(path)).catch(function (e) {
        return { error: e && e.message ? e.message : String(e) };
      });
    }
  };

  /* ------------------------------------------------------------------ dugme „Učitaj nove partije“ */
  // U veb verziji nema povlačenja sa chess.com: dugme se sakriva, a umesto njega piše datum podataka.
  function setupUi() {
    var btn = document.getElementById('bRefresh'), msg = document.getElementById('refMsg');
    if (btn) btn.style.display = 'none';
    if (!msg) return;
    meta().then(function (m) {
      var d = String(m && m.built || '').split('-');
      var when = d.length === 3 ? ' · podaci od ' + parseInt(d[2], 10) + '.' + parseInt(d[1], 10) + '.' + d[0] + '.' : '.';
      msg.textContent = 'Veb verzija' + when + ' Nove partije dodaj na računaru.';
    }, function () {
      msg.textContent = 'Veb verzija. Nove partije dodaj na računaru.';
    });
  }
  // Instalirana aplikacija se ne učitava iznova kad se vrati iz pozadine: tada proveri da li ima novih podataka.
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'visible') checkBuild(false); });
  window.addEventListener('pageshow', function (ev) { if (ev.persisted) checkBuild(true); });

  if (document.getElementById('bRefresh')) setupUi();
  else document.addEventListener('DOMContentLoaded', setupUi);
})();
