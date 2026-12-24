"""Miniaturas das capas: tamanho, cache e o que acontece com arquivo ruim."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from PIL import Image

import miniaturas


class TesteMiniaturas(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.cache = self.pasta / "cache"

    def _imagem(self, tamanho, nome="capa.jpg", cor="red") -> Path:
        caminho = self.pasta / nome
        Image.new("RGB", tamanho, cor).save(caminho)
        return caminho

    def _tamanho(self, caminho):
        with Image.open(caminho) as img:
            return img.size

    def test_pagina_alta_vira_capa_2_por_3_pequena(self):
        mini = miniaturas.gerar(self._imagem((800, 12000)), self.cache)
        self.assertEqual(self._tamanho(mini), (420, 630))

    def test_imagem_pequena_nao_e_ampliada(self):
        mini = miniaturas.gerar(self._imagem((200, 300)), self.cache)
        self.assertEqual(self._tamanho(mini), (200, 300))

    def test_segunda_vez_usa_o_cache(self):
        original = self._imagem((900, 1300))
        primeira = miniaturas.gerar(original, self.cache)
        marca = primeira.stat().st_mtime_ns
        segunda = miniaturas.gerar(original, self.cache)
        self.assertEqual((segunda, segunda.stat().st_mtime_ns), (primeira, marca))

    def test_original_trocado_gera_outra_e_apaga_a_velha(self):
        original = self._imagem((900, 1300))
        velha = miniaturas.gerar(original, self.cache)
        self._imagem((900, 1300), cor="blue")
        os.utime(original, ns=(1, 1))
        nova = miniaturas.gerar(original, self.cache)
        self.assertNotEqual(velha, nova)
        self.assertEqual(list(self.cache.iterdir()), [nova])

    def test_arquivo_corrompido_devolve_o_original(self):
        ruim = self.pasta / "ruim.jpg"
        ruim.write_bytes(b"isto nao e uma imagem")
        with self.assertLogs("miniaturas", "WARNING"):
            self.assertEqual(miniaturas.gerar(ruim, self.cache), ruim)

    def test_respeita_a_rotacao_exif(self):
        caminho = self.pasta / "deitada.jpg"
        exif = Image.Exif()
        exif[0x0112] = 6   # girar 90 graus para exibir
        Image.new("RGB", (300, 200), "red").save(caminho, exif=exif)
        self.assertEqual(self._tamanho(miniaturas.gerar(caminho, self.cache)), (200, 300))

    def test_transparencia_vira_a_cor_do_painel(self):
        caminho = self.pasta / "vazada.png"
        Image.new("RGBA", (200, 300), (0, 0, 0, 0)).save(caminho)
        with Image.open(miniaturas.gerar(caminho, self.cache)) as img:
            r, g, b = img.getpixel((100, 150))
        self.assertLess(abs(r - 17) + abs(g - 23) + abs(b - 53), 12)

    def test_falha_ao_gravar_nao_deixa_temporario(self):
        original = self._imagem((900, 1300))
        with mock.patch.object(Path, "replace", side_effect=PermissionError("em uso")):
            with self.assertLogs("miniaturas", "WARNING"):
                self.assertEqual(miniaturas.gerar(original, self.cache), original)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_capa_sai_em_avif(self):
        mini = miniaturas.gerar(self._imagem((900, 1300)), self.cache)
        self.assertEqual(mini.suffix, ".avif")

    def test_pagina_sai_em_avif_menor_e_do_mesmo_tamanho(self):
        original = self.pasta / "pagina.png"
        Image.effect_noise((600, 900), 20).save(original)
        nova = miniaturas.pagina(original, self.cache)
        self.assertEqual((nova.suffix, self._tamanho(nova)), (".avif", (600, 900)))
        self.assertLess(nova.stat().st_size, original.stat().st_size)

    def test_pagina_que_nao_encolhe_fica_no_original_sem_codificar_de_novo(self):
        original = self._imagem((4, 4), "ponto.png")
        self.assertEqual(miniaturas.pagina(original, self.cache), original)
        with mock.patch.object(miniaturas.Image, "open", side_effect=AssertionError("codificou de novo")):
            self.assertEqual(miniaturas.pagina(original, self.cache), original)

    def test_pagina_que_ja_e_webp_nao_e_convertida(self):
        original = self._imagem((600, 900), "pronta.webp")
        self.assertEqual(miniaturas.pagina(original, self.cache), original)
        self.assertFalse(self.cache.exists())

    def test_tira_muito_alta_fica_no_original(self):
        original = self._imagem((100, 20000), "tira.png")
        self.assertEqual(miniaturas.pagina(original, self.cache), original)

    def test_cinza_de_16_bits_fica_no_original(self):
        original = self.pasta / "cinza16.png"
        Image.new("I;16", (600, 900), 20000).save(original)
        self.assertEqual(miniaturas.pagina(original, self.cache), original)

    def test_erro_do_codificador_devolve_o_original(self):
        original = self._imagem((600, 900), "p.png")
        with mock.patch.object(Image.Image, "save", side_effect=RuntimeError("encoder")):
            with self.assertLogs("miniaturas", "WARNING"):
                self.assertEqual(miniaturas.pagina(original, self.cache), original)


if __name__ == "__main__":
    unittest.main()
