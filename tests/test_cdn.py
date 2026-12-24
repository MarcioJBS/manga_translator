"""Arquivos do app pelo CDN: só quando o que está publicado é o que está no computador."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import cdn

INDEX = ('<link rel="stylesheet" href="estilo.css">\n'
         '<script type="module" src="app.js"></script>\n')
BASE = "https://cdn.exemplo/x@abc/"


class TesteCdn(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        for nome, texto in (("index.html", INDEX), ("app.js", "1;\n"), ("estilo.css", "a{}\n")):
            (self.pasta / nome).write_text(texto, encoding="utf-8")
        self.config = self.pasta / "cdn.json"

    def _configurar(self, base=BASE):
        self.config.write_text(json.dumps({"base": base, "impressao": cdn.impressao(self.pasta)}), encoding="utf-8")

    def _pagina(self):
        return cdn.pagina_inicial(self.pasta, self.config).decode("utf-8")

    def test_sem_configuracao_serve_os_arquivos_locais(self):
        self.assertEqual(self._pagina().replace("\r\n", "\n"), INDEX)

    def test_com_configuracao_aponta_para_o_cdn_com_reserva_local(self):
        self._configurar()
        pagina = self._pagina()
        self.assertIn(f'src="{BASE}app.js"', pagina)
        self.assertIn(f'href="{BASE}estilo.css"', pagina)
        self.assertIn("import('/app.js')", pagina)

    def test_arquivo_local_alterado_volta_para_o_local(self):
        self._configurar()
        (self.pasta / "app.js").write_text("2;\n", encoding="utf-8")
        self.assertNotIn(BASE, self._pagina())

    def test_endereco_que_nao_e_https_e_ignorado(self):
        self._configurar('javascript:alert(1)//"')
        self.assertNotIn("javascript", self._pagina())


if __name__ == "__main__":
    unittest.main()
