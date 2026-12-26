import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import preferencias  # noqa: E402


class TestePreferencias(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "preferencias.json"

    def test_nunca_aceita_conteudo_adulto(self):
        p = preferencias.montar({"classificacoes": ["erotica", "pornographic"]})
        self.assertEqual(p.classificacoes, ("safe", "suggestive"))

    def test_salva_so_o_que_veio_e_restaura(self):
        preferencias.salvar({"por_pagina": 48}, self.arquivo)
        p = preferencias.salvar({"titulo": "ingles", "por_pagina": 999, "x": 1}, self.arquivo)
        self.assertEqual((p.titulo, p.por_pagina), ("ingles", 24))
        self.assertEqual(preferencias.restaurar(self.arquivo), preferencias.Preferencias())
        self.assertFalse(self.arquivo.exists())

    def test_arquivo_ruim_volta_ao_padrao(self):
        self.arquivo.write_text("{", encoding="utf-8")
        self.assertEqual(preferencias.ler(self.arquivo), preferencias.Preferencias())


if __name__ == "__main__":
    unittest.main()
