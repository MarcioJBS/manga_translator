from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    output_dir: Path = BASE_DIR / "capitulos_baixados"
    keys_file: Path = BASE_DIR / "gemini_keys.txt"
    translated_subdir: str = "traduzidas_ptbr"

    # Confirme os nomes na documentação oficial da Google antes de usar.
    gemini_models: tuple[str, ...] = (
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
    )
    # Fonte do texto traduzido: qualquer .ttf/.otf colocado na pasta "fontes" é usado
    # primeiro (se houver mais de um, vale o primeiro em ordem alfabética). A fonte
    # precisa ter acentos (ã, ç, é...). Sem arquivo lá, tenta os nomes abaixo.
    fonts_dir: Path = BASE_DIR / "fontes"
    # arialbd.ttf existe no Windows; DejaVu é comum no Linux.
    font_candidates: tuple[str, ...] = ("arialbd.ttf", "DejaVuSans-Bold.ttf")
    font_sizes: tuple[int, ...] = tuple(range(36, 7, -1))  # 36 até 8
    min_font_size: int = 8
    texto_maiusculo: bool = True  # balões de mangá usam MAIÚSCULAS

    mask_pad: int = 0         # margem extra ao redor de cada caixa de texto
    page_delay: float = 0.2    # pausa entre downloads (rate-limit do MangaDex)


CONFIG = Config()