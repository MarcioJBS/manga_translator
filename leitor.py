"""Leitor dos capítulos traduzidos: um servidor local que abre no navegador.

Lê capitulos_baixados/<mangá>/Cap N/{originais,traduzidas_ptbr} e mostra a biblioteca,
a página de cada mangá e o leitor. Só atende o próprio computador (127.0.0.1).

    python leitor.py            # abre http://127.0.0.1:8765
"""
from __future__ import annotations

import json
import os
import subprocess
import logging
import mimetypes
import re
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

RAIZ = Path(__file__).resolve().parent
BIBLIOTECA = RAIZ / "capitulos_baixados"
ESTATICOS = RAIZ / "leitor_web"
PORTA = 8765
IMAGENS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
INFO_ARQUIVO = "info.json"          # opcional: título, descrição, tags, autor
CAPAS = ("capa.jpg", "capa.png", "capa.webp")
_NUMERO_CAP = re.compile(r"(\d+(?:\.\d+)?)")
# Navegadores que abrem uma janela de app (sem abas nem barra de endereço)
_NAVEGADORES_APP = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
)

log = logging.getLogger("leitor")


def _numero(cap: Path) -> float:
    m = _NUMERO_CAP.search(cap.name)
    return float(m.group(1)) if m else float("inf")


def _imagens(pasta: Path) -> list[str]:
    if not pasta.is_dir():
        return []
    return sorted(p.name for p in pasta.iterdir() if p.suffix.lower() in IMAGENS)


def _capitulos(manga: Path) -> list[dict]:
    caps = [c for c in manga.iterdir() if c.is_dir() and (c / "originais").is_dir()]
    lista = []
    for cap in sorted(caps, key=_numero):
        originais = _imagens(cap / "originais")
        traduzidas = set(_imagens(cap / "traduzidas_ptbr"))
        lista.append({
            "nome": cap.name,
            "numero": _numero(cap),
            "paginas": [{"arquivo": n, "traduzida": n in traduzidas} for n in originais],
            "total": len(originais),
            "traduzidas": sum(1 for n in originais if n in traduzidas),
        })
    return lista


def _info(manga: Path) -> dict:
    arquivo = manga / INFO_ARQUIVO
    if not arquivo.is_file():
        return {}
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("info.json inválido em %s: %s", manga.name, e)
        return {}
    return dados if isinstance(dados, dict) else {}


def _capa(manga: Path, caps: list[dict]) -> str | None:
    for nome in CAPAS:
        if (manga / nome).is_file():
            return f"{manga.name}/{nome}"
    for cap in caps:
        if cap["paginas"]:
            return f"{manga.name}/{cap['nome']}/originais/{cap['paginas'][0]['arquivo']}"
    return None


def resumo_manga(manga: Path, com_paginas: bool = False) -> dict:
    caps = _capitulos(manga)
    info = _info(manga)
    if not com_paginas:
        caps = [{k: v for k, v in c.items() if k != "paginas"} for c in caps]
    return {
        "id": manga.name,
        "titulo": info.get("titulo") or manga.name,
        "titulo_original": info.get("titulo_original", ""),
        "autor": info.get("autor", ""),
        "descricao": info.get("descricao", ""),
        "tags": [t for t in info.get("tags", []) if isinstance(t, str)],
        "ano": info.get("ano", ""),
        "status": info.get("status", ""),
        "capa": _capa(manga, caps if com_paginas else _capitulos(manga)),
        "capitulos": caps,
    }


def listar_mangas() -> list[dict]:
    if not BIBLIOTECA.is_dir():
        return []
    mangas = [m for m in BIBLIOTECA.iterdir() if m.is_dir() and not m.name.startswith(".")]
    return [resumo_manga(m) for m in sorted(mangas, key=lambda m: m.name.lower())]


def caminho_seguro(relativo: str) -> Path | None:
    """Arquivo de imagem dentro da biblioteca, ou None (bloqueia ../ e afins)."""
    alvo = (BIBLIOTECA / relativo).resolve()
    if not alvo.is_relative_to(BIBLIOTECA.resolve()) or alvo.suffix.lower() not in IMAGENS:
        return None
    return alvo if alvo.is_file() else None


def manga_seguro(nome: str) -> Path | None:
    alvo = (BIBLIOTECA / nome).resolve()
    if alvo.parent != BIBLIOTECA.resolve() or not alvo.is_dir():
        return None
    return alvo


class Leitor(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ESTATICOS), **kwargs)

    def log_message(self, formato, *args):  # sem uma linha por imagem no terminal
        log.debug(formato, *args)

    def do_GET(self):
        rota = unquote(urlparse(self.path).path)
        try:
            if rota == "/api/mangas":
                return self._json(listar_mangas())
            if rota.startswith("/api/manga/"):
                manga = manga_seguro(rota[len("/api/manga/"):])
                if manga is None:
                    return self.send_error(HTTPStatus.NOT_FOUND, "Manga nao encontrado")
                return self._json(resumo_manga(manga, com_paginas=True))
            if rota.startswith("/img/"):
                return self._imagem(rota[len("/img/"):])
        except OSError as e:
            log.error("Erro lendo %s: %s", rota, e)
            return self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "Erro lendo a pasta")
        return super().do_GET()

    def _json(self, dados) -> None:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _imagem(self, relativo: str) -> None:
        arquivo = caminho_seguro(relativo)
        if arquivo is None:
            return self.send_error(HTTPStatus.NOT_FOUND, "Imagem nao encontrada")
        corpo = arquivo.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(arquivo.name)[0] or "image/jpeg")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def abrir_janela(url: str) -> None:
    """Abre o leitor numa janela própria; sem Edge/Chrome, numa aba do navegador padrão."""
    for modelo in _NAVEGADORES_APP:
        exe = Path(os.path.expandvars(modelo))
        if exe.is_file():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--window-size=1400,900"])
                return
            except OSError as e:
                log.warning("Não abriu %s: %s", exe.name, e)
    webbrowser.open(url)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    numeros = [a for a in sys.argv[1:] if a.isdigit()]
    porta = int(numeros[0]) if numeros else PORTA
    abrir = "--sem-navegador" not in sys.argv
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Leitor)
    url = f"http://127.0.0.1:{porta}/"
    log.info("Tobi Manga's aberto em %s  (feche esta janela para sair)", url)
    if abrir:
        threading.Timer(0.5, abrir_janela, args=(url,)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        log.info("Fechando o leitor.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
