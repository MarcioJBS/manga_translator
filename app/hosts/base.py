"""Peças comuns dos hosts (sites de scan): dados de obra/capítulo e o acesso educado ao site.

Cada host é um arquivo em hosts/ com uma classe filha de Host. Para adicionar um site
novo, basta escrever as três funções: listar, detalhes e paginas.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import requests

AGENTE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TobiMangas/1.0"
TEMPO_LIMITE = 20
_NUMERO = re.compile(r"(?:cap(?:[íi]tulo)?\.?|ch(?:apter)?\.?)\s*(\d+(?:[.,]\d+)?)", re.I)


class ErroHost(Exception):
    """Site fora do ar, mudou de formato ou bloqueou o acesso. Mensagem para mostrar na tela."""


# "adulto/adult" sozinho é gênero ou tag; no meio de uma frase ("Young Adult", "a adulta...") não conta
_ADULTO = re.compile(r"hentai|\+\s?18\b|\b18\s?\+|\bsmut\b|sem censura|conte[úu]do adulto|^\s*adult[oa]?\s*$", re.I)


def eh_adulto(*textos: str) -> bool:
    """Título, descrição ou gêneros marcam a obra como adulta (hosts de catálogo misto)."""
    return any(_ADULTO.search(t or "") for t in textos)


def recusar_adulto(*textos: str) -> None:
    if eh_adulto(*textos):
        raise ErroHost("Essa obra é marcada como adulta, e o Tobi Manga's não baixa esse tipo de conteúdo.")


@dataclass(frozen=True)
class Obra:
    id: str            # identificador dentro do host (normalmente o slug do endereço)
    titulo: str
    capa: str = ""
    tipo: str = ""     # Mangá, Manhwa, Novel...
    base: str = ""     # título que dá nome à pasta, quando o mostrado é outro


@dataclass(frozen=True)
class Capitulo:
    numero: float | None
    nome: str
    url: str


@dataclass(frozen=True)
class Detalhe:
    id: str
    titulo: str
    capa: str
    descricao: str
    tags: list[str] = field(default_factory=list)
    status: str = ""
    capitulos: list[Capitulo] = field(default_factory=list)   # do primeiro para o último
    chaves: dict[str, str] = field(default_factory=dict)      # gênero -> o que listar_genero entende
    base: str = ""                                            # como em Obra


def chaves_dos_links(links, padrao: re.Pattern) -> dict[str, str]:
    """Links de gênero da página da obra -> {nome: chave tirada do endereço}."""
    achados = ((a.get_text(strip=True), padrao.search(a.get("href") or "")) for a in links)
    return {nome: achado.group(1) for nome, achado in achados if achado}


def numero_do_capitulo(texto: str) -> float | None:
    """'Vol. 03 – Cap. 40' -> 40.0; 'Capítulo 12.5' -> 12.5; sem número -> None."""
    achado = _NUMERO.search(texto) or re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*", texto)
    return float(achado.group(1).replace(",", ".")) if achado else None


class Host:
    nome = ""
    url = ""
    intervalo = 0.5          # segundos mínimos entre dois acessos ao site (respeita o limite dele)
    aceita_adulto = False    # True quando o site classifica as obras e dá para separar o que é proibido

    def __init__(self) -> None:
        self.sessao = requests.Session()
        self.sessao.headers.update({"User-Agent": AGENTE, "Accept-Language": "pt-BR,pt;q=0.9"})
        self._trava = threading.Lock()
        self._ultimo = 0.0

    @property
    def codigo(self) -> str:
        return type(self).__module__.rsplit(".", 1)[-1]

    def esperar_vez(self) -> None:
        """Para quem usa a sessão direto (imagens): conta no mesmo limite das páginas."""
        with self._trava:
            espera = self._ultimo + self.intervalo - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            self._ultimo = time.monotonic()

    def get(self, url: str, **params) -> requests.Response:
        return self._pedir("GET", url, params=params or None)

    def post(self, url: str) -> requests.Response:
        return self._pedir("POST", url)

    def _pedir(self, metodo: str, url: str, **opcoes) -> requests.Response:
        with self._trava:
            espera = self._ultimo + self.intervalo - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            try:
                resp = self.sessao.request(metodo, url, timeout=TEMPO_LIMITE, **opcoes)
            except requests.RequestException as e:
                raise ErroHost(f"{self.nome} não respondeu: {e}") from e
            finally:
                self._ultimo = time.monotonic()
        if resp.status_code in (403, 503) and ("cf-chl" in resp.text or "Just a moment" in resp.text):
            raise ErroHost(f"{self.nome} está com proteção anti-robô (Cloudflare) ativa agora.")
        if resp.status_code == 404:
            raise ErroHost(f"Essa página não existe no {self.nome}: o endereço mudou ou a obra saiu do site.")
        if resp.status_code != 200:
            raise ErroHost(f"{self.nome} respondeu {resp.status_code}.")
        return resp

    def testar(self) -> float:
        """Tempo de resposta da página inicial, em milissegundos."""
        inicio = time.perf_counter()
        self.get(self.url)
        return (time.perf_counter() - inicio) * 1000

    def cabecalhos_imagem(self) -> dict:
        return {"Referer": self.url + "/"}

    def obra_do_link(self, url: str) -> str:
        """Endereço colado (da obra ou de um capítulo) -> slug da obra.

        Vale para /manga/<obra>/... e /<obra>/; um host com outro formato sobrescreve.
        """
        partes = [p for p in urlparse(url).path.split("/") if p]
        if not partes:
            raise ErroHost("O endereço precisa ser o da página da obra.")
        return partes[1] if partes[0] == "manga" and len(partes) > 1 else partes[0]

    # ---- o que cada host implementa ----
    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        raise NotImplementedError

    def detalhes(self, obra_id: str) -> Detalhe:
        raise NotImplementedError

    def paginas(self, capitulo: Capitulo) -> list[str]:
        raise NotImplementedError

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        raise NotImplementedError
