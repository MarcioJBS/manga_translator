"""Tradução pedida pela página do mangá. Quem chama é o fila_downloads.py, que já criou o estado.

Uso: python traduzir_app.py <id do download> <pasta do mangá> <capítulo> [<capítulo> ...]
"""
from __future__ import annotations

import logging
import sys

import progresso
import tradutor_externo
from config_app import CONFIG


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    download_id, pasta, *capitulos = sys.argv[1:]
    estado = progresso.ler(download_id)
    if estado is None:
        sys.exit("Estado da tradução não encontrado.")
    andamento = progresso.Andamento(estado)
    codigo = tradutor_externo.chamar(CONFIG.output_dir / pasta, andamento,
                                     progresso.caminho_pausa(download_id), capitulos)
    if codigo == tradutor_externo.CODIGO_PAUSA and andamento.pausar_se_pedido():
        return 0
    andamento.terminar("" if codigo == 0 else f"O tradutor terminou com erro ({codigo}).")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
