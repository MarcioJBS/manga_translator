"""Chama o tradutor (outro programa) e mantém o estado do download vivo enquanto ele roda."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from progresso import Andamento

TRADUTOR = Path(__file__).resolve().parent.parent / "tradutor" / "traduzir_pasta.py"
BATIDA = 30.0        # a guia Downloads dá como interrompido o que passa 90 s sem atualizar
CODIGO_PAUSA = 3     # saída do tradutor quando para a pedido (ver traduzir_pasta.py)

log = logging.getLogger("tradutor_externo")


def chamar(pasta_manga: Path, andamento: Andamento, sinal_de_pausa: Path,
           capitulos: list[str] | None = None) -> int:
    """Traduz a obra (ou só os capítulos pedidos) e devolve o código de saída do tradutor."""
    log.info("Chamando o tradutor para %s", pasta_manga.name)
    filtro = [parte for nome in capitulos or [] for parte in ("--cap", nome)]
    processo = subprocess.Popen([sys.executable, "-u", str(TRADUTOR), str(pasta_manga), *filtro],
                                env={**os.environ, "TOBI_PAUSA": str(sinal_de_pausa)})
    while True:
        try:
            return processo.wait(timeout=BATIDA)
        except subprocess.TimeoutExpired:
            andamento.bater()   # traduzindo ou esperando a cota: continua vivo
