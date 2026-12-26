"""Catálogo dos hosts para a tela Hosts: busca no site escolhido e inicia o download."""
from __future__ import annotations

import logging
import threading
import time
from urllib.parse import unquote, urljoin, urlparse

import fila_downloads as filas
import ocultos
from baixar_host import BIBLIOTECA, nome_de_pasta
from hosts import HOSTS, Detalhe, ErroHost, Host, Obra, id_valido
from hosts.base import eh_adulto
from mangadex_dl import safe_name
from mangadex_info import CAPAS_URL, STATUS_PT

PAGINA_MAXIMA = 500
BUSCA_MAXIMA = 100      # caracteres do termo enviado ao site

log = logging.getLogger("leitor")


def listar_hosts() -> list[dict]:
    return [{"codigo": codigo, "nome": h.nome, "url": h.url} for codigo, h in HOSTS.items()]


def _capa(host: Host, endereco: str) -> str:
    if not endereco:
        return ""
    completo = urljoin(host.url + "/", endereco)
    if completo.startswith(CAPAS_URL + "/"):   # o MangaDex só entrega a capa ao app (ver leitor.py)
        obra_id, _, arquivo = completo.removeprefix(CAPAS_URL + "/").partition("/")
        return f"/img-capa/mangadex?id={obra_id}&arq={arquivo}"
    return completo if urlparse(completo).scheme in ("http", "https") else ""


def _cartao(host: Host, codigo: str, obra: Obra) -> dict:
    # o MangaDex é baixado pelo baixar_serie.py, que dá outro nome à pasta e usa só o UUID na fila
    mangadex = codigo == "mangadex"
    pasta = safe_name(obra.base or obra.titulo) if mangadex else nome_de_pasta(obra.titulo)
    return {"id": obra.id, "titulo": obra.titulo, "tipo": obra.tipo, "capa": _capa(host, obra.capa),
            "local": pasta if (BIBLIOTECA / pasta).is_dir() else None,
            "na_fila": filas.na_fila(obra.id if mangadex else f"{codigo}~{obra.id}")}


def _oculta(codigo: str, obra: Obra, escondidos: ocultos.Escondidos) -> bool:
    titulos = {obra.titulo, obra.base or obra.titulo}   # o mostrado e o que dá nome à pasta
    return (any(nome_de_pasta(t) in escondidos.pastas or escondidos.tem_titulo(t) for t in titulos)
            or f"{codigo}~{obra.id}" in escondidos.downloads
            or (codigo == "mangadex" and obra.id in escondidos.mangadex))


def buscar(codigo: str, pagina: int = 1, busca: str = "", filtros: dict | None = None) -> dict:
    """Uma página do catálogo (ou da busca) do host. Falha do site vira mensagem em "erro"."""
    pagina = min(max(pagina, 1), PAGINA_MAXIMA)
    vazio = {"obras": [], "pagina": pagina}
    host = HOSTS.get(codigo)
    if host is None:
        return {**vazio, "erro": f"Host desconhecido: {codigo}"}
    try:
        termo = busca.strip()[:BUSCA_MAXIMA]
        obras = (host.filtrar(pagina, termo, filtros) if filtros and hasattr(host, "filtrar")
                 else host.listar(pagina, termo))
        escondidos = ocultos.escondidos(BIBLIOTECA)
        cartoes = [_cartao(host, codigo, o) for o in obras
                   if not _barrado(codigo, o.titulo) and not _oculta(codigo, o, escondidos)]
    except ErroHost as e:
        return {**vazio, "erro": str(e)}
    except (AttributeError, KeyError, TypeError, ValueError) as e:   # o site mudou o formato
        log.exception("Catálogo de %s ilegível", codigo)
        return {**vazio, "erro": f"Não consegui ler o catálogo desse site: {e}"}
    return {"obras": cartoes, "pagina": pagina, "erro": ""}


_VALIDADE_S = 600
_MAX_GUARDADAS = 50
_detalhes: dict[tuple[Host, str], tuple[float, Detalhe]] = {}
_travas: dict[Host, threading.Lock] = {}   # as imagens chegam juntas: a obra é lida uma vez só


def _barrado(codigo: str, *textos: str) -> bool:
    """Obra adulta num site que não classifica o catálogo. O MangaDex confere pela própria classificação."""
    return not getattr(HOSTS.get(codigo), "aceita_adulto", False) and eh_adulto(*textos)


def _endereco_valido(texto: str) -> bool:
    """O texto entra no endereço pedido ao site, que decodifica %2e e %2f."""
    decodificado = unquote(texto)
    return id_valido(texto) and decodificado not in (".", "..") and "/" not in decodificado


def lembrar(guardados: dict, chave, maximo: int, buscar_no_site):
    """O valor guardado há menos de _VALIDADE_S, ou um novo pedido ao site."""
    quando, valor = guardados.get(chave, (0.0, None))
    if valor is None or time.monotonic() - quando > _VALIDADE_S:
        valor = buscar_no_site()
        while len(guardados) >= maximo:
            guardados.pop(list(guardados)[0], None)
        guardados[chave] = (time.monotonic(), valor)
    return valor


def esquecer() -> None:
    """As Configurações mudaram: as obras guardadas têm os capítulos e os títulos de antes."""
    _detalhes.clear()


def abrir(codigo: str, obra_id: str) -> tuple[Host, Detalhe]:
    """A obra no host, já conferida (endereço, conteúdo adulto, ocultos). Falha vira ErroHost."""
    host = HOSTS.get(codigo)
    if host is None:
        raise ErroHost(f"Host desconhecido: {codigo}")
    if not _endereco_valido(obra_id):
        raise ErroHost("Esse endereço de obra não parece válido.")
    with _travas.setdefault(host, threading.Lock()):
        d = lembrar(_detalhes, (host, obra_id), _MAX_GUARDADAS, lambda: host.detalhes(obra_id))
    # conferido a cada pedido: a obra pode ter sido ocultada depois de guardada
    obra = Obra(id=obra_id, titulo=d.titulo, capa=d.capa, base=d.base)
    if _barrado(codigo, d.titulo, *d.tags) or _oculta(codigo, obra, ocultos.escondidos(BIBLIOTECA)):
        raise ErroHost("Essa obra não está disponível.")
    return host, d


def detalhes(codigo: str, obra_id: str) -> dict:
    """A página de uma obra do host: dados e nomes dos capítulos. Falha vira mensagem em "erro"."""
    try:
        host, d = abrir(codigo, obra_id)
        obra = Obra(id=obra_id, titulo=d.titulo, capa=d.capa, base=d.base)
        return {**_cartao(host, codigo, obra), "host": host.nome, "descricao": d.descricao,
                "tags": [{"nome": t, "chave": d.chaves.get(t, "")} for t in d.tags],
                "status": STATUS_PT.get(d.status.lower(), d.status),
                "capitulos": [c.nome for c in d.capitulos], "erro": ""}
    except ErroHost as e:
        return {"erro": str(e)}
    except (AttributeError, KeyError, TypeError, ValueError) as e:   # o site mudou o formato
        log.exception("Obra %s de %s ilegível", obra_id, codigo)
        return {"erro": f"Não consegui ler a página dessa obra: {e}"}


def genero(codigo: str, chave: str, pagina: int = 1) -> dict:
    """As obras de um gênero no host, com os mesmos filtros da busca."""
    host = HOSTS.get(codigo)
    pagina = min(max(pagina, 1), PAGINA_MAXIMA)
    if host is None:
        return {"obras": [], "pagina": pagina, "erro": f"Host desconhecido: {codigo}"}
    if not _endereco_valido(chave) or eh_adulto(unquote(chave).replace("-", " ").replace("+", " ")):
        return {"obras": [], "pagina": pagina, "erro": "Esse gênero não está disponível."}
    try:
        escondidos = ocultos.escondidos(BIBLIOTECA)
        obras = [_cartao(host, codigo, o) for o in host.listar_genero(chave, pagina)
                 if not _barrado(codigo, o.titulo) and not _oculta(codigo, o, escondidos)]
    except ErroHost as e:
        return {"obras": [], "pagina": pagina, "erro": str(e)}
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        log.exception("Gênero %s de %s ilegível", chave, codigo)
        return {"obras": [], "pagina": pagina, "erro": f"Não consegui ler a lista do {host.nome}: {e}"}
    return {"obras": obras, "pagina": pagina, "erro": ""}


def visiveis(ids: list[str], titulos: list[str]) -> list[str]:
    """Das obras de site guardadas no navegador ("<host>~<id>"), as que ainda podem aparecer."""
    escondidos = ocultos.escondidos(BIBLIOTECA)
    saida = []
    for chave, titulo in zip(ids, titulos):
        codigo, _, obra_id = chave.partition("~")
        if (codigo in HOSTS and obra_id and not _barrado(codigo, titulo)
                and not _oculta(codigo, Obra(id=obra_id, titulo=titulo), escondidos)):
            saida.append(chave)
    return saida


def baixar(codigo: str, obra_id: str) -> dict:
    host = HOSTS.get(codigo)
    if host is None:
        return {"ok": False, "mensagem": f"Host desconhecido: {codigo}"}
    if codigo == "mangadex":   # o baixador próprio dele guarda autor, capa e entra nas Novidades
        try:
            abrir(codigo, obra_id)   # recusa obra adulta ou oculta
        except ErroHost as e:
            return {"ok": False, "mensagem": str(e)}
        return filas.iniciar(obra_id, "pt-br")
    return filas.iniciar_host(host, obra_id)
