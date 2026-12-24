"""Tradução iniciada pelo app: validação, uma por vez e sinal de vida.

Rodar: venv\Scripts\python.exe -m unittest discover -s tests
"""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import fila_downloads as filas  # noqa: E402
import progresso  # noqa: E402
import tradutor_externo  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        raiz = Path(temporaria.name)
        self.biblioteca = raiz / "biblioteca"
        for cap, traduzida in (("Cap 1", True), ("Cap 2", False), ("Cap 3", False)):
            originais = self.biblioteca / "Obra" / cap / "originais"
            originais.mkdir(parents=True)
            (originais / "001.jpg").write_bytes(b"x")
            if traduzida:
                destino = originais.parent / "traduzidas_ptbr"
                destino.mkdir()
                (destino / "001.jpg").write_bytes(b"x")
        for alvo, atributo, valor in ((filas, "BIBLIOTECA", self.biblioteca),
                                      (progresso, "PASTA", raiz / "downloads")):
            patch = mock.patch.object(alvo, atributo, valor)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(filas, "_abrir_processo")
        self.abrir = patch.start()
        self.addCleanup(patch.stop)


class IniciarTraducao(Base):
    def test_abre_o_processo_so_com_o_que_falta(self) -> None:
        resposta = filas.iniciar_traducao("Obra", ["Cap 1", "Cap 3"])
        self.assertTrue(resposta["ok"], resposta)
        args = self.abrir.call_args.args[1]
        self.assertEqual(args[-2:], ["Obra", "Cap 3"])
        resumo = filas.listar()["andamento"][0]
        self.assertEqual((resumo["estado"], resumo["originais"], resumo["traduzidas"]),
                         ("traduzindo", 1, 0))

    def test_recusa_pasta_de_fora_e_capitulo_inexistente(self) -> None:
        for pasta, caps in (("..", ["Cap 2"]), ("Obra", ["Cap 9"]), ("Obra", ["../.."]), ("Obra", [])):
            self.assertFalse(filas.iniciar_traducao(pasta, caps)["ok"], (pasta, caps))
        self.abrir.assert_not_called()

    def test_uma_traducao_por_vez(self) -> None:
        filas.iniciar_traducao("Obra", ["Cap 2"])
        self.assertFalse(filas.iniciar_traducao("Obra", ["Cap 3"])["ok"])
        self.assertEqual(self.abrir.call_count, 1)

    def test_continuar_uma_pausada(self) -> None:
        download_id = filas.iniciar_traducao("Obra", ["Cap 2"])["id"]
        estado = progresso.ler(download_id)
        progresso.escrever(download_id, {**estado, "estado": "pausado"})
        self.assertTrue(filas.reiniciar(download_id)["ok"])
        self.assertEqual(self.abrir.call_args.args[1][-1], "Cap 2")


class SinalDeVida(Base):
    def test_atualiza_o_estado_enquanto_o_tradutor_roda(self) -> None:
        andamento = progresso.Andamento(progresso.novo("traducao~abc", "Obra", "en", True))
        antes = progresso.ler("traducao~abc")["atualizado"]
        processo = mock.Mock()
        processo.wait.side_effect = [subprocess.TimeoutExpired("tradutor", 1), 3]
        with mock.patch.object(tradutor_externo.subprocess, "Popen", return_value=processo):
            time.sleep(0.02)
            codigo = tradutor_externo.chamar(self.biblioteca / "Obra", andamento, Path("sinal"), ["Cap 2"])
        self.assertEqual(codigo, 3)
        self.assertGreater(progresso.ler("traducao~abc")["atualizado"], antes)


if __name__ == "__main__":
    unittest.main()
