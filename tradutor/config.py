from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    output_dir: Path = BASE_DIR.parent / "capitulos_baixados"   # pasta compartilhada com o app
    keys_file: Path = BASE_DIR / "gemini_keys.txt"
    translated_subdir: str = "traduzidas_ptbr"
    # Reserva do Groq quando a cota do Gemini acaba. Desligada: a página só é feita pelo
    # melhor modelo, e sem cota o programa espera. Se ligar, precisa dos dois arquivos.
    usar_groq: bool = False
    groq_keys_file: Path = BASE_DIR / "groq_keys.txt"
    detector_file: Path = BASE_DIR / "modelos" / "detector.onnx"

    # Confirme os nomes na documentação oficial da Google antes de usar.
    # Só o flash: os lite traduzem pior, e qualidade vem antes de velocidade.
    # Com sobrecarga, o programa espera e tenta o flash de novo (translator.py).
    gemini_models: tuple[str, ...] = ("gemini-3.5-flash",)
    # Fonte do texto traduzido: qualquer .ttf/.otf colocado na pasta "fontes" é usado
    # primeiro (se houver mais de um, vale o primeiro em ordem alfabética). A fonte
    # precisa ter acentos (ã, ç, é...). Sem arquivo lá, tenta os nomes abaixo.
    fonts_dir: Path = BASE_DIR / "fontes"
    # arialbd.ttf existe no Windows; DejaVu é comum no Linux.
    # A pasta "fontes" já traz a Comic Neue Bold (licença OFL, livre). Para ficar igual
    # às scans, ponha lá a fonte de quadrinho que preferir (ex.: Anime Ace, Wild Words).
    font_candidates: tuple[str, ...] = ("comicbd.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
    font_sizes: tuple[int, ...] = tuple(range(36, 7, -1))  # 36 até 8
    min_font_size: int = 8
    texto_maiusculo: bool = True  # balões de mangá usam MAIÚSCULAS

    mask_pad: int = 0         # margem extra ao redor de cada caixa de texto
    page_delay: float = 0.2    # pausa entre downloads (rate-limit do MangaDex)


CONFIG = Config()