"""Gravar e ler a cópia do MangaDex ao mesmo tempo (a fila grava enquanto a tela lê)."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import memoria_mangadex as memoria


class TesteConcorrencia(unittest.TestCase):
    def test_ler_durante_a_gravacao_nao_falha_nem_vem_vazio(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        with mock.patch.object(memoria, "PASTA", Path(pasta.name)):
            arquivo = Path(pasta.name) / "x.json"
            dados = [{"titulo": "x" * 200}] * 500
            memoria.gravar_json(arquivo, dados)
            parar, vazios = threading.Event(), []

            def ler():
                while not parar.is_set():
                    if memoria._ler(arquivo, []) != dados:
                        vazios.append(1)

            leitores = [threading.Thread(target=ler) for _ in range(4)]
            for t in leitores:
                t.start()
            try:
                for _ in range(40):
                    memoria.gravar_json(arquivo, dados)
            finally:
                parar.set()
                for t in leitores:
                    t.join()
        self.assertEqual(vazios, [])


if __name__ == "__main__":
    unittest.main()
