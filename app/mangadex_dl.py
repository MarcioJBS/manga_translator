from __future__ import annotations

import os
import re
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config_app import CONFIG

API_BASE = "https://api.mangadex.org"
API_TIMEOUT = 15
IMG_TIMEOUT = 30
PARALELO = 4   # imagens baixadas ao mesmo tempo dentro de um capítulo

_CHAPTER_URL_RE = re.compile(r"chapter/([a-f0-9\-]{36})")
_CHAPTER_ID_RE = re.compile(r"^[a-f0-9\-]{36}$")
_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_TITLE_LANG_PREF = ("pt-br", "en", "ja-ro", "ja")


class MangaDexError(Exception):
    """Erro esperado ao falar com o MangaDex (pode ser mostrado ao usuário)."""


@dataclass(frozen=True)
class ChapterInfo:
    chapter_id: str
    manga_title: str
    number: str | None


def safe_name(text: str, max_len: int = 120) -> str:
    """Remove caracteres que o Windows não aceita em nomes de pasta."""
    cleaned = _INVALID_CHARS_RE.sub("_", text).strip(" .")
    return (cleaned or "sem_nome")[:max_len]


def _pick_title(titles: dict) -> str | None:
    for lang in _TITLE_LANG_PREF:
        if titles.get(lang):
            return titles[lang]
    return next((v for v in titles.values() if v), None)


class MangaDexDownloader:

    def __init__(self, output_dir: Path | str | None = None,
                 request_delay: float = CONFIG.page_delay):
        self.output_dir = Path(output_dir) if output_dir else CONFIG.output_dir
        self.request_delay = request_delay

        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "MangaTranslatorApp/1.0"})
        retry = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def extract_chapter_id(self, url_or_id: str) -> str:
        text = url_or_id.strip()
        match = _CHAPTER_URL_RE.search(text)
        if match:
            return match.group(1)
        if _CHAPTER_ID_RE.match(text):
            return text
        raise MangaDexError("URL ou ID de capítulo do MangaDex inválido.")

    def get_chapter_info(self, chapter_id: str) -> ChapterInfo:
        """Busca o nome do mangá e o número do capítulo."""
        resp = self.session.get(
            f"{API_BASE}/chapter/{chapter_id}",
            params={"includes[]": ["manga"]},
            timeout=API_TIMEOUT,
        )
        if resp.status_code == 404:
            raise MangaDexError("Capítulo não encontrado no MangaDex.")
        resp.raise_for_status()

        data = resp.json().get("data", {})
        number = (data.get("attributes") or {}).get("chapter")

        manga_title = "Mangá desconhecido"
        for rel in data.get("relationships", []):
            if rel.get("type") == "manga":
                titles = (rel.get("attributes") or {}).get("title") or {}
                manga_title = _pick_title(titles) or manga_title
                break

        return ChapterInfo(
            chapter_id=chapter_id,
            manga_title=manga_title,
            number=str(number) if number else None,
        )

    def chapter_dir(self, info: ChapterInfo) -> Path:
        """Pasta do capítulo: <saída>/<mangá>/Cap <número>."""
        if info.number:
            cap = f"Cap {info.number}"
        else:
            cap = f"Cap sem numero ({info.chapter_id[:8]})"
        return self.output_dir / safe_name(info.manga_title) / safe_name(cap)

    def _fetch_server_info(self, chapter_id: str) -> dict:
        resp = self.session.get(
            f"{API_BASE}/at-home/server/{chapter_id}", timeout=API_TIMEOUT
        )
        if resp.status_code == 404:
            raise MangaDexError("Capítulo não encontrado no MangaDex.")
        resp.raise_for_status()
        data = resp.json()

        if data.get("result") != "ok" or not data.get("chapter") or data.get("externalUrl"):
            raise MangaDexError(
                "Este capítulo não tem páginas hospedadas no MangaDex (pode ser externo)."
            )
        return data

    def _download(self, img_url: str, dest: Path) -> None:
        tmp = dest.with_name(dest.name + ".part")
        resp = self.session.get(img_url, timeout=IMG_TIMEOUT)
        resp.raise_for_status()
        tmp.write_bytes(resp.content)
        os.replace(tmp, dest)

    def iter_pages(self, chapter_id: str, data_saver: bool,
                   originais_dir: Path) -> Iterator[tuple[int, int, Path]]:
        """Baixa as páginas, PARALELO por vez, e devolve (índice, total, caminho) sempre em ordem."""
        data = self._fetch_server_info(chapter_id)

        chapter = data["chapter"]
        folder = "dataSaver" if data_saver else "data"
        files = chapter.get(folder) or []
        if not files:
            raise MangaDexError("Capítulo sem páginas disponíveis.")

        originais_dir.mkdir(parents=True, exist_ok=True)

        base_url, chapter_hash = data["baseUrl"], chapter["hash"]
        total = len(files)

        with ThreadPoolExecutor(max_workers=PARALELO) as pool:
            tarefas = []
            for idx, filename in enumerate(files, start=1):
                local = originais_dir / f"{idx:03d}{Path(filename).suffix}"
                pronto = local.exists() and local.stat().st_size > 0
                futuro = None if pronto else pool.submit(
                    self._baixar_pagina, f"{base_url}/{folder}/{chapter_hash}/{filename}", local)
                tarefas.append((idx, local, futuro))
            try:
                for idx, local, futuro in tarefas:
                    if futuro is not None:
                        futuro.result()   # se a página falhou, o erro sobe aqui
                    yield idx, total, local
            except BaseException:
                for _, _, futuro in tarefas:
                    if futuro is not None:
                        futuro.cancel()
                raise

    def _baixar_pagina(self, img_url: str, dest: Path) -> None:
        self._download(img_url, dest)
        time.sleep(self.request_delay)