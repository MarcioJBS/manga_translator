"""Catálogo dos hosts (tela Hosts): busca, filtro de adulto e início do download."""
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import catalogo
from hosts import Capitulo, Detalhe, ErroHost, Obra


class HostFalso:
    nome = "Falso"
    codigo = "falso"
    url = "https://falso.example"

    def __init__(self, obras=(), erro: str = "") -> None:
        self.obras, self.erro, self.pedidos = list(obras), erro, []

    def listar(self, pagina=1, busca=""):
        self.pedidos.append((pagina, busca))
        if self.erro:
            raise ErroHost(self.erro)
        return self.obras

    def detalhes(self, obra_id):
        self.pedidos.append(obra_id)
        if self.erro:
            raise ErroHost(self.erro)
        return Detalhe(id=obra_id, titulo="Heroi", capa="/capa.jpg", descricao="Sinopse.", tags=["Ação"],
                       status="Ongoing",
                       capitulos=[Capitulo(1, "Capítulo 1", "https://falso.example/1"),
                                  Capitulo(2, "Capítulo 2", "https://falso.example/2")])


class TesteCatalogo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.biblioteca = Path(pasta.name)

    def usar(self, host):
        for alvo, valor in (("HOSTS", {"falso": host}), ("BIBLIOTECA", self.biblioteca)):
            remendo = mock.patch.object(catalogo, alvo, valor)
            remendo.start()
            self.addCleanup(remendo.stop)
        return host

    def test_busca_vai_para_o_host_e_volta_com_o_que_a_tela_precisa(self):
        (self.biblioteca / "Heroi").mkdir()
        host = self.usar(HostFalso([Obra("heroi", "Heroi", "/capa.jpg", "Manhwa"), Obra("outro", "Outro")]))
        r = catalogo.buscar("falso", 2, "  her  ")
        self.assertEqual(host.pedidos, [(2, "her")])
        self.assertEqual(r["pagina"], 2)
        primeiro, segundo = r["obras"]
        self.assertEqual(primeiro["capa"], "https://falso.example/capa.jpg")
        self.assertEqual(primeiro["local"], "Heroi")
        self.assertFalse(primeiro["na_fila"])
        self.assertIsNone(segundo["local"])
        self.assertEqual(segundo["capa"], "")

    def test_obra_adulta_nao_aparece(self):
        self.usar(HostFalso([Obra("a", "Algo +18"), Obra("b", "Normal")]))
        self.assertEqual([o["id"] for o in catalogo.buscar("falso")["obras"]], ["b"])

    def test_capa_que_nao_e_http_e_descartada(self):
        self.usar(HostFalso([Obra("a", "A", "javascript:alert(1)")]))
        self.assertEqual(catalogo.buscar("falso")["obras"][0]["capa"], "")

    def test_erro_do_site_vira_mensagem(self):
        self.usar(HostFalso(erro="Falso não respondeu."))
        r = catalogo.buscar("falso")
        self.assertEqual((r["obras"], r["erro"]), ([], "Falso não respondeu."))

    def test_host_desconhecido(self):
        self.usar(HostFalso())
        self.assertIn("desconhecido", catalogo.buscar("nada")["erro"])
        self.assertFalse(catalogo.baixar("nada", "x")["ok"])

    def test_baixar_usa_a_fila_de_downloads(self):
        host = self.usar(HostFalso())
        with mock.patch.object(catalogo.filas, "iniciar_host", return_value={"ok": True}) as iniciar:
            self.assertEqual(catalogo.baixar("falso", "heroi"), {"ok": True})
        iniciar.assert_called_once_with(host, "heroi")

    def test_pagina_da_obra_traz_dados_e_capitulos_sem_os_enderecos(self):
        (self.biblioteca / "Heroi").mkdir()
        self.usar(HostFalso())
        r = catalogo.detalhes("falso", "heroi")
        self.assertEqual((r["titulo"], r["descricao"], r["tags"], r["status"], r["erro"]),
                         ("Heroi", "Sinopse.", ["Ação"], "Em andamento", ""))
        self.assertEqual(r["capa"], "https://falso.example/capa.jpg")
        self.assertEqual(r["capitulos"], ["Capítulo 1", "Capítulo 2"])
        self.assertEqual((r["local"], r["na_fila"], r["host"]), ("Heroi", False, "Falso"))

    def test_pagina_da_obra_recusa_endereco_estranho_sem_consultar_o_site(self):
        host = self.usar(HostFalso())
        for ruim in ("", "../admin", "a/b", "x?y=1", "%2e%2e", "a%2fb"):
            self.assertTrue(catalogo.detalhes("falso", ruim)["erro"], ruim)
        self.assertEqual(host.pedidos, [])
        self.assertIn("desconhecido", catalogo.detalhes("nada", "heroi")["erro"])

    def test_pagina_da_obra_mostra_o_erro_do_site(self):
        self.usar(HostFalso(erro="Falso não respondeu."))
        self.assertEqual(catalogo.detalhes("falso", "heroi")["erro"], "Falso não respondeu.")

    def test_pagina_de_obra_adulta_ou_oculta_nao_abre(self):
        self.usar(HostFalso())
        with mock.patch.object(catalogo, "eh_adulto", return_value=True):
            r = catalogo.detalhes("falso", "heroi")
        self.assertTrue(r["erro"])
        self.assertNotIn("titulo", r)
        with mock.patch.object(catalogo, "_oculta", return_value=True):
            r = catalogo.detalhes("falso", "heroi")
        self.assertTrue(r["erro"])
        self.assertNotIn("titulo", r)

    def test_pagina_de_obra_com_genero_adulto_nao_abre(self):
        host = self.usar(HostFalso())
        d = host.detalhes("heroi")
        with mock.patch.object(host, "detalhes", return_value=replace(d, tags=["Ação", "Adulto"])):
            r = catalogo.detalhes("falso", "heroi")
        self.assertTrue(r["erro"])
        self.assertNotIn("titulo", r)


if __name__ == "__main__":
    unittest.main()
