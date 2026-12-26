"""Leitor dos capítulos traduzidos: um servidor local que abre no navegador.

Lê capitulos_baixados/<mangá>/Cap N/{originais,traduzidas_ptbr} (ou páginas soltas em Cap N) e mostra a biblioteca,
a página de cada mangá e o leitor. Só atende o próprio computador (127.0.0.1).

    python leitor.py            # abre http://127.0.0.1:8765
"""
from __future__ import annotations

import functools
import gzip
import hashlib
import json
import os
import subprocess
import logging
import mimetypes
import re
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import catalogo
import conta_api
import cdn
import fila_downloads as filas
from hosts import HOSTS
import memoria_mangadex as memoria
import miniaturas
import novidades
import ocultos
import online
import paginacao
import tarefas
from mangadex_conta import ContaMangaDex, ErroConta
from mangadex_dl import API_BASE, API_TIMEOUT

RAIZ = Path(__file__).resolve().parent
BIBLIOTECA = RAIZ.parent / "capitulos_baixados"   # compartilhada com o tradutor
ESTATICOS = RAIZ / "leitor_web"
MINIATURAS = RAIZ / "cache_miniaturas"
PAGINAS = RAIZ / "cache_paginas"   # páginas do leitor convertidas para AVIF
mimetypes.add_type("image/avif", ".avif")   # o Windows nem sempre conhece
mimetypes.add_type("image/webp", ".webp")
PORTA = 8765
IMAGENS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
INFO_ARQUIVO = "info.json"          # opcional: título, descrição, tags, autor
CAPAS = filas.CAPAS
_NUMERO_CAP = re.compile(r"(\d+(?:\.\d+)?)")
# Navegadores que abrem uma janela de app (sem abas nem barra de endereço)
_NAVEGADORES_APP = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
)

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_ACAO_DOWNLOAD = re.compile(r"^/api/downloads/([^/]+)/(reiniciar|pausar|remover)$")
_ROTAS_POST = ("/api/mangadex/baixar", "/api/downloads", "/api/novidades/verificar", "/api/novidades/baixar", "/api/traduzir",
               "/api/hosts/baixar", "/api/ocultos")
CABECALHO_APP = "X-Tobi"            # pedidos que mudam algo precisam dele (barra outros sites)
CORPO_MAXIMO = 32_768               # a lista de capítulos a traduzir é o maior pedido
HOSTS_LOCAIS = ("127.0.0.1", "localhost", "::1")
_FILTROS_LISTA = ("status", "demografia", "idiomas", "classificacao", "tags", "excluir")

log = logging.getLogger("leitor")
CONTA = ContaMangaDex()
FILA_IMAGENS = tarefas.Fila("imagens", trabalhadores=2)
FILA_MANGADEX = tarefas.Fila("mangadex")   # um só: os dois trabalhos gravam em dados_usuario/
SEGUIDOS_VALIDADE_S = 600
FILA_INDICE = tarefas.Fila("indice")
INDICE: dict[Path, dict] = {}              # pasta do mangá -> capa e capítulos, para não reler o disco
PAGINAS_ADIANTE = 4                        # convertidas antes de você chegar nelas
TEXTOS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
COMPRIMIR_A_PARTIR = 256                   # menor que isso o Gzip não compensa
RECENTE_NS = 2_000_000_000                 # mexido há menos que isso: a data ainda não é confiável


def _numero(cap: Path) -> float:
    m = _NUMERO_CAP.search(cap.name)
    return float(m.group(1)) if m else float("inf")


@functools.lru_cache(maxsize=8192)
def _listar_imagens(pasta: Path, mudou_em: int) -> tuple[str, ...]:
    """A data da pasta muda quando entra ou sai arquivo, e faz parte da chave do cache."""
    return tuple(sorted(p.name for p in pasta.iterdir() if p.suffix.lower() in IMAGENS))


def _recente(mudou_em: int) -> bool:
    """O Windows pode não mudar a data entre duas gravações seguidas (um download em curso)."""
    return time.time_ns() - mudou_em < RECENTE_NS


def _imagens_ou_nada(pasta: Path) -> list[str] | None:
    """As imagens da pasta, ou None se ela não existe. Uma só consulta ao disco quando já está em cache."""
    try:
        mudou_em = pasta.stat().st_mtime_ns
        listar = _listar_imagens.__wrapped__ if _recente(mudou_em) else _listar_imagens
        return list(listar(pasta, mudou_em))
    except (FileNotFoundError, NotADirectoryError):
        return None


def _imagens(pasta: Path) -> list[str]:
    return _imagens_ou_nada(pasta) or []


def _capitulos(manga: Path) -> list[dict]:
    with os.scandir(manga) as itens:   # já diz o que é pasta, sem perguntar ao disco um por um
        pastas = sorted((manga / i.name for i in itens if i.is_dir()), key=_numero)
    lista = []
    for cap in pastas:
        originais = _imagens_ou_nada(cap / "originais")
        if originais is None:
            # Capítulo já em português, com as páginas soltas na pasta do capítulo
            soltas = _imagens(cap)
            if soltas:
                lista.append({
                    "nome": cap.name, "numero": _numero(cap), "solta": True,
                    "paginas": [{"arquivo": n, "traduzida": True, "solta": True} for n in soltas],
                    "total": len(soltas), "traduzidas": len(soltas),
                })
            continue
        traduzidas = set(_imagens(cap / "traduzidas_ptbr"))
        lista.append({
            "nome": cap.name,
            "numero": _numero(cap),
            "paginas": [{"arquivo": n, "traduzida": n in traduzidas} for n in originais],
            "total": len(originais),
            "traduzidas": sum(1 for n in originais if n in traduzidas),
        })
    return lista


@functools.lru_cache(maxsize=4096)
def _ler_info(arquivo: Path, mudou_em: int, tamanho: int) -> dict:
    """Lido uma vez por versão do arquivo. Falha de leitura (OSError) sobe e não fica no cache."""
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except ValueError as e:
        log.warning("info.json inválido em %s: %s", arquivo.parent.name, e)
        return {}
    return dados if isinstance(dados, dict) else {}


def _info(manga: Path) -> dict:
    arquivo = manga / INFO_ARQUIVO
    try:
        dados = arquivo.stat()
        ler = _ler_info.__wrapped__ if _recente(dados.st_mtime_ns) else _ler_info
        return ler(arquivo, dados.st_mtime_ns, dados.st_size)
    except FileNotFoundError:
        return {}
    except OSError as e:
        log.warning("Não li o info.json de %s: %s", manga.name, e)
        return {}


def _capa(manga: Path, caps: list[dict]) -> str | None:
    for nome in CAPAS:
        if (manga / nome).is_file():
            return f"{manga.name}/{nome}"
    for cap in caps:
        if cap["paginas"]:
            pasta = "" if cap.get("solta") else "originais/"
            return f"{manga.name}/{cap['nome']}/{pasta}{cap['paginas'][0]['arquivo']}"
    return None


def dados_do_manga(manga: Path) -> dict:
    """O que se sabe sem abrir os capítulos: é o bastante para buscar, filtrar e ordenar."""
    info = _info(manga)
    return {
        "id": manga.name,
        "titulo": info.get("titulo") or manga.name,
        "titulo_original": info.get("titulo_original", ""),
        "autor": info.get("autor", ""),
        "descricao": info.get("descricao", ""),
        "tags": [t for t in info.get("tags", []) if isinstance(t, str)],
        "ano": info.get("ano", ""),
        "status": info.get("status", ""),
        "mangadex_id": info.get("mangadex_id", ""),
    }


def resumo_manga(manga: Path, com_paginas: bool = False) -> dict:
    caps = _capitulos(manga)
    capa = _capa(manga, caps)   # antes de tirar as páginas, para não ler as pastas de novo
    if not com_paginas:
        caps = [{k: v for k, v in c.items() if k != "paginas"} for c in caps]
    return {**dados_do_manga(manga), "capa": capa, "capitulos": caps}


def _pastas_de_mangas() -> list[Path]:
    if not BIBLIOTECA.is_dir():
        return []
    mangas = [m for m in BIBLIOTECA.iterdir() if m.is_dir() and not m.name.startswith(".")]
    return sorted(mangas, key=lambda m: m.name.lower())


def indexar(manga: Path) -> dict:
    resumo = resumo_manga(manga)
    INDICE[manga] = {"capa": resumo["capa"], "capitulos": resumo["capitulos"]}
    return resumo


def resumo_indexado(manga: Path) -> dict:
    """O resumo com os capítulos tirados do índice; título, tags e afins são sempre os atuais."""
    guardado = INDICE.get(manga)
    return indexar(manga) if guardado is None else {**dados_do_manga(manga), **guardado}


def reindexar() -> None:
    pastas = _pastas_de_mangas()
    for sumiu in set(INDICE) - set(pastas):
        INDICE.pop(sumiu, None)
    for manga in pastas:
        try:
            indexar(manga)
        except OSError as e:   # um mangá travado ou apagado no meio não segura os outros
            log.warning("Não atualizei o índice de %s: %s", manga.name, e)
            INDICE.pop(manga, None)


def atualizar_indice() -> None:
    """Em segundo plano: quem pediu a lista já recebeu a resposta do índice."""
    FILA_INDICE.enfileirar("biblioteca", reindexar)


def _pastas_visiveis() -> list[Path]:
    escondidos = ocultos.ids()
    return [m for m in _pastas_de_mangas() if m.name not in escondidos]


def listar_mangas(todos: bool = False) -> list[dict]:
    """todos: inclui os ocultos (as conquistas contam tudo o que foi lido)."""
    mangas = [resumo_indexado(m) for m in (_pastas_de_mangas() if todos else _pastas_visiveis())]
    atualizar_indice()
    return mangas


def pagina_de_mangas(consulta: dict) -> dict:
    """Os capítulos vêm do índice, e só de quem aparece na página (ou de todos, no filtro por tradução)."""
    pastas = {m.name: m for m in _pastas_visiveis()}
    pagina = paginacao.pagina_mangas([dados_do_manga(m) for m in pastas.values()], consulta,
                                     detalhar=lambda ficha: resumo_indexado(pastas[ficha["id"]]))
    atualizar_indice()
    return pagina


def mangas_para_ocultar() -> list[dict]:
    """A aba escondida: todos os mangás baixados, marcando os ocultos."""
    escondidos = ocultos.ids()
    return [{**m, "oculto": m["id"] in escondidos} for m in listar_mangas(todos=True)]


def sem_ocultos(itens: list[dict], e_oculto: Callable[[dict, ocultos.Escondidos], bool]) -> list[dict]:
    escondidos = ocultos.escondidos(BIBLIOTECA)
    return [i for i in itens if not e_oculto(i, escondidos)]


def _novidade_oculta(item: dict, e: ocultos.Escondidos) -> bool:
    chave = item["chave"]
    return (item.get("pasta") in e.pastas or chave.removeprefix("md:") in e.mangadex
            or chave.replace(":", "~", 1) in e.downloads or e.tem_titulo(item.get("titulo")))


def _download_oculto(download: dict, e: ocultos.Escondidos) -> bool:
    return (download.get("pasta") in e.pastas or download["id"] in e.mangadex | e.downloads
            or e.tem_titulo(download.get("titulo")))


def novidades_visiveis() -> dict:
    dados = novidades.resumo()
    return {**dados, "itens": sem_ocultos(dados["itens"], _novidade_oculta)}


def downloads_visiveis() -> dict:
    return {grupo: sem_ocultos(itens, _download_oculto) for grupo, itens in filas.listar().items()}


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


def locais_por_mangadex() -> dict[str, str]:
    """mangadex_id -> pasta local, pelo info.json de cada mangá baixado."""
    if not BIBLIOTECA.is_dir():
        return {}
    locais = {}
    for manga in BIBLIOTECA.iterdir():
        mid = _info(manga).get("mangadex_id") if manga.is_dir() else None
        if mid:
            locais[mid] = manga.name
    return locais


def _erro_da_fila(chave: str) -> str:
    erro = FILA_MANGADEX.erro(chave)
    return f"{erro} Mostrando a cópia salva." if erro else ""


def historico_do_mangadex(sincronizar: bool, todos: bool = False) -> dict:
    """A cópia salva na hora; a sincronização com o MangaDex vai para a fila."""
    if sincronizar and CONTA.configurada():
        FILA_MANGADEX.enfileirar("historico", lambda: memoria.sincronizar_historico(CONTA))
    # perguntar ANTES de ler: se terminar no meio, a tela consulta mais uma vez em vez de parar com dado velho
    sincronizando = FILA_MANGADEX.pendente("historico")
    dados = {**memoria.historico(CONTA, False), "erro": _erro_da_fila("historico"),
             "sincronizando": sincronizando}
    if todos:
        return dados
    return {**dados, "itens": sem_ocultos(dados["itens"], lambda h, e:
                                          h.get("manga_id") in e.mangadex or e.tem_titulo(h.get("manga_titulo")))}


def seguidos_do_mangadex(atualizar: bool) -> dict:
    """Seguidos salvos em dados_usuario; a consulta à conta (e as capas novas) vai para a fila."""
    if CONTA.configurada():
        idade = FILA_MANGADEX.idade("seguidos")
        # "Atualizar" tem chave própria: não se perde se a consulta automática já estiver na fila
        chave = "seguidos-atualizar" if atualizar else "seguidos"
        if atualizar or idade is None or idade > SEGUIDOS_VALIDADE_S:
            FILA_MANGADEX.enfileirar(chave, lambda: memoria.salvar_seguidos(CONTA, CONTA.seguidos(atualizar)))
    sincronizando = FILA_MANGADEX.pendente("seguidos") or FILA_MANGADEX.pendente("seguidos-atualizar")
    mangas = sem_ocultos(memoria.ler_seguidos(), lambda m, e:
                         m["mangadex_id"] in e.mangadex or e.tem_titulo(m.get("titulo")))
    if not CONTA.configurada() and not mangas:
        return {"configurado": False, "mangas": []}
    locais = locais_por_mangadex()
    return {"configurado": CONTA.configurada(), 
            "erro": _erro_da_fila("seguidos-atualizar") or _erro_da_fila("seguidos"),
            "sincronizando": sincronizando, "mangas": [
                {**m, "local": locais.get(m["mangadex_id"]), "na_fila": filas.na_fila(m["mangadex_id"])}
                for m in mangas]}


def versao_leve(arquivo: Path, cache: Path, converter) -> Path:
    """A versão em cache, se houver; senão o original agora, com a conversão na fila."""
    leve = miniaturas.pronta(arquivo, cache)
    if leve is None:
        FILA_IMAGENS.enfileirar(f"{cache}|{arquivo}", lambda: converter(arquivo, cache))
    return leve or arquivo


def adiantar_paginas(arquivo: Path) -> None:
    irmas = _imagens(arquivo.parent)
    posicao = irmas.index(arquivo.name) if arquivo.name in irmas else len(irmas)
    for nome in irmas[posicao + 1:posicao + 1 + PAGINAS_ADIANTE]:
        proxima = arquivo.parent / nome
        if proxima.suffix.lower() not in miniaturas.JA_LEVES:
            versao_leve(proxima, PAGINAS, miniaturas.pagina)


def _filtros(consulta: dict) -> dict:
    """Os campos da busca avançada que vieram no endereço."""
    filtros = {nome: consulta[nome] for nome in _FILTROS_LISTA if nome in consulta}
    filtros.update({nome: consulta[nome][0] for nome in ("ordem", "ano") if nome in consulta})
    return filtros


def _inteiro(consulta: dict, nome: str) -> int:
    """Número da consulta; -1 (que não existe em lugar nenhum) quando falta ou não é número."""
    valor = consulta.get(nome, [""])[0]
    return int(valor) if valor.isdecimal() else -1


class Leitor(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ESTATICOS), **kwargs)

    def end_headers(self):
        # arquivos do app (html/js/css): o navegador confere se mudaram a cada abertura
        if "Cache-Control" not in "".join(h.decode("latin-1") for h in getattr(self, "_headers_buffer", [])):
            self.send_header("Cache-Control", "no-cache")
        # nenhuma página pode mostrar o app dentro dela (cliques roubados)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        super().end_headers()

    def log_message(self, formato, *args):  # sem uma linha por imagem no terminal
        log.debug(formato, *args)

    def _capa_mangadex(self, consulta: dict) -> None:
        achada = HOSTS["mangadex"].capa(consulta.get("id", [""])[0], consulta.get("arq", [""])[0])
        if achada is None:
            return self.send_error(HTTPStatus.NOT_FOUND, "Capa indisponivel")
        conteudo, tipo = achada
        self._enviar(conteudo, tipo, {"Cache-Control": "max-age=86400", "X-Content-Type-Options": "nosniff"})

    def _imagem_online(self, codigo: str, consulta: dict) -> None:
        achada = online.imagem(codigo, consulta.get("id", [""])[0],
                               _inteiro(consulta, "cap"), _inteiro(consulta, "n"))
        if achada is None:
            return self.send_error(HTTPStatus.NOT_FOUND, "Pagina indisponivel")
        conteudo, tipo = achada
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(conteudo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, max-age=600")
        self.end_headers()
        self.wfile.write(conteudo)

    def do_HEAD(self):
        if not self._de_casa():
            return self.send_error(HTTPStatus.FORBIDDEN, "Pedido de fora do app")
        return super().do_HEAD()

    def do_GET(self):
        if not self._de_casa():   # vale para tudo: outro site não lê a biblioteca nem o histórico
            return self.send_error(HTTPStatus.FORBIDDEN, "Pedido de fora do app")
        rota = unquote(urlparse(self.path).path)
        consulta = parse_qs(urlparse(self.path).query)
        paginado = "pagina" in consulta   # sem "pagina", a lista vem inteira (conquistas, Parecidos)
        try:
            if rota in ("/", "/index.html"):
                return self._inicio()
            if rota == "/api/mangas":
                return self._json(pagina_de_mangas(consulta) if paginado
                                  else listar_mangas(consulta.get("todos") == ["1"]))
            if rota == "/api/ocultos":
                return self._json(mangas_para_ocultar())
            if rota in conta_api.ROTAS_GET:
                return self._json(conta_api.consultar(rota, self._sessao()))
            if rota == "/api/hosts":
                return self._json(catalogo.listar_hosts())
            if rota == "/api/visiveis":
                return self._json(catalogo.visiveis(consulta.get("obra", []), consulta.get("titulo", [])))
            if rota.startswith("/api/obra-host/"):
                return self._json(catalogo.detalhes(rota[len("/api/obra-host/"):],
                                                    consulta.get("id", [""])[0]))
            if rota.startswith("/api/genero/"):
                pagina = consulta.get("pagina", ["1"])[0]
                return self._json(catalogo.genero(rota[len("/api/genero/"):], consulta.get("chave", [""])[0],
                                                  int(pagina) if pagina.isdecimal() else 1))
            if rota.startswith("/api/online/"):
                return self._json(online.capitulo(rota[len("/api/online/"):], consulta.get("id", [""])[0],
                                                  _inteiro(consulta, "cap")))
            if rota == "/img-capa/mangadex":
                return self._capa_mangadex(consulta)
            if rota.startswith("/img-online/"):
                return self._imagem_online(rota[len("/img-online/"):], consulta)
            if rota.startswith("/api/hosts/"):
                pagina = consulta.get("pagina", ["1"])[0]
                return self._json(catalogo.buscar(rota[len("/api/hosts/"):],
                                                  int(pagina) if pagina.isdecimal() else 1,
                                                  consulta.get("busca", [""])[0], _filtros(consulta)))
            if rota.startswith("/api/manga/"):
                manga = manga_seguro(rota[len("/api/manga/"):])
                if manga is None:
                    return self.send_error(HTTPStatus.NOT_FOUND, "Manga nao encontrado")
                return self._json(resumo_manga(manga, com_paginas=True))
            if rota.startswith("/capa/"):
                return self._capa(rota[len("/capa/"):])
            if rota.startswith("/img/"):
                return self._imagem(rota[len("/img/"):])
            if rota == "/api/mangadex/historico":
                dados = historico_do_mangadex(consulta.get("sincronizar") == ["1"], consulta.get("todos") == ["1"])
                return self._json(paginacao.pagina_historico(dados, locais_por_mangadex(), consulta)
                                  if paginado else dados)
            if rota.startswith("/capa-md/") and rota.endswith(".jpg"):
                capa = memoria.caminho_capa(rota[len("/capa-md/"):-len(".jpg")])
                if capa is None or not capa.is_file():
                    return self.send_error(HTTPStatus.NOT_FOUND)
                return self._arquivo(capa)
            if rota == "/api/downloads":
                return self._json(downloads_visiveis())
            if rota.startswith("/api/downloads/"):
                dados = filas.detalhe(rota[len("/api/downloads/"):])
                if dados is None:
                    return self.send_error(HTTPStatus.NOT_FOUND, "Download nao encontrado")
                return self._json(dados)
            if rota == "/api/novidades":
                return self._json(novidades_visiveis())
            if rota == "/api/mangadex/seguidos":
                dados = seguidos_do_mangadex(consulta.get("atualizar") == ["1"])
                return self._json(paginacao.pagina_seguidos(dados, consulta) if paginado else dados)
        except OSError as e:
            log.error("Erro lendo %s: %s", rota, e)
            return self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "Erro lendo a pasta")
        estatico = Path(self.translate_path(self.path))   # o translate_path já barra ../
        if estatico.suffix in TEXTOS and estatico.is_file():
            return self._texto(estatico.read_bytes(), TEXTOS[estatico.suffix])
        return super().do_GET()

    def do_POST(self):
        rota = unquote(urlparse(self.path).path)
        acao = _ACAO_DOWNLOAD.match(rota)
        da_conta = rota in conta_api.ROTAS_POST
        if rota not in _ROTAS_POST and not acao and not da_conta:
            return self.send_error(HTTPStatus.NOT_FOUND)
        if self.headers.get(CABECALHO_APP) != "1" or not self._de_casa():
            return self.send_error(HTTPStatus.FORBIDDEN, "Pedido de fora do app")
        if acao:
            executar = {"reiniciar": filas.reiniciar, "pausar": filas.pausar, "remover": filas.remover}
            return self._json(executar[acao.group(2)](acao.group(1)))
        if rota == "/api/novidades/verificar":
            return self._json(novidades.verificar_agora())
        try:
            tamanho = min(int(self.headers.get("Content-Length", 0)), CORPO_MAXIMO)
            corpo = json.loads(self.rfile.read(tamanho) or b"{}")
        except ValueError:
            corpo = {}
        if not isinstance(corpo, dict):
            corpo = {}
        if da_conta:
            dados, novo = conta_api.executar(rota, corpo, self._sessao())
            return self._json(dados, {} if novo is None else {"Set-Cookie": conta_api.cookie(novo)})
        if rota == "/api/ocultos":
            manga_id, oculto = corpo.get("id"), corpo.get("oculto")
            manga = manga_seguro(manga_id) if isinstance(manga_id, str) else None
            if manga is None or not isinstance(oculto, bool):
                return self.send_error(HTTPStatus.BAD_REQUEST, "pedido invalido")
            ocultos.mudar(manga.name, oculto)
            return self._json({"ok": True})
        if rota == "/api/traduzir":
            obra, caps = corpo.get("id"), corpo.get("caps")
            if not isinstance(obra, str) or not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
                return self.send_error(HTTPStatus.BAD_REQUEST, "pedido invalido")
            return self._json(filas.iniciar_traducao(obra, caps))
        if rota == "/api/hosts/baixar":
            host, obra = corpo.get("host"), corpo.get("id")
            if not isinstance(host, str) or not isinstance(obra, str):
                return self.send_error(HTTPStatus.BAD_REQUEST, "pedido invalido")
            return self._json(catalogo.baixar(host, obra))
        if rota == "/api/novidades/baixar":
            chave = corpo.get("chave", "")
            return self._json(novidades.baixar(chave) if isinstance(chave, str)
                              else {"ok": False, "mensagem": "Pedido inválido."})
        # /api/downloads recebe o link colado na janela; /api/mangadex/baixar recebe só o id
        if rota == "/api/downloads":
            modo = corpo.get("modo", "pt-br")
            return self._json(filas.iniciar_link(str(corpo.get("link", "")), modo if isinstance(modo, str) else "pt-br"))
        manga_id = corpo.get("id", "")
        if not isinstance(manga_id, str) or not _UUID.match(manga_id):
            return self.send_error(HTTPStatus.BAD_REQUEST, "id invalido")
        return self._json(filas.iniciar(manga_id, "auto"))

    def _de_casa(self) -> bool:
        """Recusa nomes de outros sites apontados para este computador (DNS rebinding)."""
        return urlparse(f"//{self.headers.get('Host', '')}").hostname in HOSTS_LOCAIS

    def _sessao(self) -> str | None:
        return conta_api.codigo_do_cookie(self.headers.get("Cookie"))

    def _json(self, dados, extras: dict | None = None) -> None:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        corpo, compressao = self._comprimir(corpo)
        self._enviar(corpo, "application/json; charset=utf-8", {**compressao, **(extras or {}), "Cache-Control": "no-store"})

    def _texto(self, corpo: bytes, tipo: str) -> None:
        """HTML, JS e CSS: comprimidos, e com ETag para o navegador não baixar de novo."""
        corpo, compressao = self._comprimir(corpo)
        etag = f'"{hashlib.sha1(corpo).hexdigest()}"'
        cabecalhos = {**compressao, "ETag": etag, "Cache-Control": "no-cache"}
        if self.headers.get("If-None-Match") == etag:
            return self._nao_mudou(etag)
        self._enviar(corpo, f"{tipo}; charset=utf-8", cabecalhos)

    def _comprimir(self, corpo: bytes) -> tuple[bytes, dict]:
        aceita = "gzip" in self.headers.get("Accept-Encoding", "")
        if not aceita or len(corpo) < COMPRIMIR_A_PARTIR:
            return corpo, {"Vary": "Accept-Encoding"}
        return gzip.compress(corpo, compresslevel=6, mtime=0), {   # mtime fixo: mesmo ETag sempre
            "Vary": "Accept-Encoding", "Content-Encoding": "gzip"}

    def _nao_mudou(self, etag: str) -> None:
        self.send_response(HTTPStatus.NOT_MODIFIED)
        self.send_header("ETag", etag)
        self.end_headers()

    def _enviar(self, corpo: bytes, tipo: str, cabecalhos: dict) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", tipo)
        for nome, valor in cabecalhos.items():
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _imagem(self, relativo: str) -> None:
        arquivo = caminho_seguro(relativo)
        if arquivo is None:
            return self.send_error(HTTPStatus.NOT_FOUND, "Imagem nao encontrada")
        if arquivo.suffix.lower() in miniaturas.JA_LEVES:
            return self._arquivo(arquivo)
        leve = versao_leve(arquivo, PAGINAS, miniaturas.pagina)
        adiantar_paginas(arquivo)
        return self._arquivo(leve)

    def _capa(self, relativo: str) -> None:
        arquivo = caminho_seguro(relativo)
        if arquivo is None:
            return self.send_error(HTTPStatus.NOT_FOUND, "Imagem nao encontrada")
        return self._arquivo(versao_leve(arquivo, MINIATURAS, miniaturas.gerar))

    def _inicio(self) -> None:
        self._texto(cdn.pagina_inicial(ESTATICOS, cdn.CONFIG_CDN), TEXTOS[".html"])

    def _arquivo(self, arquivo: Path) -> None:
        dados = arquivo.stat()
        etag = f'"{dados.st_mtime_ns:x}-{dados.st_size:x}"'
        if self.headers.get("If-None-Match") == etag:   # o navegador já tem essa imagem
            return self._nao_mudou(etag)
        # imagem já é comprimida: passar Gzip nela só gastaria tempo
        self._enviar(arquivo.read_bytes(), mimetypes.guess_type(arquivo.name)[0] or "image/jpeg",
                     {"Cache-Control": "no-cache", "ETag": etag})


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


class Servidor(ThreadingHTTPServer):
    # No Windows, "reusar o endereço" deixa duas cópias do app ouvirem a mesma porta, e a mais
    # antiga (talvez com código velho) continua respondendo.
    allow_reuse_address = sys.platform != "win32"


def main() -> None:
    if sys.stdout is None:  # rodando por pythonw (sem console): registra em arquivo
        (Path(__file__).parent / "logs").mkdir(exist_ok=True)
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                            filename=Path(__file__).parent / "logs" / "leitor.log", encoding="utf-8")
    else:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
    numeros = [a for a in sys.argv[1:] if a.isdigit()]
    porta = int(numeros[0]) if numeros else PORTA
    abrir = "--sem-navegador" not in sys.argv
    url = f"http://127.0.0.1:{porta}/"
    try:
        servidor = Servidor(("127.0.0.1", porta), Leitor)
    except OSError:
        # porta ocupada: o Tobi Manga's já está rodando, então só abre outra janela
        log.info("Tobi Manga's já estava aberto em %s", url)
        if abrir:
            abrir_janela(url)
        return
    log.info("Tobi Manga's aberto em %s  (feche esta janela para sair)", url)
    if abrir:
        threading.Timer(0.5, abrir_janela, args=(url,)).start()
    atualizar_indice()                   # o Início já abre com os capítulos prontos
    novidades.iniciar_agendador(CONTA)   # ao abrir e depois a cada 6 h
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        log.info("Fechando o leitor.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
