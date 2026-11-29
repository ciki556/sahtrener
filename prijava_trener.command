#!/bin/bash
# Jednokratna prijava za "Pitaj trenera": povezuje Claude Code sa tvojom Claude pretplatom (bez API ključa).
cd "$(dirname "$0")"
BIN="$(python3 -c 'import trener; print(trener.claude_bin() or "")')"
if [ -z "$BIN" ]; then
  echo "Nisam našao Claude Code. Instaliraj Claude desktop aplikaciju ili Claude Code, pa pokreni ovo ponovo."
  read -r -p "Pritisni Enter za izlaz."
  exit 1
fi
echo "Otvaram prijavu u browseru. Prijavi se svojim Claude nalogom (pretplata)."
"$BIN" auth login --claudeai
echo
"$BIN" auth status
read -r -p "Gotovo. Pritisni Enter da zatvoriš prozor."
