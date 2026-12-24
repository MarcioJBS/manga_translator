"""Mangás ocultos: somem das listas e só aparecem na aba escondida."""
import json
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

import catalogo
import fila_downloads as filas
import leitor
import memoria_mangadex as memoria
import ocultos
from hosts import HOSTS, Obra

MD_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
MD_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
HOSTS_POR_CODIGO = next(iter(HOSTS.values()))


class TesteOcultos(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        raiz = Path(pasta.name)
        self.biblioteca = raiz / "biblioteca"
        for nome, mid in (("A", MD_A), ("B", MD_B)):
            (self.biblioteca / nome / "Cap 1" / "originais").mkdir(parents=True)
            (self.biblioteca / nome / "info.json").write_text(json.dumps({"mangadex_id": mid}), encoding="utf-8")
        for alvo, nome, valor in ((leitor, "BIBLIOTECA", self.biblioteca), (memoria, "PASTA", raiz / "dados"),
                                  (ocultos, "ARQUIVO", raiz / "dados" / "ocultos.json")):
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        leitor.INDICE.clear()
        self.addCleanup(leitor.FILA_INDICE.esperar)

    def _servidor(self):
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), leitor.Leitor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        return f"http://127.0.0.1:{servidor.server_address[1]}"

    def _get(self, base, rota):
        with urllib.request.urlopen(base + rota, timeout=20) as resposta:
            return json.loads(resposta.read())

    def _post(self, base, corpo, cabecalhos={"X-Tobi": "1"}):
        pedido = urllib.request.Request(base + "/api/ocultos", data=json.dumps(corpo).encode(),
                                        headers=cabecalhos, method="POST")
        with urllib.request.urlopen(pedido, timeout=20) as resposta:
            return json.loads(resposta.read())

    def test_oculto_some_das_listas_e_fica_na_aba_escondida(self):
        base = self._servidor()

        self._post(base, {"id": "A", "oculto": True})

        self.assertEqual([m["id"] for m in self._get(base, "/api/mangas")], ["B"])
        pagina = self._get(base, "/api/mangas?pagina=1&id=A&id=B")
        self.assertEqual(([m["id"] for m in pagina["itens"]], pagina["total_geral"]), (["B"], 1))
        self.assertEqual([(m["id"], m["oculto"]) for m in self._get(base, "/api/ocultos")],
                         [("A", True), ("B", False)])
        self.assertEqual(len(self._get(base, "/api/mangas?todos=1")), 2)   # conquistas contam tudo

    def test_mostrar_de_novo_devolve_o_manga_as_listas(self):
        ocultos.mudar("A", True)

        ocultos.mudar("A", False)

        self.assertEqual([m["id"] for m in leitor.listar_mangas()], ["A", "B"])

    def test_oculto_some_tambem_das_listas_do_mangadex(self):
        ocultos.mudar("A", True)
        itens = [{"capitulo_id": "1", "manga_id": MD_A}, {"capitulo_id": "2", "manga_id": MD_B}]
        with mock.patch.object(memoria, "historico", return_value={"itens": itens, "erro": ""}), \
                mock.patch.object(memoria, "ler_seguidos", return_value=[{"mangadex_id": MD_A}, {"mangadex_id": MD_B}]), \
                mock.patch.object(leitor.CONTA, "configurada", return_value=False):
            historico = leitor.historico_do_mangadex(False)["itens"]
            completo = leitor.historico_do_mangadex(False, todos=True)["itens"]
            seguidos = leitor.seguidos_do_mangadex(False)["mangas"]

        self.assertEqual([h["manga_id"] for h in historico], [MD_B])
        self.assertEqual(len(completo), 2)
        self.assertEqual([m["mangadex_id"] for m in seguidos], [MD_B])

    def test_oculto_some_das_novidades_e_dos_downloads(self):
        ocultos.mudar("A", True)
        novidades = {"itens": [{"chave": f"md:{MD_A}", "pasta": None}, {"chave": "x:1", "pasta": "A"},
                               {"chave": f"md:{MD_B}", "pasta": "B"}]}
        downloads = {"andamento": [{"id": MD_A, "pasta": None}], "recentes": [{"id": "y", "pasta": "B"}]}
        base = self._servidor()
        with mock.patch.object(leitor.novidades, "resumo", return_value=novidades), \
                mock.patch.object(leitor.filas, "listar", return_value=downloads):
            novas = self._get(base, "/api/novidades")["itens"]
            baixando = self._get(base, "/api/downloads")

        self.assertEqual([i["pasta"] for i in novas], ["B"])
        self.assertEqual((baixando["andamento"], len(baixando["recentes"])), ([], 1))

    def test_recusa_pedido_de_fora_do_app_e_pasta_que_nao_existe(self):
        base = self._servidor()
        for corpo, cabecalhos, codigo in (({"id": "A", "oculto": True}, {}, 403),
                                          ({"id": "../x", "oculto": True}, {"X-Tobi": "1"}, 400),
                                          ({"id": "A", "oculto": "sim"}, {"X-Tobi": "1"}, 400)):
            with self.assertRaises(urllib.error.HTTPError) as erro:
                self._post(base, corpo, cabecalhos)
            self.assertEqual(erro.exception.code, codigo)
        self.assertEqual(ocultos.ids(), set())

    def _ocultar_de_host(self):
        info = {"titulo": "Herói do Norte", "fonte": HOSTS_POR_CODIGO.nome, "fonte_id": "heroi-do-norte"}
        (self.biblioteca / "A" / "info.json").write_text(json.dumps(info), encoding="utf-8")
        ocultos.mudar("A", True)

    def test_oculto_some_da_tela_hosts(self):
        self._ocultar_de_host()
        host = mock.Mock(url="https://falso.example")
        host.listar.return_value = [Obra("heroi-do-norte", "Herói do Norte"), Obra("outro", "Outro")]
        with mock.patch.object(catalogo, "HOSTS", {"falso": host}), \
                mock.patch.object(catalogo, "BIBLIOTECA", self.biblioteca):
            obras = catalogo.buscar("falso")["obras"]

        self.assertEqual([o["id"] for o in obras], ["outro"])

    def test_oculto_de_host_nao_aparece_pelo_id_do_download_nem_pelo_titulo(self):
        self._ocultar_de_host()
        downloads = {"andamento": [], "recentes": [
            {"id": f"{HOSTS_POR_CODIGO.codigo}~heroi-do-norte", "pasta": None, "titulo": "?"}]}
        with mock.patch.object(leitor.filas, "listar", return_value=downloads), \
                mock.patch.object(memoria, "ler_seguidos",
                                  return_value=[{"mangadex_id": MD_B, "titulo": "Heroi do norte"}]), \
                mock.patch.object(leitor.CONTA, "configurada", return_value=False):
            self.assertEqual(leitor.downloads_visiveis()["recentes"], [])
            self.assertEqual(leitor.seguidos_do_mangadex(False)["mangas"], [])

    def test_recusa_de_traducao_nao_cita_o_oculto(self):
        ocultos.mudar("A", True)
        with mock.patch.object(filas, "BIBLIOTECA", self.biblioteca), \
                mock.patch.object(filas, "_traducao_em_curso", return_value="A"), \
                mock.patch.object(filas, "_falta_traduzir", return_value=True):
            resposta = filas.iniciar_traducao("B", ["Cap 1"])

        self.assertFalse(resposta["ok"])
        self.assertNotIn("“A”", resposta["mensagem"])


if __name__ == "__main__":
    unittest.main()
