"""Mensagem quando o MangaDex emite um token que a própria API recusa."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from mangadex_conta import ContaMangaDex, ErroConta


class TesteErroDaConta(unittest.TestCase):
    def _erro(self, status, corpo):
        conta = ContaMangaDex()
        resposta = mock.Mock(status_code=status)
        resposta.json.side_effect = [corpo] if isinstance(corpo, dict) else corpo
        with mock.patch.object(conta, "_token", return_value="t"), \
                mock.patch.object(conta.sessao, "get", return_value=resposta):
            with self.assertRaises(ErroConta) as erro:
                conta.get("/user/history")
        return str(erro.exception)

    def test_token_sem_identificacao_explica_que_a_falha_e_do_mangadex(self):
        mensagem = self._erro(400, {"errors": [{"detail": "Invalid token sub format"}]})
        self.assertIn("Falha do MangaDex", mensagem)
        self.assertIn("criado antes de 4/12", mensagem)

    def test_outro_erro_continua_com_o_codigo(self):
        self.assertIn("400 em /user/history", self._erro(400, {"errors": [{"detail": "outra coisa"}]}))

    def test_resposta_que_nao_e_json_continua_com_o_codigo(self):
        self.assertIn("502 em /user/history", self._erro(502, ValueError("html")))


if __name__ == "__main__":
    unittest.main()
