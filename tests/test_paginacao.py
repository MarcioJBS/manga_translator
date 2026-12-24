"""Paginação e filtros das listas da API."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import paginacao


def manga(nome, tags=(), status="", total=10, traduzidas=0):
    return {"id": nome, "titulo": nome, "titulo_original": "", "tags": list(tags), "status": status,
            "capitulos": [{"total": total, "traduzidas": traduzidas}]}


class TestePaginar(unittest.TestCase):
    def test_corta_a_pagina_pedida(self):
        r = paginacao.paginar(list(range(50)), {"pagina": ["2"], "por_pagina": ["24"]})
        self.assertEqual((r["itens"][0], len(r["itens"]), r["pagina"], r["paginas"], r["total"]), (24, 24, 2, 3, 50))

    def test_valores_ruins_ficam_dentro_dos_limites(self):
        r = paginacao.paginar(list(range(5)), {"pagina": ["99"], "por_pagina": ["abc"]})
        self.assertEqual((r["pagina"], r["itens"]), (1, [0, 1, 2, 3, 4]))
        self.assertEqual(len(paginacao.paginar(list(range(500)), {"por_pagina": ["9999"]})["itens"]), 100)


class TesteMangas(unittest.TestCase):
    def setUp(self):
        self.lista = [manga("Akira", ["acao"], "completo", 10, 10), manga("Berserk", ["acao", "drama"]),
                      manga("Claymore", ["drama"], "completo", 10, 3)]

    def _ids(self, **consulta):
        r = paginacao.pagina_mangas(self.lista, {k: v if isinstance(v, list) else [v] for k, v in consulta.items()})
        return [m["id"] for m in r["itens"]]

    def test_busca_filtros_e_ids(self):
        self.assertEqual(self._ids(busca="ber"), ["Berserk"])
        self.assertEqual(self._ids(tag=["acao", "drama"]), ["Berserk"])
        self.assertEqual(self._ids(status_obra="completo", traducao="completa"), ["Akira"])
        self.assertEqual(self._ids(traducao="alguma"), ["Akira", "Claymore"])
        self.assertEqual(self._ids(id=["Claymore", "Akira"]), ["Akira", "Claymore"])

    def test_devolve_as_opcoes_de_filtro_da_busca_inteira(self):
        r = paginacao.pagina_mangas(self.lista, {"por_pagina": ["1"], "tag": ["drama"]})
        self.assertEqual((r["tags"], r["status"], r["encontrados"], r["total"]),
                         (["acao", "drama"], ["completo"], 3, 2))


class TesteOrdem(unittest.TestCase):
    def test_filtra_por_um_dos_autores_sem_confundir_nome_parecido(self):
        lista = [{**manga(nome), "autor": autor} for nome, autor in
                 (("A", "Ken Akamatsu"), ("B", "Wanda Kuro, Hidaka Yuu "), ("C", "Hidaka"))]

        def ids(autor):
            return [m["id"] for m in paginacao.pagina_mangas(lista, {"autor": [autor]})["itens"]]

        self.assertEqual((ids("hidaka yuu"), ids("Hidaka")), (["B"], ["C"]))

    def test_tags_com_acento_ficam_no_lugar_certo(self):
        r = paginacao.pagina_mangas([manga("a", ["Zumbi", "Épico", "drama"])], {})
        self.assertEqual(r["tags"], ["drama", "Épico", "Zumbi"])


class TesteMangaDex(unittest.TestCase):
    def test_seguidos_filtra_e_conta_por_leitura(self):
        dados = {"configurado": True, "mangas": [
            {"titulo": "A", "titulo_original": "", "leitura": "Lendo"},
            {"titulo": "B", "titulo_original": "", "leitura": "Completo"}]}
        r = paginacao.pagina_seguidos(dados, {"leitura": ["Lendo"]})
        self.assertEqual(([m["titulo"] for m in r["mangas"]], r["total_geral"], r["contagens"], r["configurado"]),
                         (["A"], 2, {"Lendo": 1, "Completo": 1}, True))

    def test_historico_pagina_por_manga_sem_partir_os_capitulos(self):
        itens = [{"capitulo_id": str(i), "manga_id": m, "manga_titulo": m}
                 for i, m in enumerate(["x", "y", "x", "z"])]
        r = paginacao.pagina_historico({"itens": itens, "erro": ""}, {"x": "Pasta X"}, {"por_pagina": ["1"]})
        self.assertEqual(([h["capitulo_id"] for h in r["itens"]], r["total"], r["paginas"]), (["0", "2"], 3, 3))
        self.assertEqual(r["itens"][0]["local"], "Pasta X")


if __name__ == "__main__":
    unittest.main()
