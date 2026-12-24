"""Capítulo de host interrompido no meio não pode ser tratado como baixado.

Rodar: venv\Scripts\python.exe -m unittest discover -s tests
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import baixar_host  # noqa: E402
from hosts import Capitulo  # noqa: E402

PAGINAS = 3


class Resposta:
    headers = {"content-type": "image/jpeg"}
    content = b"imagem"

    def raise_for_status(self) -> None:
        pass


class HostFalso:
    nome = "Falso"
    url = "https://falso.test"
    intervalo = 0.0

    def __init__(self, cai_na: str = "") -> None:
        self.cai_na = cai_na
        self.pedidas: list[str] = []
        self.sessao = self

    def paginas(self, cap) -> list[str]:
        return [f"{self.url}/{i}.jpg" for i in range(1, PAGINAS + 1)]

    def cabecalhos_imagem(self) -> dict:
        return {}

    def get(self, url: str, **_) -> Resposta:
        if self.cai_na and url.endswith(self.cai_na):
            raise KeyboardInterrupt   # como fechar o app: nenhum "except Exception" trata
        self.pedidas.append(url.rsplit("/", 1)[-1])
        return Resposta()


class CapituloInterrompido(unittest.TestCase):
    def setUp(self) -> None:
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.obra = Path(temporaria.name)
        campos = {c: None for c in Capitulo.__dataclass_fields__}
        self.cap = Capitulo(**{**campos, "numero": 1.0, "nome": "Cap 1"})

    def baixar(self, host: HostFalso) -> str:
        return baixar_host.baixar_capitulo(host, self.cap, self.obra)

    def traduzidas(self) -> list[str]:
        return sorted(p.name for p in (self.obra / "Cap 1" / "traduzidas_ptbr").iterdir())

    def test_retoma_e_baixa_so_o_que_falta(self) -> None:
        with self.assertRaises(KeyboardInterrupt):
            self.baixar(HostFalso(cai_na="3.jpg"))
        segundo = HostFalso()
        self.baixar(segundo)
        self.assertEqual(segundo.pedidas, ["3.jpg"])
        self.assertEqual(self.traduzidas(), ["001.jpg", "002.jpg", "003.jpg"])

    def test_capitulo_completo_nao_pede_de_novo(self) -> None:
        self.baixar(HostFalso())
        segundo = HostFalso()
        self.assertIn("já baixado", self.baixar(segundo))
        self.assertEqual(segundo.pedidas, [])


if __name__ == "__main__":
    unittest.main()
