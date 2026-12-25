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
from mangadex_info import STATUS_PT

PAGINA_MAXIMA = 500
BUSCA_MAXIMA = 100      # caracteres do termo enviado ao site

log = logging.getLogger("leitor")


def listar_hosts() -> list[dict]:
    return [{"codigo": codigo, "nome": h.nome, "url": h.url} for codigo, h in HOSTS.items()]


def _capa(host: Host, endereco: str) -> str:
    if not endereco:
        return ""
    completo = urljoin(host.url + "/", endereco)
    return completo if urlparse(completo).scheme in ("http", "https") else ""


def _cartao(host: Host, codigo: str, obra: Obra) -> dict:
    pasta = nome_de_pasta(obra.titulo)
    return {"id": obra.id, "titulo": obra.titulo, "tipo": obra.tipo, "capa": _capa(host, obra.capa),
            "local": pasta if (BIBLIOTECA / pasta).is_dir() else None,
            "na_fila": filas.na_fila(f"{codigo}~{obra.id}")}


def _oculta(codigo: str, obra: Obra, escondidos: ocultos.Escondidos) -> bool:
    return (nome_de_pasta(obra.titulo) in escondidos.pastas or f"{codigo}~{obra.id}" in escondidos.downloads
            or escondidos.tem_titulo(obra.titulo))


def buscar(codigo: str, pagina: int = 1, busca: str = "") -> dict:
    """Uma página do catálogo (ou da busca) do host. Falha do site vira mensagem em "erro"."""
    pagina = min(max(pagina, 1), PAGINA_MAXIMA)
    vazio = {"obras": [], "pagina": pagina}
    host = HOSTS.get(codigo)
    if host is None:
        return {**vazio, "erro": f"Host desconhecido: {codigo}"}
    try:
        obras = host.listar(pagina, busca.strip()[:BUSCA_MAXIMA])
        escondidos = ocultos.escondidos(BIBLIOTECA)
        cartoes = [_cartao(host, codigo, o) for o in obras
                   if not eh_adulto(o.titulo) and not _oculta(codigo, o, escondidos)]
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
    obra = Obra(id=obra_id, titulo=d.titulo, capa=d.capa)
    if eh_adulto(d.titulo, *d.tags) or _oculta(codigo, obra, ocultos.escondidos(BIBLIOTECA)):
        raise ErroHost("Essa obra não está disponível.")
    return host, d


def detalhes(codigo: str, obra_id: str) -> dict:
    """A página de uma obra do host: dados e nomes dos capítulos. Falha vira mensagem em "erro"."""
    try:
        host, d = abrir(codigo, obra_id)
        obra = Obra(id=obra_id, titulo=d.titulo, capa=d.capa)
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
                 if not eh_adulto(o.titulo) and not _oculta(codigo, o, escondidos)]
    except ErroHost as e:
        return {"obras": [], "pagina": pagina, "erro": str(e)}
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        log.exception("Gênero %s de %s ilegível", chave, codigo)
        return {"obras": [], "pagina": pagina, "erro": f"Não consegui ler a lista do {host.nome}: {e}"}
    return {"obras": obras, "pagina": pagina, "erro": ""}


def baixar(codigo: str, obra_id: str) -> dict:
    host = HOSTS.get(codigo)
    if host is None:
        return {"ok": False, "mensagem": f"Host desconhecido: {codigo}"}
    return filas.iniciar_host(host, obra_id)
