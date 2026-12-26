"""Configurações que valem para os mangás do MangaDex (idiomas, filtros e bloqueios).

Ficam em dados_usuario/preferencias.json. Tudo o que chega da tela é conferido aqui;
o que não serve volta para o padrão.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "dados_usuario" / "preferencias.json"
IDIOMAS_CAPITULOS = ("pt-br", "pt", "en", "es-la", "es", "fr", "it")
IDIOMAS_ORIGINAIS = ("ja", "ko", "zh", "zh-hk", "en", "pt-br")
CLASSIFICACOES = ("safe", "suggestive", "erotica", "pornographic")   # as do MangaDex
TITULOS = ("padrao", "portugues", "original", "ingles")
POR_PAGINA = (12, 24, 32, 48, 64, 96)
MAX_BLOQUEADOS = 25
MAX_TAGS = 80
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

log = logging.getLogger("leitor")


@dataclass(frozen=True)
class Preferencias:
    idiomas_capitulos: tuple[str, ...] = ("pt-br",)
    idiomas_originais: tuple[str, ...] = ()
    classificacoes: tuple[str, ...] = CLASSIFICACOES
    titulo: str = "padrao"
    por_pagina: int = 24
    economia_dados: bool = False
    porta_443: bool = False
    grupos_bloqueados: tuple[str, ...] = ()       # nomes dos grupos de tradução
    uploaders_bloqueados: tuple[str, ...] = ()    # nomes de quem envia
    tags_bloqueadas: tuple[str, ...] = ()         # códigos dos gêneros


def _lista(valor) -> tuple:
    return tuple(valor) if isinstance(valor, (list, tuple)) else ()


def _escolhidos(valor, validos: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v for v in _lista(valor) if v in validos))


def _nomes(valor) -> tuple[str, ...]:
    limpos = (v.strip()[:100] for v in _lista(valor) if isinstance(v, str))
    unicos = {n.casefold(): n for n in limpos if n}
    return tuple(unicos.values())[:MAX_BLOQUEADOS]


def montar(dados: dict) -> Preferencias:
    padrao = Preferencias()
    titulo, por_pagina = dados.get("titulo"), dados.get("por_pagina")
    tags = (t for t in _lista(dados.get("tags_bloqueadas")) if isinstance(t, str) and _UUID.fullmatch(t))
    return Preferencias(
        idiomas_capitulos=_escolhidos(dados.get("idiomas_capitulos"), IDIOMAS_CAPITULOS) or padrao.idiomas_capitulos,
        idiomas_originais=_escolhidos(dados.get("idiomas_originais"), IDIOMAS_ORIGINAIS),
        classificacoes=_escolhidos(dados.get("classificacoes"), CLASSIFICACOES) or padrao.classificacoes,
        titulo=titulo if titulo in TITULOS else padrao.titulo,
        por_pagina=por_pagina if por_pagina in POR_PAGINA else padrao.por_pagina,
        economia_dados=dados.get("economia_dados") is True,
        porta_443=dados.get("porta_443") is True,
        grupos_bloqueados=_nomes(dados.get("grupos_bloqueados")),
        uploaders_bloqueados=_nomes(dados.get("uploaders_bloqueados")),
        tags_bloqueadas=tuple(dict.fromkeys(tags))[:MAX_TAGS],
    )


def ler(arquivo: Path | None = None) -> Preferencias:
    arquivo = arquivo or ARQUIVO
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Preferencias()
    except (OSError, ValueError) as e:
        log.warning("Configurações ilegíveis, usando o padrão: %s", e)
        return Preferencias()
    return montar(dados) if isinstance(dados, dict) else Preferencias()


def salvar(dados: dict, arquivo: Path | None = None) -> Preferencias:
    """Muda só os campos enviados; os outros continuam como estavam."""
    arquivo = arquivo or ARQUIVO
    nomes = {f.name for f in fields(Preferencias)}
    novas = montar({**asdict(ler(arquivo)), **{k: v for k, v in dados.items() if k in nomes}})
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(asdict(novas), ensure_ascii=False, indent=2), encoding="utf-8")
    return novas


def restaurar(arquivo: Path | None = None) -> Preferencias:
    (arquivo or ARQUIVO).unlink(missing_ok=True)
    return Preferencias()
