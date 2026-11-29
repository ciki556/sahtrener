# Šah trener – kako da pokreneš

Lični šahovski trener: povuče partije sa chess.com, analizira ih Stockfishom i na svakih 10 novih
partija napravi izveštaj o obrascima grešaka (na srpskom).

## 1. Instalacija (jednom)
1. Raspakuj ZIP u neki folder (npr. Documents).
2. Instaliraj Python 3.10+ sa python.org (štikliraj "Add Python to PATH").
3. U tom folderu otvori terminal i pokreni:

       pip install -r requirements.txt

4. Instaliraj Claude Code (desktop aplikacija ili `claude` u terminalu) i otvori OVAJ folder u njemu.
   Claude automatski pročita `CLAUDE.md` i zna ceo radni tok.

Stockfish (Windows 64-bit) je već u `stockfish/`. Na Mac/Linux skini svoj sa stockfishchess.org i
promeni `ENGINE_PATH` u `chess_coach.py`.

## 2. Korišćenje
U Claude Code napiši: **"napravi novi izveštaj"**. Ako ima 10+ novih partija, Claude ih analizira
(oko 3 minuta) i napravi `report.html`. Otvori ga u browseru.

Ručno (bez Claudea):

    python chess_coach.py status      # koliko ima novih partija
    python chess_coach.py analyze 10  # analiza
    python chess_coach.py dump        # ispis za pisanje izveštaja
    python build_report.py            # pravi report.html

Pregled partija korak po korak: dvoklik na `pokreni_pregled.bat` (Windows) ili `pokreni_pregled.command`
(Mac), pa http://localhost:8765.

U pregledaču, pored partija i Finalne analize, postoje:
- **Trening**: rešavaš pozicije u kojima si napravio grubu grešku. Pogrešne se vraćaju posle 1, 3 i 7 dana.
- **Otvaranja**: za svako otvaranje koje srećeš, šta protivnik hoće, tvoj plan i linija koju vežbaš na tabli.
- **Navike**: jedan fokus za sledećih 10 partija, vrste grešaka kroz vreme i navike (tempo, nizovi poraza, brzina).
- **Brojač !!** gore desno: koliko si takvih poteza odigrao na celom nalogu. Klik pokazuje listu.
- **Pitaj trenera**: pitanje o poziciji običnim rečima. Koristi tvoju Claude pretplatu preko Claude Code-a,
  bez API ključa i bez dodatne naplate. Pre prve upotrebe jednom pokreni `prijava_trener.command` i prijavi
  se u browseru.

## 3. Veb verzija (Safari, telefon, bez pokretanja programa)
Ista aplikacija radi i kao obična veb stranica sa GitHub-a: https://ciki556.github.io/sahtrener/

- Otvori adresu u Safariju. Na iPhone-u: Share → **Add to Home Screen**. Na Mac-u: File → **Add to Dock**.
  Tada se otvara kao posebna aplikacija, bez adresne trake.
- Stockfish radi u samom pregledaču (verzija 10, manja i sporija od one na računaru), pa rade i
  Trening, Otvaranja sa botom, Navike i isprobavanje poteza na tabli.
- **Pitaj trenera ne radi u veb verziji**, jer koristi tvoju Claude pretplatu na računaru.
- Napredak u Treningu se čuva u pregledaču na tom uređaju (nije isti na telefonu i na računaru).
- Veb verzija prikazuje partije koje su bile analizirane u trenutku objave. Da dodaš nove, u verziji na
  računaru otvori **Partije** i klikni **⬆ Analiziraj i objavi na veb**. To povuče nove partije, analizira
  ih, napravi veb verziju i pošalje je na GitHub (oko pola minuta po novoj partiji). Isto ručno:

      python3 export_static.py --analyze   # analizira nove partije i pravi folder docs/
      git add -A && git commit -m "Nove partije" && git push

  Folder `docs/` je cela veb verzija. `export_static.py` ga svaki put pravi iznova iz `viewer.html`,
  `trener.js`, `trener.css`, `static_api.js` i podataka u `data/`.
- Na GitHub-u jednom uključi: Settings → Pages → Branch `main`, folder `/docs`.

## 4. Ako ti treba za SVOJ chess.com nalog
1. U `chess_coach.py` promeni `USERNAME = "..."` (malim slovima).
2. Obriši sadržaj foldera `data/` i `reports/` (to su tuđe partije i izveštaji).
3. U `CLAUDE.md` zameni korisničko ime u naslovu.
