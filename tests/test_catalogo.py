"""Catálogo dos hosts (tela Hosts): busca, filtro de adulto e início do download."""
import dataclasses
import sys
import threading
import time
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import catalogo
import online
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

    intervalo = 0

    def esperar_vez(self):
        pass

    def cabecalhos_imagem(self):
        return {}

    def listar_genero(self, chave, pagina=1):
        self.pedidos.append((chave, pagina))
        return self.obras

    def paginas(self, capitulo):
        self.pedidos.append(capitulo.url)
        return ["https://falso.example/1.jpg", "https://cdn.example/2.jpg"]

    def detalhes(self, obra_id):
        self.pedidos.append(obra_id)
        if self.erro:
            raise ErroHost(self.erro)
        return Detalhe(id=obra_id, titulo="Heroi", capa="/capa.jpg", descricao="Sinopse.", tags=["Ação"], chaves={"Ação": "acao"},
                       status="Ongoing",
                       capitulos=[Capitulo(1, "Capítulo 1", "https://falso.example/1"),
                                  Capitulo(2, "Capítulo 2", "https://falso.example/2")])


class TesteVisiveis(unittest.TestCase):
    """Favoritos e histórico guardam obras de site no navegador: ocultas e adultas não podem voltar."""

    def test_devolve_so_o_que_pode_aparecer(self):
        with tempfile.TemporaryDirectory() as pasta:
            escondidos = catalogo.ocultos.Escondidos(frozenset({"Sumida"}), frozenset(), frozenset({"falso~b"}),
                                                     frozenset({catalogo.ocultos._chave("Outro nome")}))
            with mock.patch.object(catalogo, "BIBLIOTECA", Path(pasta)), \
                    mock.patch.object(catalogo, "HOSTS", {"falso": HostFalso()}), \
                    mock.patch.object(catalogo.ocultos, "escondidos", return_value=escondidos):
                ids = ["falso~a", "falso~b", "falso~c", "falso~d", "nada~e", "sem-separador", "falso~f"]
                titulos = ["Visível", "Baixada oculta", "Sumida", "Outro nome", "Host que não existe", "x",
                           "Hentai da noite"]
                self.assertEqual(catalogo.visiveis(ids, titulos), ["falso~a"])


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
                         ("Heroi", "Sinopse.", [{"nome": "Ação", "chave": "acao"}], "Em andamento", ""))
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

    def test_genero_lista_as_obras_do_site_sem_as_adultas(self):
        host = self.usar(HostFalso([Obra("a", "Algo +18"), Obra("b", "Normal")]))
        r = catalogo.genero("falso", "acao", 2)
        self.assertEqual(([o["id"] for o in r["obras"]], r["pagina"], r["erro"]), (["b"], 2, ""))
        self.assertEqual(host.pedidos, [("acao", 2)])

    def test_genero_estranho_ou_adulto_nao_consulta_o_site(self):
        host = self.usar(HostFalso())
        for ruim in ("", "../x", "%2e%2e", "a/b", "hentai", "adulto"):
            self.assertTrue(catalogo.genero("falso", ruim)["erro"], ruim)
        self.assertEqual(host.pedidos, [])

    def test_ler_online_entrega_o_capitulo_sem_os_enderecos(self):
        host = self.usar(HostFalso())
        r = online.capitulo("falso", "heroi", 1)
        self.assertEqual((r["paginas"], r["indice"], r["capitulos"], r["erro"]),
                         (2, 1, ["Capítulo 1", "Capítulo 2"], ""))
        self.assertNotIn("falso.example/", str(r))
        self.assertIn("https://falso.example/2", host.pedidos)

    def test_ler_online_recusa_capitulo_que_nao_existe_e_obra_adulta(self):
        host = self.usar(HostFalso())
        for indice in (-1, 2):
            self.assertTrue(online.capitulo("falso", "heroi", indice)["erro"])
        with mock.patch.object(catalogo, "eh_adulto", return_value=True):
            self.assertTrue(online.capitulo("falso", "heroi", 0)["erro"])
            self.assertIsNone(online.imagem("falso", "heroi", 0, 0))
        self.assertNotIn("https://falso.example/1", host.pedidos)

    def test_imagem_online_so_entrega_imagem_de_pagina_que_existe(self):
        host = self.usar(HostFalso())
        resposta = mock.Mock(content=b"x", headers={"content-type": "image/png"})
        host.sessao = mock.Mock(get=mock.Mock(return_value=resposta))
        self.assertEqual(online.imagem("falso", "heroi", 0, 1), (b"x", "image/png"))
        self.assertEqual(host.sessao.get.call_args.args[0], "https://cdn.example/2.jpg")
        self.assertIsNone(online.imagem("falso", "heroi", 0, 2))
        resposta.headers = {"content-type": "text/html"}
        self.assertIsNone(online.imagem("falso", "heroi", 0, 0))

    def test_capitulo_que_muda_de_posicao_nao_herda_as_paginas_do_outro(self):
        host = self.usar(HostFalso())
        online.capitulo("falso", "heroi", 0)
        catalogo._detalhes.clear()   # releu a obra: o primeiro capítulo saiu da lista (virou VIP)
        completo = host.detalhes("heroi")
        sem_o_primeiro = dataclasses.replace(completo, capitulos=completo.capitulos[1:])
        host.pedidos.clear()
        with mock.patch.object(host, "detalhes", return_value=sem_o_primeiro):
            online.capitulo("falso", "heroi", 0)
        self.assertEqual(host.pedidos, ["https://falso.example/2"])

    def test_pedidos_ao_mesmo_tempo_leem_a_obra_uma_vez_so(self):
        host = self.usar(HostFalso())
        original, lidas = host.detalhes, []

        def devagar(obra_id):
            lidas.append(obra_id)
            time.sleep(0.05)
            return original(obra_id)

        with mock.patch.object(host, "detalhes", side_effect=devagar):
            threads = [threading.Thread(target=catalogo.abrir, args=("falso", "heroi")) for _ in range(5)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(lidas, ["heroi"])

    def test_genero_adulto_com_hifen_e_pagina_enorme(self):
        host = self.usar(HostFalso())
        for ruim in ("sem-censura", "conteudo-adulto"):
            self.assertTrue(catalogo.genero("falso", ruim)["erro"], ruim)
        self.assertEqual(catalogo.genero("falso", "acao", 10**9)["pagina"], catalogo.PAGINA_MAXIMA)


if __name__ == "__main__":
    unittest.main()
