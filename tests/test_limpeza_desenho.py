"""Limpeza do balão: quando o "balão" achado vaza para o desenho ao lado, só o texto
pode sair."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tradutor"))
from limpeza import _limpar_balao  # noqa: E402


class TestBalaoQueVazou(unittest.TestCase):
    def setUp(self):
        self.gray = np.full((300, 400), 255, np.uint8)
        self.gray[100:200, 40:190] = 0            # desenho escuro (tela de computador)
        self.letras = [(290, 130), (310, 130), (290, 160), (310, 160)]
        for x, y in self.letras:
            self.gray[y:y + 12, x:x + 8] = 0
        self.out = np.dstack([self.gray] * 3)
        self.sil = np.zeros_like(self.gray)
        self.sil[20:280, 20:380] = 1              # área clara que junta balão e desenho
        self.caixa = (286, 126, 322, 176)         # caixa do texto

    def limpar(self):
        return _limpar_balao(self.gray, self.out, self.sil, (20, 20, 360, 260), [], self.caixa)

    def test_desenho_longe_do_texto_fica(self):
        self.limpar()
        self.assertTrue((self.out[100:200, 40:190] == 0).all())

    def test_traco_pequeno_longe_da_caixa_continua_saindo(self):
        # reticências e letras que a caixa do detector deixou de fora não podem sobrar
        self.gray[150:155, 230:235] = 0
        self.out = np.dstack([self.gray] * 3)
        self.limpar()
        self.assertGreater(int(self.out[150:155, 230:235].min()), 200)

    def test_desenho_que_encosta_no_texto_limita_a_area_de_escrita(self):
        self.gray[100:200, 180:281] = 0
        self.out = np.dstack([self.gray] * 3)
        bloco, _ = self.limpar()
        self.assertEqual(bloco.area, (276, 116, 332, 186))

    def test_desenho_longe_nao_encolhe_a_area_de_escrita(self):
        bloco, _ = self.limpar()
        self.assertEqual(bloco.area, (20, 20, 380, 280))

    def test_letras_saem(self):
        self.limpar()
        for x, y in self.letras:
            self.assertGreater(int(self.out[y:y + 12, x:x + 8].min()), 200)

    def test_retangulo_do_texto_nao_inclui_o_desenho(self):
        bloco, _ = self.limpar()
        self.assertGreaterEqual(bloco.texto[0], 286)


if __name__ == "__main__":
    unittest.main()
