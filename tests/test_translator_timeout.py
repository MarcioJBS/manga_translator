"""O Gemini que não responde não pode travar a tradução.

Rodar: venv\Scripts\python.exe -m unittest discover -s tests
"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tradutor"))

import httpx2  # noqa: E402
from PIL import Image  # noqa: E402

import translator  # noqa: E402


class SemResposta(unittest.TestCase):
    def test_cliente_tem_tempo_limite(self) -> None:
        with mock.patch.object(translator.genai, "Client") as cliente, \
                mock.patch.object(translator, "get_lama"):
            translator.MangaTranslator(["chave-falsa"], ["modelo"])
        self.assertEqual(cliente.call_args.kwargs["http_options"].timeout,
                         translator.TEMPO_LIMITE_MS)

    def test_estouro_do_tempo_tenta_de_novo(self) -> None:
        resposta = mock.Mock(text="[]")
        chamar = mock.Mock(side_effect=[httpx2.ReadTimeout("sem resposta"), resposta])
        tr = translator.MangaTranslator.__new__(translator.MangaTranslator)
        tr.models = ["modelo"]
        tr._inexistentes = set()
        tr._model_lock = threading.Lock()
        tr.pool = mock.Mock(keys=["chave-falsa"])
        tr.pool.acquire.return_value = "chave-falsa"
        tr._clients = {"chave-falsa": mock.Mock(models=mock.Mock(generate_content=chamar))}
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(translator.time, "sleep"):
            imagem = Path(pasta) / "001.png"
            Image.new("RGB", (8, 8)).save(imagem)
            self.assertEqual(tr._chamar(imagem), [])
        self.assertEqual(chamar.call_count, 2)


if __name__ == "__main__":
    unittest.main()
