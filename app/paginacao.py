"""Paginação e filtros das listas da API. Parâmetros no formato do parse_qs: {nome: [valores]}."""
from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Callable

POR_PAGINA = 24
POR_PAGINA_MAXIMO = 100


def _um(consulta: dict, nome: str, padrao: str = "") -> str:
    return consulta.get(nome, [padrao])[0]


def _inteiro(texto: str, padrao: int) -> int:
    return int(texto) if texto.isdecimal() else padrao


def paginar(lista: list, consulta: dict) -> dict:
    por_pagina = min(max(_inteiro(_um(consulta, "por_pagina"), POR_PAGINA), 1), POR_PAGINA_MAXIMO)
    paginas = max(1, -(-len(lista) // por_pagina))
    pagina = min(max(_inteiro(_um(consulta, "pagina"), 1), 1), paginas)   # página que sumiu vira a última
    inicio = (pagina - 1) * por_pagina
    return {"itens": lista[inicio:inicio + por_pagina], "pagina": pagina, "paginas": paginas,
            "total": len(lista)}


def _tem_o_termo(item: dict, termo: str) -> bool:
    return termo in f"{item.get('titulo', '')} {item.get('titulo_original', '')}".lower()


def _ordem(texto: str) -> str:
    """Chave de ordenação sem acento nem maiúscula: "Épico" fica junto do E."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)).casefold()


def _traducao_serve(manga: dict, filtro: str) -> bool:
    total = sum(c["total"] for c in manga["capitulos"])
    feitas = sum(c["traduzidas"] for c in manga["capitulos"])
    if filtro == "completa":
        return bool(total) and feitas >= total
    return filtro != "alguma" or bool(feitas)


def _do_autor(manga: dict, autor: str) -> bool:
    """O campo pode trazer vários nomes separados por vírgula: basta um ser o pedido."""
    nomes = (nome.strip().casefold() for nome in str(manga.get("autor", "")).split(","))
    return not autor or autor.strip().casefold() in nomes


def pagina_mangas(mangas: list[dict], consulta: dict,
                  detalhar: Callable[[dict], dict] = lambda manga: manga) -> dict:
    """Busca, ids (biblioteca, histórico) e os filtros da busca avançada, já paginados.

    `detalhar` completa a ficha com os capítulos; só é chamado para quem precisa deles.
    """
    termo, ids = _um(consulta, "busca").lower(), set(consulta.get("id", []))
    encontrados = [m for m in mangas if _tem_o_termo(m, termo) and (not ids or m["id"] in ids)]
    tags, status = set(consulta.get("tag", [])), _um(consulta, "status_obra")
    traducao, autor = _um(consulta, "traducao"), _um(consulta, "autor")
    filtrados = [m for m in encontrados
                 if tags <= set(m["tags"]) and (not status or m["status"] == status) and _do_autor(m, autor)]
    if traducao:   # só este filtro precisa abrir os capítulos de todos os candidatos
        filtrados = [d for d in map(detalhar, filtrados) if _traducao_serve(d, traducao)]
        detalhar = lambda manga: manga
    pagina = paginar(filtrados, consulta)
    return {**pagina, "itens": [detalhar(m) for m in pagina["itens"]],
            "total_geral": len(mangas), "encontrados": len(encontrados),
            "tags": sorted({t for m in encontrados for t in m["tags"]}, key=_ordem),
            "status": sorted({m["status"] for m in encontrados if m["status"]})}


def pagina_seguidos(dados: dict, consulta: dict) -> dict:
    termo, leitura = _um(consulta, "busca").lower(), _um(consulta, "leitura")
    todos = dados["mangas"]
    pagina = paginar([m for m in todos if (not leitura or m.get("leitura") == leitura)
                      and _tem_o_termo(m, termo)], consulta)
    return {**dados, **{k: v for k, v in pagina.items() if k != "itens"}, "mangas": pagina["itens"],
            "total_geral": len(todos), "contagens": dict(Counter(m.get("leitura", "") for m in todos))}


def pagina_historico(dados: dict, locais: dict[str, str], consulta: dict) -> dict:
    """A tela mostra uma linha por mangá, então a página conta mangás e leva todos os capítulos deles."""
    termo = _um(consulta, "busca").lower()
    grupos: dict[str, list[dict]] = {}
    for item in dados["itens"]:
        if termo in (item.get("manga_titulo") or "").lower():
            chave = item.get("manga_id") or item.get("capitulo_id")
            grupos.setdefault(chave, []).append(item)
    pagina = paginar(list(grupos.values()), consulta)
    itens = [{**h, "local": locais.get(h.get("manga_id"))} for grupo in pagina["itens"] for h in grupo]
    return {**dados, **pagina, "itens": itens}
