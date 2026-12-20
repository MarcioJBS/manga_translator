import logging
import sys
from pathlib import Path

from config import CONFIG
from translator import MangaTranslator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

if len(sys.argv) < 2:
    print("Uso: python teste_paginas.py pagina1.jpg [pagina2.jpg ...]")
    sys.exit(1)

keys = [
    k.strip()
    for k in CONFIG.keys_file.read_text(encoding="utf-8").splitlines()
    if k.strip()
]

translator = MangaTranslator(api_keys=keys)
saida = Path("teste_saida")
saida.mkdir(exist_ok=True)

for arg in sys.argv[1:]:
    origem = Path(arg)
    destino = saida / origem.name
    print(f"\n=== {origem.name} ===")
    n = translator.translate_page(origem, destino)
    print(f"{n} bloco(s) -> {destino}")