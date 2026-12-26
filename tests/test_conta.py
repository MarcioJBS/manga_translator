"""Conta do próprio app e as rotas dela."""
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import conta_api  # noqa: E402
import leitor  # noqa: E402
from conta_local import TENTATIVAS, Contas, ErroLogin  # noqa: E402

SENHA = "senha-de-teste"


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "conta.json"
        self.contas = Contas(self.arquivo)


class TesteContas(Base):
    def criar(self):
        return self.contas.criar("Teste", "teste@exemplo.test", SENHA)

    def test_cria_sem_gravar_a_senha_nem_o_codigo(self):
        codigo = self.criar()
        texto = self.arquivo.read_text(encoding="utf-8")
        self.assertNotIn(SENHA, texto)
        self.assertNotIn(codigo, texto)
        self.assertEqual(self.contas.usuario(codigo)["nome"], "Teste")

    def test_entra_pelo_nome_ou_email_e_sai(self):
        self.criar()
        codigo = self.contas.entrar("TESTE@exemplo.test", SENHA)
        self.assertIsNotNone(self.contas.usuario(self.contas.entrar("teste", SENHA)))
        self.contas.sair(codigo)
        self.assertIsNone(self.contas.usuario(codigo))

    def test_uma_conta_so(self):
        self.criar()
        with self.assertRaises(ErroLogin):
            self.criar()

    def test_trava_depois_de_varios_erros(self):
        self.criar()
        for _ in range(TENTATIVAS):
            with self.assertRaises(ErroLogin):
                self.contas.entrar("teste", "errada-errada")
        with self.assertRaisesRegex(ErroLogin, "Espere"):
            self.contas.entrar("teste", SENHA)

    def test_trocar_a_senha_encerra_as_outras_sessoes(self):
        antiga = self.criar()
        nova = self.contas.mudar_senha(antiga, SENHA, "outra-senha-de-teste")
        self.assertIsNone(self.contas.usuario(antiga))
        self.assertIsNotNone(self.contas.usuario(nova))

    def test_apagar_pede_a_senha(self):
        codigo = self.criar()
        with self.assertRaises(ErroLogin):
            self.contas.apagar(codigo, "errada-errada")
        self.contas.apagar(codigo, SENHA)
        self.assertFalse(self.contas.existe())


class TesteRotas(Base):
    def setUp(self):
        super().setUp()
        remendo = mock.patch.object(conta_api, "CONTAS", self.contas)
        remendo.start()
        self.addCleanup(remendo.stop)
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), leitor.Leitor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.base = f"http://127.0.0.1:{servidor.server_address[1]}"

    def pedir(self, rota, corpo=None, **cabecalhos):
        dados = None if corpo is None else json.dumps(corpo).encode()
        pedido = urllib.request.Request(self.base + rota, data=dados, headers=cabecalhos)
        with urllib.request.urlopen(pedido, timeout=10) as r:
            return json.loads(r.read()), r.headers

    def test_cookie_protegido_mantem_a_sessao(self):
        conta = {"nome": "Teste", "email": "teste@exemplo.test", "senha": SENHA}
        resposta, cabecalhos = self.pedir("/api/conta/criar", conta, **{"X-Tobi": "1"})
        self.assertTrue(resposta["ok"])
        cookie = cabecalhos["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        dados, _ = self.pedir("/api/conta", Cookie=cookie.split(";")[0])
        self.assertEqual(dados["usuario"]["nome"], "Teste")

    def test_recusa_pedido_de_fora(self):
        for rota, corpo, cabecalhos in (("/api/conta/sair", {}, {}),
                                        ("/api/conta/sair", {}, {"X-Tobi": "1", "Host": "outro.exemplo"}),
                                        ("/api/conta", None, {"Host": "outro.exemplo"})):
            with self.assertRaises(urllib.error.HTTPError) as erro:
                self.pedir(rota, corpo, **cabecalhos)
            self.assertEqual(erro.exception.code, 403)
            erro.exception.close()

    def recusado(self, rota, metodo="GET"):
        pedido = urllib.request.Request(self.base + rota, headers={"Host": "outro.exemplo"}, method=metodo)
        with self.assertRaises(urllib.error.HTTPError) as erro:
            urllib.request.urlopen(pedido, timeout=10)
        erro.exception.close()
        return erro.exception.code

    def test_nenhuma_leitura_aceita_outro_endereco(self):
        for rota in ("/", "/app.js", "/api/mangas", "/api/ocultos", "/api/mangadex/historico", "/img/x/1.jpg"):
            self.assertEqual(self.recusado(rota), 403, rota)
        self.assertEqual(self.recusado("/app.js", "HEAD"), 403)

    def test_nenhuma_pagina_pode_embutir_o_app(self):
        for rota in ("/", "/app.js", "/api/conta"):
            with urllib.request.urlopen(self.base + rota, timeout=10) as r:
                self.assertEqual(r.headers["X-Frame-Options"], "DENY", rota)
                self.assertEqual(r.headers["Content-Security-Policy"], "frame-ancestors 'none'", rota)


if __name__ == "__main__":
    unittest.main()
