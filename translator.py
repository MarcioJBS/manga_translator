from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import Counter, deque
from pathlib import Path

import numpy as np
import requests
from google import genai
from google.genai import types
from PIL import Image
from simple_lama_inpainting import SimpleLama

from config import CONFIG
from limpeza import carregar_protegidas, limpar_pagina
from tipografia import caminhos_etapas, renderizar_json

log = logging.getLogger(__name__)
logging.getLogger("google_genai").setLevel(logging.WARNING)

PROMPT = (
    "Você é um tradutor profissional de mangás para Português do Brasil (PT-BR). "
    "Localize SOMENTE estes textos: falas dentro de balões e textos narrativos dentro de "
    "caixas retangulares. "
    "IGNORE completamente efeitos sonoros e onomatopeias (batidas, passos, sons como "
    "'tup', 'vrum', 'tum', 'clique'), mesmo que estejam em japonês ou inglês: não os inclua. "
    "Traduza as falas e narrações que estiverem em inglês. "
    "Para cada texto, retorne um objeto com:\n"
    '- "original": o texto como aparece na imagem.\n'
    '- "box_2d": [ymin, xmin, ymax, xmax] normalizados de 0 a 1000 cobrindo TODAS as letras '
    "desse texto (nenhuma letra pode ficar fora da caixa), sem incluir a borda do balão "
    "ou da caixa.\n"
    '- "translation": tradução natural em PT-BR, mantendo o tom e o estilo da fala.\n'
    "Nunca repita o original em inglês ou japonês na tradução. "
    "Retorne APENAS o array JSON puro."
)

CJK_REMINDER = (
    "\nATENÇÃO: traduza para português TODOS os textos listados (balões e caixas de narração), "
    "inclusive os que estão em inglês. Não deixe nada em inglês ou japonês. "
    "Não inclua efeitos sonoros."
)

BLOCKS_SCHEMA = types.Schema(
    type=types.Type.ARRAY,
    items=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "original": types.Schema(type=types.Type.STRING),
            "box_2d": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.INTEGER),
            ),
            "translation": types.Schema(type=types.Type.STRING),
        },
        required=["original", "box_2d", "translation"],
    ),
)

KEY_ERROR_MARKERS = ("429", "RESOURCE_EXHAUSTED")
INVALID_KEY_MARKERS = ("API_KEY_INVALID", "PERMISSION_DENIED")
MODEL_ERROR_MARKERS = ("503", "UNAVAILABLE", "404", "NOT_FOUND")
RPM_LIMIT = 5  # plano gratuito, por chave e modelo

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
_HAS_LETTER_RE = re.compile(r"[A-Za-z\u00C0-\u024F]")


class TranslationError(RuntimeError):
    pass


class KeyPool:
    """Distribui as chamadas entre as chaves respeitando RPM_LIMIT por minuto."""

    def __init__(self, keys: list[str], rpm: int = RPM_LIMIT):
        self.keys = list(keys)
        self.rpm = rpm
        self._history: dict[str, deque[float]] = {k: deque() for k in self.keys}
        self._disabled: set[str] = set()
        self._lock = threading.Lock()
        self._next = 0

    def acquire(self) -> str:
        while True:
            with self._lock:
                active = [k for k in self.keys if k not in self._disabled]
                if not active:
                    raise TranslationError("Todas as chaves da API estão inválidas.")
                now = time.monotonic()
                n = len(active)
                for offset in range(n):
                    key = active[(self._next + offset) % n]
                    hist = self._history[key]
                    while hist and now - hist[0] >= 60.0:
                        hist.popleft()
                    if len(hist) < self.rpm:
                        hist.append(now)
                        self._next = (self._next + offset + 1) % n
                        return key
                waits = [60.0 - (now - self._history[k][0])
                         for k in active if self._history[k]]
                wait = min(waits) if waits else 0.05
            time.sleep(max(wait, 0.05))

    def penalize(self, key: str) -> None:
        with self._lock:
            hist = self._history[key]
            hist.clear()
            hist.extend([time.monotonic()] * self.rpm)

    def disable(self, key: str) -> None:
        with self._lock:
            self._disabled.add(key)


_lama: SimpleLama | None = None
_lama_lock = threading.Lock()


def get_lama() -> SimpleLama:
    global _lama
    with _lama_lock:
        if _lama is None:
            import torch
            cuda_ok = torch.cuda.is_available()
            device = "cuda" if cuda_ok else "cpu"
            if cuda_ok:
                log.info("LaMa: GPU detectada (%s)", torch.cuda.get_device_name(0))
            else:
                log.warning("LaMa: CUDA não disponível, usando CPU (será bem mais lento).")
            t0 = time.perf_counter()
            _lama = SimpleLama(device=device)
            log.info("LaMa carregado em %.1fs", time.perf_counter() - t0)
    return _lama


def _extrai_lista(raw: str) -> list:
    text = _FENCE_RE.sub("", raw.strip()).strip()
    data = json.loads(text)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    if not isinstance(data, list):
        raise TranslationError("A resposta do modelo não é uma lista.")
    return data


def parse_blocks(raw: str) -> list[dict]:
    blocks: list[dict] = []
    for item in _extrai_lista(raw):
        if not isinstance(item, dict):
            continue
        box, translation = item.get("box_2d"), item.get("translation")
        if (
            isinstance(box, list) and len(box) == 4
            and all(isinstance(v, (int, float)) for v in box)
            and isinstance(translation, str) and translation.strip()
        ):
            blocks.append({
                "box_2d": [float(v) for v in box],
                "translation": translation.strip(),
                "original": str(item.get("original") or "").strip(),
            })
    return blocks


def _count_problems(blocks: list[dict]) -> int:
    n = 0
    for b in blocks:
        tr = b["translation"]
        if _CJK_RE.search(tr):
            n += 1
        elif b["original"] and _HAS_LETTER_RE.search(tr) and b["original"].upper() == tr.upper():
            n += 1
    return n


def _to_pixel_box(box: list[float], w: int, h: int) -> tuple[int, int, int, int] | None:
    ymin, xmin, ymax, xmax = (min(max(v, 0.0), 1000.0) / 1000.0 for v in box)
    x1, y1 = int(xmin * w), int(ymin * h)
    x2, y2 = int(xmax * w), int(ymax * h)
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _areas_unicas(areas: list) -> list:
    """Dois textos no mesmo balão não podem escrever na mesma área: essa área é descartada."""
    cont = Counter(a for a in areas if a is not None)
    return [a if a is not None and cont[a] == 1 else None for a in areas]


class MangaTranslator:

    def __init__(self, api_keys: list[str], models: tuple[str, ...] = CONFIG.gemini_models):
        keys = [k.strip() for k in api_keys if k.strip()]
        if not keys:
            raise ValueError("Nenhuma chave da API Gemini foi fornecida.")
        self.pool = KeyPool(keys)
        self.models = models
        self._model_idx = 0
        self._model_lock = threading.Lock()
        self._clients = {k: genai.Client(api_key=k) for k in keys}
        self.lama = get_lama()
        self._lama_lock = threading.Lock()

    def _current_model(self) -> str:
        with self._model_lock:
            return self.models[self._model_idx]

    def _rotate_model(self) -> None:
        with self._model_lock:
            self._model_idx = (self._model_idx + 1) % len(self.models)

    def _chamar(self, image_path: Path | str, extra: str = "") -> list[dict]:
        """Uma chamada ao Gemini, com rodízio de chaves e modelos em caso de erro."""
        img = Image.open(image_path).convert("RGB")
        max_attempts = max(len(self.pool.keys) * len(self.models), 6)
        last_error: Exception | None = None

        for _ in range(max_attempts):
            key = self.pool.acquire()
            model = self._current_model()
            try:
                t0 = time.perf_counter()
                response = self._clients[key].models.generate_content(
                    model=model,
                    contents=[img, PROMPT + extra],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=BLOCKS_SCHEMA,
                        temperature=0.2,
                    ),
                )
                log.debug("Resposta bruta de %s: %s", model, response.text)
                blocks = parse_blocks(response.text or "")
                log.info("Gemini %s (chave ...%s): %.1fs, %d bloco(s)",
                         model, key[-4:], time.perf_counter() - t0, len(blocks))
                return blocks

            except (json.JSONDecodeError, TranslationError) as e:
                last_error = e
                log.warning("Resposta inválida de %s: %s", model, e)
                time.sleep(1.0)

            except (requests.ConnectionError, requests.Timeout, TimeoutError) as e:
                last_error = e
                log.warning("Falha de rede em %s: %s", model, e)
                time.sleep(2.0)

            except Exception as e:
                msg = str(e)
                if any(m in msg for m in KEY_ERROR_MARKERS):
                    self.pool.penalize(key)
                    log.warning("Cota esgotada na chave ...%s. Trocando.", key[-4:])
                elif any(m in msg for m in INVALID_KEY_MARKERS):
                    self.pool.disable(key)
                    log.error("Chave ...%s inválida. Removida desta execução.", key[-4:])
                elif any(m in msg for m in MODEL_ERROR_MARKERS):
                    self._rotate_model()
                    log.warning("Modelo %s indisponível (%s). Trocando modelo.", model, msg[:120])
                else:
                    raise
                last_error = e
                time.sleep(1.0)

        raise TranslationError(
            f"Gemini indisponível após {max_attempts} tentativas (último erro: {last_error})"
        )

    def detectar(self, image_path: Path | str) -> list[dict]:
        """Leitura e tradução. Refaz uma vez se sobrar inglês ou japonês."""
        blocks = self._chamar(image_path)
        problems = _count_problems(blocks)
        if problems:
            log.warning("%d bloco(s) com problema de idioma. Tentando de novo.", problems)
            second = self._chamar(image_path, extra=CJK_REMINDER)
            if _count_problems(second) < problems:
                blocks = second
        return blocks

    def limpar(self, image_path: Path | str, blocks: list[dict]):
        """Etapa 1. Devolve (imagem_limpa, blocos_validos, caixas, areas)."""
        img = np.asarray(Image.open(image_path).convert("RGB"))
        h, w = img.shape[:2]

        validos: list[dict] = []
        boxes: list[tuple[int, int, int, int]] = []
        for b in blocks:
            box = _to_pixel_box(b["box_2d"], w, h)
            if box is None:
                continue
            validos.append(b)
            boxes.append(box)

        protegidas = carregar_protegidas(Path(image_path).name)
        if protegidas:
            log.info("Áreas protegidas nesta página: %d", len(protegidas))

        limpa, lama_mask, areas = limpar_pagina(img, boxes, protegidas)

        if lama_mask is not None and lama_mask.any():
            t0 = time.perf_counter()
            with self._lama_lock:
                res = self.lama(Image.fromarray(limpa), Image.fromarray(lama_mask))
            limpa = np.asarray(res.convert("RGB"))
            log.info("LaMa: %.1fs (fundo com arte)", time.perf_counter() - t0)

        return limpa, validos, boxes, _areas_unicas(areas)

    def translate_page(self, image_path: Path | str, output_path: Path | str) -> int:
        """Traduz uma página nas duas etapas e grava os intermediários.

        etapas/<nome>_limpa.png  imagem sem texto original
        etapas/<nome>.json       blocos com traducao, caixa e area (editável)
        """
        blocks = self.detectar(image_path)
        for b in blocks:
            log.debug("bloco: %r -> %r", b["original"], b["translation"])

        limpa, validos, boxes, areas = self.limpar(image_path, blocks)

        # Mantém cada bloco junto com a sua caixa e a sua área.
        pares = [
            (b, box, a) for b, box, a in zip(validos, boxes, areas)
            if not _CJK_RE.search(b["translation"])
        ]

        limpa_path, json_path = caminhos_etapas(output_path)
        limpa_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(limpa).save(limpa_path)

        dados = {"blocos": [
            {
                "original": b["original"],
                "traducao": b["translation"],
                "caixa": list(box),
                "area": list(a) if a else None,
            }
            for b, box, a in pares
        ]}
        json_path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

        renderizar_json(limpa_path, json_path, output_path)
        return len(pares)