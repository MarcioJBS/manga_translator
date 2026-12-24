"""JS e CSS do app por um CDN (jsDelivr, a partir do repositório público), com os locais de reserva.

Publicar: faça commit e push, depois rode `python app/cdn.py`. Ele confere se o CDN entrega exatamente
os arquivos deste computador e grava app/cdn.json. Se algum arquivo local mudar, o app volta
sozinho para os locais. Imagens e dados nunca passam pelo CDN.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ESTATICOS = RAIZ / "leitor_web"
CONFIG_CDN = RAIZ / "cdn.json"
MODELO = "https://cdn.jsdelivr.net/gh/MarcioJBS/manga_translator@{commit}/app/leitor_web/"


def _arquivos(pasta: Path) -> list[Path]:
    return sorted([*pasta.glob("*.js"), *pasta.glob("*.css")])


def _conteudo(dados: bytes) -> bytes:
    return dados.replace(b"\r\n", b"\n")   # o Git no Windows troca o fim de linha


def impressao(pasta: Path) -> str:
    resumo = hashlib.sha256()
    for arquivo in _arquivos(pasta):
        resumo.update(arquivo.name.encode("utf-8") + b"\0" + _conteudo(arquivo.read_bytes()))
    return resumo.hexdigest()


def pagina_inicial(pasta: Path, config: Path) -> bytes:
    pagina = (pasta / "index.html").read_bytes()
    try:
        dados = json.loads(config.read_text(encoding="utf-8"))
        base, publicada = dados["base"], dados["impressao"]
    except (OSError, ValueError, KeyError, TypeError):
        return pagina
    seguro = isinstance(base, str) and base.startswith("https://") and not set(base) & set('"\'<> ')
    if not seguro or publicada != impressao(pasta):
        return pagina
    b = base.encode("utf-8")
    return (pagina
            .replace(b'href="estilo.css"',
                     b'href="' + b + b'estilo.css" onerror="this.onerror=null;this.href=\'/estilo.css\'"')
            .replace(b'src="app.js"', b'src="' + b + b'app.js" onerror="import(\'/app.js\')"'))


def publicar() -> int:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=RAIZ, text=True).strip()
    base = MODELO.format(commit=commit)
    for arquivo in _arquivos(ESTATICOS):
        try:
            with urllib.request.urlopen(base + arquivo.name, timeout=30) as resposta:
                remoto = resposta.read()
        except OSError as e:
            print(f"O CDN não entregou {arquivo.name} ({e}). Já fez o push deste commit?")
            return 1
        if _conteudo(remoto) != _conteudo(arquivo.read_bytes()):
            print(f"{arquivo.name} está diferente do publicado. Faça commit e push antes.")
            return 1
    CONFIG_CDN.write_text(json.dumps({"base": base, "impressao": impressao(ESTATICOS)}), encoding="utf-8")
    print(f"CDN ligado: {base}")
    return 0


if __name__ == "__main__":
    sys.exit(publicar())
