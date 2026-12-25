"""Catálogo dos hosts para a tela Hosts: busca no site escolhido e inicia o download."""
from __future__ import annotations

import logging
from urllib.parse import unquote, urljoin, urlparse

import fila_downloads as filas
import ocultos
from baixar_host import BIBLIOTECA, nome_de_pasta
from hosts import HOSTS, ErroHost, Host, Obra, id_valido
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


def detalhes(codigo: str, obra_id: str) -> dict:
    """A página de uma obra do host: dados e nomes dos capítulos. Falha vira mensagem em "erro"."""
    host = HOSTS.get(codigo)
    if host is None:
        return {"erro": f"Host desconhecido: {codigo}"}
    decodificado = unquote(obra_id)   # o id entra no endereço pedido ao site, que decodifica %2e e %2f
    if not id_valido(obra_id) or decodificado in (".", "..") or "/" in decodificado:
        return {"erro": "Esse endereço de obra não parece válido."}
    try:
        d = host.detalhes(obra_id)
        obra = Obra(id=obra_id, titulo=d.titulo, capa=d.capa)
        if eh_adulto(d.titulo, *d.tags) or _oculta(codigo, obra, ocultos.escondidos(BIBLIOTECA)):
            return {"erro": "Essa obra não está disponível."}
        return {**_cartao(host, codigo, obra), "host": host.nome, "descricao": d.descricao,
                "tags": d.tags, "status": STATUS_PT.get(d.status.lower(), d.status), "capitulos": [c.nome for c in d.capitulos], "erro": ""}
    except ErroHost as e:
        return {"erro": str(e)}
    except (AttributeError, KeyError, TypeError, ValueError) as e:   # o site mudou o formato
        log.exception("Obra %s de %s ilegível", obra_id, codigo)
        return {"erro": f"Não consegui ler a página dessa obra: {e}"}


def baixar(codigo: str, obra_id: str) -> dict:
    host = HOSTS.get(codigo)
    if host is None:
        return {"ok": False, "mensagem": f"Host desconhecido: {codigo}"}
    return filas.iniciar_host(host, obra_id)
