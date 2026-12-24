"""Índice em memória dos capítulos e capas baixadas em paralelo."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import leitor
import memoria_mangadex as memoria

PAGINA = {"pagina": ["1"]}


class TesteIndice(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.biblioteca = Path(pasta.name)
        self._criar("A")
        troca = mock.patch.object(leitor, "BIBLIOTECA", self.biblioteca)
        troca.start()
        self.addCleanup(troca.stop)
        leitor.INDICE.clear()
        self.addCleanup(leitor.FILA_INDICE.esperar)   # roda antes de desfazer a troca da pasta

    def _criar(self, nome):
        originais = self.biblioteca / nome / "Cap 1" / "originais"
        originais.mkdir(parents=True)
        (originais / "001.jpg").write_bytes(b"x")

    def _totais(self):
        leitor.FILA_INDICE.esperar()
        return {m["id"]: len(m["capitulos"]) for m in leitor.pagina_de_mangas(PAGINA)["itens"]}

    def test_segunda_consulta_nao_abre_os_capitulos_na_hora(self):
        self._totais()
        leitor.FILA_INDICE.esperar()
        with mock.patch.object(leitor.FILA_INDICE, "enfileirar"), \
                mock.patch.object(leitor, "_capitulos", side_effect=AssertionError("abriu")):
            self.assertEqual(self._totais(), {"A": 1})

    def test_indice_se_atualiza_em_segundo_plano(self):
        self._totais()
        (self.biblioteca / "A" / "Cap 2" / "originais").mkdir(parents=True)
        self._totais()   # esta ainda pode mostrar o anterior, e pede a atualização
        self.assertEqual(self._totais(), {"A": 2})

    def test_falha_em_um_manga_nao_para_a_atualizacao_dos_outros(self):
        self._criar("B")
        self._totais()
        leitor.FILA_INDICE.esperar()
        original = leitor.indexar

        def falha_no_a(manga):
            if manga.name == "A":
                raise PermissionError("travado")
            return original(manga)

        (self.biblioteca / "B" / "Cap 2" / "originais").mkdir(parents=True)
        with mock.patch.object(leitor, "indexar", falha_no_a), self.assertLogs("leitor", "WARNING"):
            leitor.reindexar()
        self.assertEqual(len(leitor.INDICE[self.biblioteca / "B"]["capitulos"]), 2)
        self.assertNotIn(self.biblioteca / "A", leitor.INDICE)

    def test_manga_apagado_sai_do_indice(self):
        self._totais()
        leitor.FILA_INDICE.esperar()
        leitor.INDICE[self.biblioteca / "Sumiu"] = {"capa": None, "capitulos": []}
        leitor.reindexar()
        self.assertNotIn(self.biblioteca / "Sumiu", leitor.INDICE)

    def test_manga_novo_aparece_na_hora_e_apagado_some(self):
        self._totais()
        self._criar("B")
        self.assertEqual(self._totais(), {"A": 1, "B": 1})
        leitor.FILA_INDICE.esperar()
        for arquivo in sorted((self.biblioteca / "A").rglob("*"), reverse=True):
            arquivo.rmdir() if arquivo.is_dir() else arquivo.unlink()
        (self.biblioteca / "A").rmdir()
        self.assertEqual(self._totais(), {"B": 1})


class TesteCapasJuntas(unittest.TestCase):
    def test_capas_dos_seguidos_sao_baixadas_ao_mesmo_tempo(self):
        encontro = threading.Barrier(3, timeout=3)

        def capa(_sessao, manga_id, _arquivo):
            encontro.wait()
            return f"/capa-md/{manga_id}.jpg"

        lista = [{"mangadex_id": str(i), "titulo": str(i)} for i in range(3)]
        with mock.patch.object(memoria, "guardar_capa", capa), mock.patch.object(memoria, "gravar_json"), \
                mock.patch.object(memoria, "_ler", return_value=[]):
            final = memoria.salvar_seguidos(mock.Mock(), lista)
        self.assertEqual([m["capa_url"] for m in final], [f"/capa-md/{i}.jpg" for i in range(3)])


if __name__ == "__main__":
    unittest.main()
