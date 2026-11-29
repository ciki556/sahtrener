#!/bin/bash
# Pokreće pregledač partija na Mac-u (dvoklik). Zatvori ovaj prozor da ga ugasiš.
cd "$(dirname "$0")"
echo "Pokrećem pregled partija sa Stockfish-om..."
python3 viewer.py
