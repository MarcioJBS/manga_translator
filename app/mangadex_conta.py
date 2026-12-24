"""Login na conta do MangaDex (Personal API Client) e lista dos mangás que você segue.

As credenciais ficam em mangadex_conta.txt (fora do Git), no formato de
mangadex_conta.exemplo.txt. O token vale 15 minutos e é renovado sozinho.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from mangadex_dl import API_BASE, API_TIMEOUT
from mangadex_info import montar_info, url_capa

TOKEN_URL = "https://auth.mangadex.org/realms/mangadex/protocol/openid-connect/token"
ARQUIVO = Path(__file__).resolve().parent / "mangadex_conta.txt"
CAMPOS = ("usuario", "senha", "client_id", "client_secret")
LIMITE_PAGINA = 100          # máximo do /user/follows/manga
MAX_SEGUIDOS = 5000          # trava de segurança contra laço sem fim
FOLGA_TOKEN = 60             # renova o token 1 min antes de vencer
CACHE_SEGUNDOS = 300         # a lista de seguidos é guardada por 5 min
TAMANHO_CAPA_LISTA = 256

STATUS_LEITURA_PT = {
    "reading": "Lendo", "on_hold": "Em pausa", "plan_to_read": "Planejo ler",
    "dropped": "Abandonado", "re_reading": "Relendo", "completed": "Completo",
}

log = logging.getLogger("mangadex_conta")


TOKEN_SEM_CONTA = "Invalid token sub format"
AVISO_TOKEN_SEM_CONTA = ("Falha do MangaDex: o login funciona, mas a API recusa o token da sua conta. Sua senha "
                         "está certa. Se você tem um API client criado antes de 4/12, use os dados dele em "
                         "mangadex_conta.txt; se não, é esperar a correção deles.")


def _token_sem_conta(resposta: requests.Response) -> bool:
    try:
        erros = resposta.json().get("errors") or []
    except ValueError:
        return False
    return any(e.get("detail") == TOKEN_SEM_CONTA for e in erros)


class ErroConta(Exception):
    """Problema de login ou de acesso à conta, com mensagem para mostrar na tela."""


@dataclass(frozen=True)
class Credenciais:
    usuario: str
    senha: str
    client_id: str
    client_secret: str


def ler_credenciais(arquivo: Path = ARQUIVO) -> Credenciais | None:
    """None se o arquivo não existe ou falta algum campo."""
    if not arquivo.is_file():
        return None
    valores = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if "=" in linha and not linha.lstrip().startswith("#"):
            chave, valor = linha.split("=", 1)
            valores[chave.strip().lower()] = valor.strip()
    if not all(valores.get(c) for c in CAMPOS):
        return None
    return Credenciais(*(valores[c] for c in CAMPOS))


class ContaMangaDex:
    def __init__(self, arquivo: Path = ARQUIVO):
        self.arquivo = arquivo
        self.sessao = requests.Session()
        self.sessao.headers.update({"User-Agent": "MangaTranslatorApp/1.0"})
        self._trava = threading.Lock()
        self._acesso: str | None = None
        self._renovar: str | None = None
        self._vence = 0.0
        self._cache: tuple[float, list[dict]] | None = None

    def configurada(self) -> bool:
        return ler_credenciais(self.arquivo) is not None

    # ---------- token ----------
    def _pedir_token(self, dados: dict) -> None:
        try:
            resp = self.sessao.post(TOKEN_URL, data=dados, timeout=API_TIMEOUT)
        except requests.RequestException as e:
            raise ErroConta(f"Sem conexão com o MangaDex: {e}") from e
        if resp.status_code != 200:
            try:
                motivo = resp.json().get("error_description") or resp.json().get("error")
            except ValueError:
                motivo = f"HTTP {resp.status_code}"
            raise ErroConta(f"O MangaDex recusou o login ({motivo}). Confira usuário, senha, "
                            "client_id e client_secret, e se o client já foi aprovado.")
        corpo = resp.json()
        self._acesso = corpo["access_token"]
        self._renovar = corpo.get("refresh_token", self._renovar)
        self._vence = time.time() + float(corpo.get("expires_in", 900))

    def _token(self) -> str:
        if self._acesso and time.time() < self._vence - FOLGA_TOKEN:
            return self._acesso
        cred = ler_credenciais(self.arquivo)
        if cred is None:
            raise ErroConta("Preencha mangadex_conta.txt para conectar sua conta.")
        base = {"client_id": cred.client_id, "client_secret": cred.client_secret}
        if self._renovar:
            try:
                self._pedir_token({**base, "grant_type": "refresh_token", "refresh_token": self._renovar})
                return self._acesso
            except ErroConta:
                self._renovar = None   # refresh vencido: faz login de novo
        self._pedir_token({**base, "grant_type": "password",
                           "username": cred.usuario, "password": cred.senha})
        return self._acesso

    def get(self, caminho: str, params: dict | None = None) -> dict:
        return self._get(caminho, params)

    def _get(self, caminho: str, params: dict | None = None) -> dict:
        try:
            resp = self.sessao.get(f"{API_BASE}{caminho}", params=params, timeout=API_TIMEOUT,
                                   headers={"Authorization": f"Bearer {self._token()}"})
        except requests.RequestException as e:
            raise ErroConta(f"Sem conexão com o MangaDex: {e}") from e
        if resp.status_code == 401:
            self._acesso = None
            raise ErroConta("O MangaDex pediu login de novo. Tente atualizar.")
        if resp.status_code == 400 and _token_sem_conta(resp):
            raise ErroConta(AVISO_TOKEN_SEM_CONTA)
        if resp.status_code != 200:
            raise ErroConta(f"O MangaDex respondeu {resp.status_code} em {caminho}.")
        return resp.json()

    # ---------- seguidos ----------
    def _todos_seguidos(self) -> list[dict]:
        dados, offset = [], 0
        while offset < MAX_SEGUIDOS:
            pagina = self._get("/user/follows/manga", {
                "limit": LIMITE_PAGINA, "offset": offset, "includes[]": ["cover_art", "author"]})
            dados.extend(pagina.get("data", []))
            offset += LIMITE_PAGINA
            if offset >= int(pagina.get("total", 0)):
                break
        return dados

    def seguidos(self, atualizar: bool = False) -> list[dict]:
        with self._trava:
            if self._cache and not atualizar and time.time() - self._cache[0] < CACHE_SEGUNDOS:
                return self._cache[1]
            status = self._get("/manga/status").get("statuses") or {}
            lista = []
            for dado in self._todos_seguidos():
                info = montar_info(dado)
                lista.append({
                    **info,
                    "capa_url": url_capa(info["mangadex_id"], info["capa_mangadex"], TAMANHO_CAPA_LISTA)
                    if info["capa_mangadex"] else "",
                    "leitura": STATUS_LEITURA_PT.get(status.get(info["mangadex_id"]), ""),
                })
            lista.sort(key=lambda m: m["titulo"].lower())
            self._cache = (time.time(), lista)
            log.info("%d mangá(s) seguidos no MangaDex", len(lista))
            return lista
