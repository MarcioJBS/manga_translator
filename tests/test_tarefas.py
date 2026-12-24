"""Fila de tarefas lentas."""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import tarefas


class TesteFila(unittest.TestCase):
    def test_enfileirar_nao_espera_e_nao_repete(self):
        fila, solta, feitas = tarefas.Fila("teste"), threading.Event(), []
        self.assertTrue(fila.enfileirar("a", lambda: (solta.wait(5), feitas.append(1))))
        self.assertFalse(fila.enfileirar("a", lambda: feitas.append(2)))
        self.assertEqual((fila.pendente("a"), feitas, fila.idade("a")), (True, [], None))
        solta.set()
        fila.esperar()
        self.assertEqual((fila.pendente("a"), feitas), (False, [1]))
        self.assertLess(fila.idade("a"), 5)

    def test_erro_fica_guardado_e_a_fila_continua(self):
        fila, feitas = tarefas.Fila("teste"), []
        with self.assertLogs("tarefas", "ERROR"):
            fila.enfileirar("ruim", lambda: 1 / 0)
            fila.enfileirar("boa", lambda: feitas.append(1))
            fila.esperar()
        self.assertIn("division", fila.erro("ruim"))
        self.assertEqual((feitas, fila.erro("boa")), ([1], ""))


if __name__ == "__main__":
    unittest.main()
