"""Só uma cópia do app por porta: a segunda precisa falhar ao abrir, não dividir os pedidos."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import leitor


class TestePorta(unittest.TestCase):
    def test_segundo_servidor_na_mesma_porta_e_recusado(self):
        primeiro = leitor.Servidor(("127.0.0.1", 0), leitor.Leitor)
        self.addCleanup(primeiro.server_close)
        with self.assertRaises(OSError):
            leitor.Servidor(("127.0.0.1", primeiro.server_port), leitor.Leitor).server_close()


if __name__ == "__main__":
    unittest.main()
