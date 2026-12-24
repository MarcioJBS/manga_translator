"""Imagens servidas pelo leitor: formato e revalidação sem baixar de novo."""
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from PIL import Image

import leitor


class TesteImagens(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        raiz = Path(pasta.name)
        (raiz / "biblioteca").mkdir()
        Image.effect_noise((600, 900), 20).save(raiz / "biblioteca" / "p.png")
        for nome, valor in (("BIBLIOTECA", raiz / "biblioteca"), ("MINIATURAS", raiz / "capas"),
                            ("PAGINAS", raiz / "paginas")):
            troca = mock.patch.object(leitor, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), leitor.Leitor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.base = f"http://127.0.0.1:{servidor.server_address[1]}"

    def _pedir(self, rota, **cabecalhos):
        return urllib.request.urlopen(urllib.request.Request(self.base + rota, headers=cabecalhos), timeout=20)

    def test_pagina_e_capa_saem_em_avif(self):
        for rota in ("/img/p.png", "/capa/p.png"):
            with self._pedir(rota) as resposta:
                self.assertEqual(resposta.headers["Content-Type"], "image/avif", rota)

    def test_imagem_que_o_navegador_ja_tem_responde_304(self):
        with self._pedir("/img/p.png") as resposta:
            etag = resposta.headers["ETag"]
        with self.assertRaises(urllib.error.HTTPError) as erro:
            self._pedir("/img/p.png", **{"If-None-Match": etag})
        self.assertEqual(erro.exception.code, 304)


if __name__ == "__main__":
    unittest.main()
