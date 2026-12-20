"""Configuração do app (leitor + downloads). Não sabe nada do tradutor.

O único acordo entre as duas partes é o formato da pasta compartilhada:
capitulos_baixados/<Mangá>/Cap N/{originais, traduzidas_ptbr}, com nomes de arquivo iguais.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    output_dir: Path = RAIZ_PROJETO / "capitulos_baixados"
    translated_subdir: str = "traduzidas_ptbr"
    page_delay: float = 0.2    # pausa entre downloads (rate-limit do MangaDex)


CONFIG = Config()
