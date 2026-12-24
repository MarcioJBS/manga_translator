"""Iniciar um download consulta o MangaDex duas vezes: as duas saem juntas."""
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import requests

import fila_downloads as filas

MANGA = "00000000-0000-0000-0000-000000000000"


class TesteConsultasJuntas(unittest.TestCase):
    def test_as_duas_consultas_ficam_em_andamento_ao_mesmo_tempo(self):
        encontro = threading.Barrier(2, timeout=3)   # só passa se as duas estiverem rodando juntas

        def obra(_):
            encontro.wait()
            return {}

        def tem_pt(_):
            encontro.wait()
            return False

        with mock.patch.object(filas, "_consultar_obra", obra), mock.patch.object(filas, "_tem_pt", tem_pt):
            r = filas.iniciar(MANGA, "pt-br")
        self.assertIn("não tem capítulos em português", r["mensagem"])

    def test_falha_de_rede_continua_virando_mensagem(self):
        erro = mock.Mock(side_effect=requests.ConnectionError("sem rede"))
        with mock.patch.object(filas, "_consultar_obra", erro), mock.patch.object(filas, "_tem_pt", erro):
            r = filas.iniciar(MANGA, "pt-br")
        self.assertFalse(r["ok"])
        self.assertIn("Sem conexão", r["mensagem"])


if __name__ == "__main__":
    unittest.main()
