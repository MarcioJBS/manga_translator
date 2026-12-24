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
from groq_reserva import ReservaEsgotada, ReservaGroq, ReservaIndisponivel
from limpeza import Bloco, carregar_protegidas, limpar_pagina
from tipografia import caminhos_etapas, renderizar_json

log = logging.getLogger(__name__)
logging.getLogger("google_genai").setLevel(logging.WARNING)

PROMPT = (
    "Você é um tradutor profissional de mangás para Português do Brasil (PT-BR). "
    "Localize SOMENTE estes textos: falas dentro de balões e textos narrativos dentro de "
    "caixas retangulares. "
    "IGNORE completamente efeitos sonoros e onomatopeias escritos em japonês (kana ou kanji, "
    "soltos na arte), logotipos e títulos de capa, e nomes de autor e editora: não os inclua. "
    "Onomatopeias e sons escritos em letras do nosso alfabeto DENTRO de um balão (ex.: "
    "'SNORE', 'SIGH', 'GULP') entram como um item e viram onomatopeia brasileira de scan "
    "(ex.: SNORE -> 'SNIF SNIF', SIGH -> 'AFF', GULP -> 'GLUP'); se o som já funciona em "
    "português (ex.: 'CRACK'), mantenha. "
    "Interjeições como nas scans brasileiras: HUH? -> 'HÃ?', HEY -> 'EI', WHAT?! -> 'QUÊ?!', "
    "UGH -> 'ARGH', WOW -> 'UAU', CRAP/DAMN -> 'DROGA'. "
    "Notas de tradução da scan em inglês fora dos balões (ex.: 'SFX: KACHI!') também são um "
    "item: traduza a onomatopeia ('SFX: CLIQUE!'). "
    "Traduza as falas e narrações que estiverem em inglês. "
    "Cada balão e cada caixa de narração é UM item separado: nunca junte num item só "
    "textos de balões diferentes, mesmo que sejam da mesma pessoa e estejam colados. "
    "Uma frase pode continuar de um balão para o seguinte (o texto termina sem pontuação, "
    "ex.: '...THE TEST IN' e o próximo balão continua 'FIRST PERIOD IS ALREADY OVER!'). "
    "Nesse caso traduza a frase INTEIRA junta e divida a tradução entre os balões na "
    "ordem de leitura (direita para a esquerda, de cima para baixo), cada parte terminando "
    "num ponto natural (ex.: 'O QUE VOCÊ ESTÁ FAZENDO AÍ? A PROVA DO' + 'PRIMEIRO "
    "PERÍODO JÁ ACABOU!'); nunca traduza os pedaços como frases soltas. "
    "O título do capítulo em inglês (ex.: 'Program.2' e o nome do capítulo) também é "
    "traduzido; partes com letra ou fundo diferentes são itens separados (ex.: 'Program.2' "
    "em letra branca sobre o desenho e o nome numa faixa branca = dois itens). "
    "Créditos da scan (ex.: 'TRANSLATED BY ...') não entram. "
    "Para cada texto, retorne um objeto com:\n"
    '- "original": o texto como aparece na imagem.\n'
    '- "box_2d": [ymin, xmin, ymax, xmax] normalizados de 0 a 1000 cobrindo TODAS as letras '
    "desse texto (nenhuma letra pode ficar fora da caixa), sem incluir a borda do balão "
    "ou da caixa.\n"
    '- "translation": tradução natural em PT-BR, como numa scanlation brasileira: '
    "pelo sentido e não palavra por palavra, curta como a original, no tom de quem fala "
    "(gírias e informalidade de jovem quando for o caso), com o gênero certo de quem fala e "
    "de com quem fala (olhe os personagens no quadro). Mantenha nomes próprios e "
    "honoríficos (-san, -kun, senpai). Mantenha números e símbolos como no original "
    "(ex.: '¥2,000' vira '¥2.000'); a palavra YEN vira IENES ('500 YEN' -> '500 IENES'). "
    "Use \"...\" para reticências.\n"
    "Nunca repita o original em inglês ou japonês na tradução. "
    "Retorne APENAS o array JSON puro."
)

CJK_REMINDER = (
    "\nATENÇÃO: traduza para português TODOS os textos listados (balões e caixas de narração), "
    "inclusive os que estão em inglês. Não deixe nada em inglês ou japonês. "
    "Não inclua efeitos sonoros em japonês."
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
COTA_DIARIA_MARKER = "PerDay"   # quotaId do limite diário (ex.: GenerateRequestsPerDayPerProjectPerModel)
COTA_ESPERA_PADRAO = 3600.0     # se o Google não disser quando volta, tenta de novo em 1 hora
_RETRY_DELAY_RE = re.compile(r"retryDelay'?\"?:\s*'?\"?(\d+(?:\.\d+)?)s")
INVALID_KEY_MARKERS = ("API_KEY_INVALID", "PERMISSION_DENIED")
MODEL_ERROR_MARKERS = ("503", "UNAVAILABLE")
MODEL_NOT_FOUND_MARKERS = ("404", "NOT_FOUND")
SOBRECARGA_TENTATIVAS = 12  # 503: tenta o mesmo modelo até 12 vezes (nunca cai para um inferior)
SOBRECARGA_ESPERA = 5.0     # segundos de espera (x1, x2...) entre essas tentativas...
SOBRECARGA_ESPERA_MAX = 60.0  # ...até no máximo 1 minuto cada
RPM_LIMIT = 5  # plano gratuito, por chave e modelo
TEMPO_LIMITE_MS = 180_000  # sem isto uma resposta que nunca chega trava a tradução

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
_HAS_LETTER_RE = re.compile(r"[A-Za-z\u00C0-\u024F]")
_TEM_CONTEUDO_RE = re.compile(r"[^\W_]")   # letra ou número de qualquer língua


COR_PAGINA = 25  # saturação p90 (0-255) acima disso = página colorida (capa, página de abertura)


def _pagina_colorida(image_path: Path | str) -> bool:
    hsv = np.asarray(Image.open(image_path).convert("HSV"))
    return float(np.percentile(hsv[..., 1], 90)) > COR_PAGINA


def _original_japones(bloco: dict) -> bool:
    """Em página colorida, texto em japonês é logotipo ou título de capa: não se apaga.
    (As scans de origem estão em inglês; o Gemini às vezes "traduz" o logo da capa.)
    Em página P&B fica valendo: lá é texto de tela, que ganha legenda embaixo."""
    return bool(_CJK_RE.search(bloco["original"]))


GLOSSARIO_ARQUIVO = "personagens.txt"   # na pasta do mangá: capitulos_baixados/<mangá>/


def _glossario(image_path: Path | str) -> str:
    """Lista de personagens da série (gênero, grafia), enviada junto com cada página para
    o Gemini não errar "A KOUBE" por "O KOUBE". Página em <mangá>/Cap N/originais/."""
    pasta_manga = Path(image_path).resolve().parents[2]
    arquivo = pasta_manga / GLOSSARIO_ARQUIVO
    if not arquivo.is_file():
        return ""
    linhas = [l.strip() for l in arquivo.read_text(encoding="utf-8").splitlines()
              if l.strip() and not l.lstrip().startswith("#")]
    if not linhas:
        return ""
    return ("\nPersonagens desta série (use sempre este gênero e esta grafia dos nomes):\n- "
            + "\n- ".join(linhas))


def _so_pontuacao(bloco: dict) -> bool:
    """Balão só com "...", "!!", "?": não há o que traduzir e o desenho original
    (pontos em pé, exclamações grandes) é melhor que o redesenhado. Fica intacto."""
    return not _TEM_CONTEUDO_RE.search(bloco["original"] or bloco["translation"])


class TranslationError(RuntimeError):
    pass


class CotaDiariaEsgotada(TranslationError):
    """Todas as chaves bateram o limite diário do plano gratuito. `espera` = segundos até
    a primeira chave voltar."""

    def __init__(self, espera: float):
        self.espera = espera
        horas, resto = divmod(int(espera), 3600)
        super().__init__(f"Cota diária do Gemini esgotada em todas as chaves. "
                         f"Volta em {horas}h{resto // 60:02d}min.")


def _segundos_ate_voltar(msg: str) -> float:
    m = _RETRY_DELAY_RE.search(msg)
    return float(m.group(1)) if m else COTA_ESPERA_PADRAO


class KeyPool:
    """Distribui as chamadas entre as chaves respeitando RPM_LIMIT por minuto."""

    def __init__(self, keys: list[str], rpm: int = RPM_LIMIT):
        self.keys = list(keys)
        self.rpm = rpm
        self._history: dict[str, deque[float]] = {k: deque() for k in self.keys}
        self._disabled: set[str] = set()
        self._esgotadas: dict[str, float] = {}   # chave -> momento (monotonic) em que volta
        self._lock = threading.Lock()
        self._next = 0

    def acquire(self) -> str:
        while True:
            with self._lock:
                validas = [k for k in self.keys if k not in self._disabled]
                if not validas:
                    raise TranslationError("Todas as chaves da API estão inválidas.")
                now = time.monotonic()
                active = [k for k in validas if self._esgotadas.get(k, 0.0) <= now]
                if not active:
                    raise CotaDiariaEsgotada(min(self._esgotadas[k] for k in validas) - now)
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

    def esgotar(self, key: str, segundos: float) -> None:
        """Chave bateu o limite diário: fica fora até o Google liberar de novo."""
        with self._lock:
            self._esgotadas[key] = time.monotonic() + segundos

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
        # Palavra solta igual ao original é normal ("AH...", "CRACK"): não conta
        elif len(b["original"].split()) > 1 and _HAS_LETTER_RE.search(tr) \
                and b["original"].upper() == tr.upper():
            n += 1
    return n


def _to_pixel_box(box: list[float], w: int, h: int) -> tuple[int, int, int, int] | None:
    ymin, xmin, ymax, xmax = (min(max(v, 0.0), 1000.0) / 1000.0 for v in box)
    x1, y1 = int(xmin * w), int(ymin * h)
    x2, y2 = int(xmax * w), int(ymax * h)
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _areas_unicas(blocos: list[Bloco]) -> list[Bloco]:
    """Dois textos no mesmo balão não podem escrever na mesma área: essa área é descartada
    (cada um escreve sobre o próprio texto original)."""
    cont = Counter(b.area for b in blocos if b.area is not None)
    for b in blocos:
        if b.area is not None and cont[b.area] > 1:
            b.area = None
    return blocos


class MangaTranslator:

    reserva: ReservaGroq | None = None

    def __init__(self, api_keys: list[str], models: tuple[str, ...] = CONFIG.gemini_models):
        keys = [k.strip() for k in api_keys if k.strip()]
        if not keys:
            raise ValueError("Nenhuma chave da API Gemini foi fornecida.")
        self.pool = KeyPool(keys)
        self.models = models
        self._inexistentes: set[str] = set()   # modelos que deram 404 (não voltam)
        self._model_lock = threading.Lock()
        limite = types.HttpOptions(timeout=TEMPO_LIMITE_MS)
        self._clients = {k: genai.Client(api_key=k, http_options=limite) for k in keys}
        self.lama = get_lama()
        self._lama_lock = threading.Lock()
        if CONFIG.usar_groq:
            self.reserva = ReservaGroq.de_arquivos(CONFIG.groq_keys_file, CONFIG.detector_file)
        if self.reserva:
            log.info("Reserva do Groq ligada: assume quando a cota do Gemini acabar.")

    def _modelos_validos(self) -> list[str]:
        with self._model_lock:
            validos = [m for m in self.models if m not in self._inexistentes]
        if not validos:
            raise TranslationError("Nenhum modelo Gemini configurado existe (todos deram 404).")
        return validos

    def _chamar(self, image_path: Path | str, extra: str = "") -> list[dict]:
        """Uma chamada ao Gemini, com rodízio de chaves e modelos em caso de erro.

        Toda chamada começa pelo melhor modelo (o primeiro da lista). Sobrecarga (503) é
        passageira: espera e tenta o mesmo modelo de novo (com só o flash configurado,
        nunca cai para um modelo inferior; se não voltar, a página falha e fica a original)."""
        img = Image.open(image_path).convert("RGB")
        max_attempts = max(len(self.pool.keys) * len(self.models), 6) + SOBRECARGA_TENTATIVAS
        last_error: Exception | None = None
        idx, sobrecargas = 0, 0

        for _ in range(max_attempts):
            key = self.pool.acquire()
            modelos = self._modelos_validos()
            model = modelos[idx % len(modelos)]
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
                if any(m in msg for m in KEY_ERROR_MARKERS) and COTA_DIARIA_MARKER in msg:
                    espera = _segundos_ate_voltar(msg)
                    self.pool.esgotar(key, espera)
                    log.warning("Cota diária esgotada na chave ...%s (volta em %.1fh). Trocando.",
                                key[-4:], espera / 3600)
                    continue
                if any(m in msg for m in KEY_ERROR_MARKERS):
                    self.pool.penalize(key)
                    log.warning("Cota esgotada na chave ...%s. Trocando.", key[-4:])
                elif any(m in msg for m in INVALID_KEY_MARKERS):
                    self.pool.disable(key)
                    log.error("Chave ...%s inválida. Removida desta execução.", key[-4:])
                elif any(m in msg for m in MODEL_NOT_FOUND_MARKERS):
                    with self._model_lock:
                        self._inexistentes.add(model)
                    log.warning("Modelo %s não existe (%s). Usando o seguinte.", model, msg[:120])
                elif any(m in msg for m in MODEL_ERROR_MARKERS):
                    sobrecargas += 1
                    if sobrecargas >= SOBRECARGA_TENTATIVAS:
                        if len(modelos) == 1:
                            last_error = e
                            break
                        idx, sobrecargas = idx + 1, 0
                        log.warning("Modelo %s segue sobrecarregado. Usando o seguinte nesta página.",
                                    model)
                    else:
                        espera = min(SOBRECARGA_ESPERA * sobrecargas, SOBRECARGA_ESPERA_MAX)
                        log.warning("Modelo %s sobrecarregado. Tentando de novo em %.0fs (%d/%d).",
                                    model, espera, sobrecargas, SOBRECARGA_TENTATIVAS)
                        time.sleep(espera)
                elif "Timeout" in type(e).__name__:   # httpx.ReadTimeout e afins
                    log.warning("%s não respondeu a tempo. Tentando de novo.", model)
                else:
                    raise
                last_error = e
                time.sleep(1.0)

        raise TranslationError(
            f"Gemini indisponível após {max_attempts} tentativas (último erro: {last_error})"
        )

    def detectar(self, image_path: Path | str) -> list[dict]:
        """Leitura e tradução pelo Gemini; sem cota nele, pela reserva do Groq."""
        glossario = _glossario(image_path)
        try:
            return self._detectar_gemini(image_path, glossario)
        except CotaDiariaEsgotada as gemini:
            if self.reserva is None:
                raise
            try:
                return self.reserva.ler(image_path, extra=glossario)
            except ReservaEsgotada as groq:
                raise CotaDiariaEsgotada(min(gemini.espera, groq.espera)) from groq
            except ReservaIndisponivel as groq:
                log.error("%s", groq)
                raise gemini from groq

    def _detectar_gemini(self, image_path: Path | str, glossario: str) -> list[dict]:
        """Refaz uma vez se sobrar inglês ou japonês."""
        blocks = self._chamar(image_path, extra=glossario)
        problems = _count_problems(blocks)
        if problems:
            log.warning("%d bloco(s) com problema de idioma. Tentando de novo.", problems)
            second = self._chamar(image_path, extra=glossario + CJK_REMINDER)
            if _count_problems(second) < problems:
                blocks = second
        return blocks

    def limpar(self, image_path: Path | str, blocks: list[dict]):
        """Etapa 1. Devolve (imagem_limpa, blocos_validos, caixas, info_da_limpeza)."""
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

        limpa, lama_mask, info = limpar_pagina(img, boxes, protegidas)

        if lama_mask is not None and lama_mask.any():
            t0 = time.perf_counter()
            with self._lama_lock:
                res = self.lama(Image.fromarray(limpa), Image.fromarray(lama_mask))
            limpa = np.asarray(res.convert("RGB"))
            log.info("LaMa: %.1fs (fundo com arte)", time.perf_counter() - t0)

        return limpa, validos, boxes, _areas_unicas(info)

    def translate_page(self, image_path: Path | str, output_path: Path | str) -> int:
        """Traduz uma página nas duas etapas e grava os intermediários.

        etapas/<nome>_limpa.png  imagem sem texto original
        etapas/<nome>.json       blocos com traducao, caixa e area (editável)
        """
        blocks = [b for b in self.detectar(image_path)
                  if not _so_pontuacao(b)]
        if _pagina_colorida(image_path):
            blocks = [b for b in blocks if not _original_japones(b)]
        for b in blocks:
            log.debug("bloco: %r -> %r", b["original"], b["translation"])

        limpa, validos, boxes, info = self.limpar(image_path, blocks)

        # Mantém cada bloco junto com a sua caixa e o que a limpeza achou dele.
        pares = [
            (b, box, i) for b, box, i in zip(validos, boxes, info)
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
                "texto": list(i.texto),
                "area": list(i.area) if i.area else None,
                "altura_letra": i.altura_letra,
                "fundo_arte": i.fundo_arte,
                **({"motor": b["motor"]} if "motor" in b else {}),
            }
            for b, box, i in pares
        ]}
        json_path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

        renderizar_json(limpa_path, json_path, output_path)
        return len(pares)