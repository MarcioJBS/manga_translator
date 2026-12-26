import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import preferencias  # noqa: E402
from hosts import HOSTS, ErroHost  # noqa: E402

UUID = "11111111-2222-3333-4444-555555555555"
TAG = "99999999-2222-3333-4444-555555555555"


def obra(classificacao="safe"):
    return {"id": UUID, "relationships": [{"type": "cover_art", "attributes": {"fileName": "a.jpg"}}],
            "attributes": {"title": {"en": "Obra"}, "contentRating": classificacao, "status": "ongoing",
                           "tags": [{"id": TAG, "attributes": {"name": {"en": "Action"}}}]}}


def capitulo(ident, numero, **extra):
    return {"id": ident, "attributes": {"chapter": numero, "pages": 10, **extra}}


class TesteHostMangaDex(unittest.TestCase):
    def setUp(self):
        self.host = HOSTS["mangadex"]
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        # os testes não leem as configurações de verdade
        remendo = mock.patch.object(preferencias, "ARQUIVO", Path(pasta.name) / "preferencias.json")
        remendo.start()
        self.addCleanup(remendo.stop)

    def api(self, respostas):
        return mock.patch.object(self.host, "_api", side_effect=respostas)

    def test_lista_tambem_as_adultas(self):
        with self.api([{"data": [obra(), obra("erotica")]}]):
            obras = self.host.listar()
        self.assertEqual([o.titulo for o in obras], ["Obra", "Obra"])
        self.assertIn(f"/{UUID}/a.jpg", obras[0].capa)

    def test_detalhe_traz_um_capitulo_por_numero_em_ordem(self):
        feed = {"total": 4, "data": [capitulo("b", "2"), capitulo("a", "1"), capitulo("c", "1"),
                                     capitulo("d", "3", externalUrl="https://x")]}
        with self.api([{"data": obra()}, feed]):
            d = self.host.detalhes(UUID)
        self.assertEqual([c.nome for c in d.capitulos], ["Capítulo 1", "Capítulo 2"])
        self.assertEqual(d.chaves, {"Ação": TAG})

    def test_capa_so_de_endereco_valido(self):
        with mock.patch.object(self.host.sessao, "get") as pedido:
            self.assertIsNone(self.host.capa(UUID, "../segredo"))
            self.assertIsNone(self.host.capa("x", "a.jpg.512.jpg"))
        pedido.assert_not_called()

    def test_recusa_obra_adulta_com_sinal_de_menor(self):
        escolar, idade = obra("pornographic"), obra("erotica")
        escolar["attributes"]["tags"] = [{"id": TAG, "attributes": {"name": {"en": "School Life"}}}]
        idade["attributes"]["description"] = {"en": "She is 15 years old."}
        for proibida in (escolar, idade):
            with self.api([{"data": proibida}]), self.assertRaises(ErroHost):
                self.host.detalhes(UUID)

    def test_recusa_temas_proibidos(self):
        proibida = obra()
        proibida["attributes"]["tags"] = [{"id": TAG, "attributes": {"name": {"en": "Loli"}}}]
        with self.api([{"data": [proibida]}]):
            self.assertEqual(self.host.listar(), [])
        with self.api([{"data": proibida}]), self.assertRaises(ErroHost):
            self.host.detalhes(UUID)

    def test_grupo_bloqueado_e_idioma_preferido(self):
        preferencias.salvar({"idiomas_capitulos": ["pt-br", "en"], "grupos_bloqueados": ["Ruim"]})
        ruim = {"type": "scanlation_group", "attributes": {"name": "ruim"}}
        feed = {"total": 3, "data": [capitulo("e", "1", translatedLanguage="en"),
                                     capitulo("p", "1", translatedLanguage="pt-br"),
                                     {**capitulo("r", "2", translatedLanguage="pt-br"), "relationships": [ruim]}]}
        with self.api([{"data": obra()}, feed]):
            d = self.host.detalhes(UUID)
        self.assertEqual([c.url.rsplit("/", 1)[-1] for c in d.capitulos], ["p"])

    def test_filtro_ignora_valor_desconhecido_e_bloqueia_genero(self):
        preferencias.salvar({"tags_bloqueadas": [TAG]})
        with self.api([{"data": []}]) as api:
            self.host.filtrar(1, "", {"ordem": "x", "status": ["ongoing", "y"], "classificacao": ["erotica"]})
        consulta = api.call_args.kwargs
        self.assertEqual(consulta["excludedTags[]"], [TAG])
        self.assertEqual(consulta["status[]"], ["ongoing"])
        self.assertEqual(consulta["contentRating[]"], ["erotica"])


if __name__ == "__main__":
    unittest.main()
