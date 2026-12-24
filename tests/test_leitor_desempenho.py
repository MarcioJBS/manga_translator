"""Leituras de disco por mangá e compressão das respostas."""
import gzip
import json
import os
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

import leitor


class TesteDesempenho(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.biblioteca = Path(pasta.name)
        for i in range(30):
            manga = self.biblioteca / f"Manga {i:02d}"
            (manga / "Cap 1" / "originais").mkdir(parents=True)
            (manga / "info.json").write_text(json.dumps({"descricao": "texto " * 50}), encoding="utf-8")
        troca = mock.patch.object(leitor, "BIBLIOTECA", self.biblioteca)
        troca.start()
        self.addCleanup(troca.stop)

    def _servidor(self):
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), leitor.Leitor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        return f"http://127.0.0.1:{servidor.server_address[1]}"

    def _pedir(self, url, **cabecalhos):
        return urllib.request.urlopen(urllib.request.Request(url, headers=cabecalhos), timeout=20)

    def test_pagina_so_le_os_capitulos_dos_mangas_que_mostra(self):
        with mock.patch.object(leitor, "_capitulos", wraps=leitor._capitulos) as capitulos:
            r = leitor.pagina_de_mangas({"pagina": ["2"], "por_pagina": ["5"]})
        self.assertEqual((capitulos.call_count, r["total"], r["itens"][0]["id"]), (5, 30, "Manga 05"))

    def test_capitulo_sem_mudanca_nao_e_listado_de_novo_e_pagina_nova_aparece(self):
        originais = self.biblioteca / "Manga 00" / "Cap 1" / "originais"
        manga = self.biblioteca / "Manga 00"
        os.utime(originais, ns=(10**18, 10**18))   # pasta parada há tempo: pode ir para o cache
        self.assertEqual(leitor.resumo_manga(manga)["capitulos"][0]["total"], 0)
        with mock.patch.object(Path, "iterdir", side_effect=AssertionError("listou de novo")):
            self.assertEqual(leitor._imagens(originais), [])
        (originais / "001.jpg").write_bytes(b"x")
        os.utime(originais, ns=(11 * 10**17, 11 * 10**17))
        self.assertEqual(leitor.resumo_manga(manga)["capitulos"][0]["total"], 1)

    def test_pasta_mexida_agora_nao_confia_na_data(self):
        originais = self.biblioteca / "Manga 00" / "Cap 1" / "originais"
        data = originais.stat().st_mtime_ns
        self.assertEqual(leitor._imagens(originais), [])
        (originais / "001.jpg").write_bytes(b"x")
        os.utime(originais, ns=(data, data))   # o Windows às vezes não muda a data da pasta
        self.assertEqual(leitor._imagens(originais), ["001.jpg"])

    def test_arquivo_travado_por_um_instante_nao_fica_guardado(self):
        manga = self.biblioteca / "Manga 01"
        (manga / "info.json").write_text('{"titulo": "Travado"}', encoding="utf-8")
        os.utime(manga / "info.json", ns=(10**18, 10**18))
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("antivírus")):
            with self.assertLogs("leitor", "WARNING"):
                self.assertEqual(leitor.dados_do_manga(manga)["titulo"], "Manga 01")
        self.assertEqual(leitor.dados_do_manga(manga)["titulo"], "Travado")

    def test_info_json_sem_mudanca_nao_e_relido(self):
        for info in self.biblioteca.glob("*/info.json"):
            os.utime(info, ns=(10**18, 10**18))
        leitor.locais_por_mangadex()
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("releu")):
            leitor.locais_por_mangadex()

    def test_info_json_alterado_e_relido(self):
        manga = self.biblioteca / "Manga 00"
        leitor.dados_do_manga(manga)
        (manga / "info.json").write_text(json.dumps({"titulo": "Novo nome"}), encoding="utf-8")
        self.assertEqual(leitor.dados_do_manga(manga)["titulo"], "Novo nome")

    def test_json_e_javascript_saem_comprimidos_quando_o_navegador_aceita(self):
        base = self._servidor()
        for rota in ("/api/mangas", "/app.js", "/estilo.css", "/"):
            with self._pedir(base + rota, **{"Accept-Encoding": "gzip, br"}) as r:
                self.assertEqual(r.headers["Content-Encoding"], "gzip", rota)
                self.assertTrue(gzip.decompress(r.read()), rota)
        with self._pedir(base + "/api/mangas") as r:
            self.assertIsNone(r.headers["Content-Encoding"])
            self.assertEqual(len(json.loads(r.read())), 30)

    def test_arquivo_que_o_navegador_ja_tem_responde_304(self):
        base = self._servidor()
        with self._pedir(base + "/app.js", **{"Accept-Encoding": "gzip"}) as r:
            self.assertIn("javascript", r.headers["Content-Type"])
            etag = r.headers["ETag"]
        with self.assertRaises(urllib.error.HTTPError) as erro:
            self._pedir(base + "/app.js", **{"Accept-Encoding": "gzip", "If-None-Match": etag})
        self.assertEqual(erro.exception.code, 304)


if __name__ == "__main__":
    unittest.main()
