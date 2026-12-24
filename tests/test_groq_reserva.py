"""Reserva do Groq: o detector diz onde está o texto e o Groq lê e traduz cada número.
Nada aqui usa rede nem o modelo do detector."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tradutor"))
from groq_reserva import REVISOR, ReservaEsgotada, ReservaGroq, folha_de_recortes, ordenar, unicas  # noqa: E402


class Resposta:
    def __init__(self, status=200, itens=None, motivo="stop", headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.text = ""
        conteudo = json.dumps({"itens": itens or []})
        self._corpo = {"choices": [{"message": {"content": conteudo}, "finish_reason": motivo}]}

    def json(self):
        return self._corpo


def item(n, traducao="OI", original="HI"):
    return {"n": n, "original": original, "translation": traducao}


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pagina = Path(pasta.name) / "001.jpg"
        Image.new("RGB", (1000, 1000), "white").save(self.pagina)
        self.esperas: list[float] = []
        self.pedidos = 0
        self.chaves_usadas: list[str] = []
        self.revisao = Resposta(500)   # por padrão a revisão não responde

    def reserva(self, respostas, caixas, chaves=("a",)):
        fila = iter(respostas)

        def post(*_args, **kwargs):
            if kwargs["json"]["model"] == REVISOR:
                return self.revisao
            self.pedidos += 1
            self.chaves_usadas.append(kwargs["headers"]["Authorization"].split()[-1])
            return next(fila)

        return ReservaGroq(list(chaves), lambda _img: caixas, post=post, dormir=self.esperas.append)


class OrdemEDuplicatas(unittest.TestCase):
    def test_ordem_de_manga_e_da_direita_para_a_esquerda(self):
        esquerda, direita, baixo = (10, 10, 100, 100), (500, 20, 600, 110), (300, 500, 400, 600)
        self.assertEqual(ordenar([esquerda, baixo, direita]), [direita, esquerda, baixo])

    def test_caixa_repetida_dentro_de_outra_e_descartada(self):
        grande, repetida, outra = (0, 0, 100, 100), (10, 10, 90, 90), (200, 200, 300, 300)
        self.assertEqual(unicas([grande, repetida, outra]), [grande, outra])


class Leitura(Base):
    def test_devolve_blocos_no_formato_do_gemini_com_a_caixa_do_detector(self):
        r = self.reserva([Resposta(itens=[item(1, "OLÁ", "HELLO")])], [(100, 200, 300, 400)])
        (bloco,) = r.ler(self.pagina)
        self.assertEqual(bloco["translation"], "OLÁ")
        self.assertEqual(bloco["original"], "HELLO")
        self.assertEqual(bloco["motor"], "groq")
        ymin, xmin, ymax, xmax = bloco["box_2d"]
        self.assertTrue(190 <= ymin <= 200 and 90 <= xmin <= 100)
        self.assertTrue(400 <= ymax <= 410 and 300 <= xmax <= 310)

    def test_item_sem_traducao_ou_com_numero_inexistente_fica_de_fora(self):
        r = self.reserva([Resposta(itens=[item(1, ""), item(9)])], [(100, 200, 300, 400)])
        self.assertEqual(r.ler(self.pagina), [])

    def test_pagina_sem_texto_nao_gasta_pedido(self):
        r = self.reserva([], [])
        self.assertEqual(r.ler(self.pagina), [])
        self.assertEqual(self.pedidos, 0)

    def test_resposta_cortada_e_refeita_em_duas_metades(self):
        caixas = [(600, 10, 700, 100), (100, 10, 200, 100)]
        r = self.reserva([Resposta(motivo="length"), Resposta(itens=[item(1, "UM")]),
                          Resposta(itens=[item(2, "DOIS")])], caixas)
        self.assertEqual([b["translation"] for b in r.ler(self.pagina)], ["UM", "DOIS"])


class Revisao(Base):
    """O modelo de imagem lê; um modelo de texto revisa o português da página toda."""

    CAIXAS = [(100, 200, 300, 400)]

    def test_a_revisao_substitui_o_rascunho(self):
        self.revisao = Resposta(itens=[{"n": 1, "translation": "ESCUTA!"}])
        r = self.reserva([Resposta(itens=[item(1, "OUVIME!", "LISTEN!")])], self.CAIXAS)
        self.assertEqual(r.ler(self.pagina)[0]["translation"], "ESCUTA!")

    def test_revisao_que_falha_mantem_o_rascunho(self):
        r = self.reserva([Resposta(itens=[item(1, "OI")])], self.CAIXAS)
        self.assertEqual(r.ler(self.pagina)[0]["translation"], "OI")

    def test_texto_lido_em_japones_fica_intacto(self):
        r = self.reserva([Resposta(itens=[item(1, "FILME", "映画")])], self.CAIXAS)
        self.assertEqual(r.ler(self.pagina), [])


class FolhaDeRecortes(Base):
    """Na página inteira o modelo troca os números de caixas vizinhas; cada texto vai
    também recortado, ao lado do seu número."""

    def test_vao_a_pagina_e_a_folha_de_recortes(self):
        corpos = []

        def post(*_args, **kwargs):
            if kwargs["json"]["model"] == REVISOR:
                return Resposta(500)
            corpos.append(kwargs["json"])
            return Resposta(itens=[item(1), item(2)])

        caixas = [(600, 10, 700, 100), (100, 10, 200, 100)]
        ReservaGroq(["a"], lambda _img: caixas, post=post).ler(self.pagina)
        partes = corpos[0]["messages"][0]["content"]
        self.assertEqual([p["type"] for p in partes], ["text", "image_url", "image_url"])

    def test_folha_abre_colunas_em_vez_de_crescer_para_baixo(self):
        pagina = Image.new("RGB", (600, 900), "white")
        folha = folha_de_recortes(pagina, [(10, 10, 210, 210)] * 12, [*range(1, 13)])
        self.assertLessEqual(folha.height, 1400)
        self.assertGreater(folha.width, 400)


class Limites(Base):
    CAIXAS = [(100, 200, 300, 400)]

    def test_limite_por_minuto_espera_e_tenta_de_novo(self):
        r = self.reserva([Resposta(429, headers={"retry-after": "20"}), Resposta(itens=[item(1)])],
                         self.CAIXAS)
        self.assertEqual(len(r.ler(self.pagina)), 1)
        self.assertEqual(len(self.esperas), 1)
        self.assertAlmostEqual(self.esperas[0], 21.0, delta=1)

    def test_chave_no_limite_passa_a_vez_sem_esperar(self):
        r = self.reserva([Resposta(429, headers={"retry-after": "20"}), Resposta(itens=[item(1)])],
                         self.CAIXAS, chaves=("a", "b"))
        self.assertEqual(len(r.ler(self.pagina)), 1)
        self.assertEqual(self.esperas, [])
        self.assertEqual(self.chaves_usadas, ["a", "b"])

    def test_cada_pedido_vai_para_a_chave_seguinte(self):
        r = self.reserva([Resposta(itens=[item(1)])] * 3, self.CAIXAS, chaves=("a", "b"))
        for _ in range(3):
            r.ler(self.pagina)
        self.assertEqual(self.chaves_usadas, ["a", "b", "a"])

    def test_limite_do_dia_em_todas_as_chaves_avisa_quando_volta(self):
        r = self.reserva([Resposta(429, headers={"retry-after": "3600"})] * 2,
                         self.CAIXAS, chaves=("a", "b"))
        with self.assertRaises(ReservaEsgotada) as erro:
            r.ler(self.pagina)
        self.assertAlmostEqual(erro.exception.espera, 3600, delta=5)
        self.assertEqual(self.esperas, [])


class ReservaNoTradutor(Base):
    """Quando o Gemini acaba a cota, o tradutor passa a ler com a reserva."""

    def tradutor(self, reserva):
        import translator

        tr = translator.MangaTranslator.__new__(translator.MangaTranslator)
        tr.reserva = reserva

        def sem_cota(*_args, **_kwargs):
            raise translator.CotaDiariaEsgotada(7200)

        tr._chamar = sem_cota
        pagina = self.pagina.parent / "Cap 1" / "originais" / "001.jpg"
        pagina.parent.mkdir(parents=True)
        self.pagina.replace(pagina)
        self.pagina = pagina
        return translator, tr

    def test_usa_a_reserva_quando_a_cota_do_gemini_acaba(self):
        _, tr = self.tradutor(self.reserva([Resposta(itens=[item(1, "OI")])], [(100, 200, 300, 400)]))
        self.assertEqual([b["translation"] for b in tr.detectar(self.pagina)], ["OI"])

    def test_sem_reserva_continua_esperando_o_gemini(self):
        translator, tr = self.tradutor(None)
        with self.assertRaises(translator.CotaDiariaEsgotada):
            tr.detectar(self.pagina)

    def test_groq_recusando_a_chave_volta_a_esperar_o_gemini(self):
        translator, tr = self.tradutor(self.reserva([Resposta(401)], [(100, 200, 300, 400)]))
        with self.assertRaises(translator.CotaDiariaEsgotada) as erro:
            tr.detectar(self.pagina)
        self.assertEqual(erro.exception.espera, 7200)

    def test_as_duas_esgotadas_esperam_a_que_volta_primeiro(self):
        translator, tr = self.tradutor(
            self.reserva([Resposta(429, headers={"retry-after": "600"})], [(100, 200, 300, 400)]))
        with self.assertRaises(translator.CotaDiariaEsgotada) as erro:
            tr.detectar(self.pagina)
        self.assertLess(erro.exception.espera, 700)


if __name__ == "__main__":
    unittest.main()
