"""Fila para o que é lento: o pedido da tela responde na hora e o trabalho roda em segundo plano."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable

log = logging.getLogger("tarefas")


class Fila:
    """Tarefas identificadas por uma chave: a mesma chave não entra duas vezes enquanto não terminar."""

    def __init__(self, nome: str, trabalhadores: int = 1) -> None:
        self._fila: queue.Queue = queue.Queue()
        self._trava = threading.Lock()
        self._pendentes: set[str] = set()
        self._terminadas: dict[str, tuple[float, str]] = {}   # chave -> (quando, erro)
        for i in range(trabalhadores):
            threading.Thread(target=self._trabalhar, name=f"{nome}-{i}", daemon=True).start()

    def enfileirar(self, chave: str, tarefa: Callable[[], object]) -> bool:
        with self._trava:
            if chave in self._pendentes:
                return False
            self._pendentes.add(chave)
        self._fila.put((chave, tarefa))
        return True

    def pendente(self, chave: str) -> bool:
        with self._trava:
            return chave in self._pendentes

    def idade(self, chave: str) -> float | None:
        """Segundos desde que terminou (com ou sem erro); None se nunca terminou."""
        with self._trava:
            terminada = self._terminadas.get(chave)
        return None if terminada is None else time.monotonic() - terminada[0]

    def erro(self, chave: str) -> str:
        with self._trava:
            return self._terminadas.get(chave, (0.0, ""))[1]

    def esperar(self) -> None:
        self._fila.join()

    def _trabalhar(self) -> None:
        while True:
            chave, tarefa = self._fila.get()
            erro = ""
            try:
                tarefa()
            except Exception as e:   # um erro não pode matar o trabalhador; fica registrado e visível na tela
                log.exception("Tarefa %s falhou", chave)
                erro = str(e) or type(e).__name__
            with self._trava:
                self._pendentes.discard(chave)
                self._terminadas[chave] = (time.monotonic(), erro)
            self._fila.task_done()
