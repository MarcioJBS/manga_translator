"""Rotas da conta do app e das Configurações, usadas pelo leitor.py.

A sessão vai num cookie HttpOnly; o corpo dos pedidos nunca é registrado no log.
"""
from __future__ import annotations

import logging
from dataclasses import asdict
from http.cookies import CookieError, SimpleCookie

import catalogo
import online
import preferencias
from conta_local import VALIDADE_SESSAO_S, Contas, ErroLogin
from hosts import HOSTS, ErroHost

COOKIE = "tobi_sessao"
ROTAS_GET = ("/api/conta", "/api/preferencias", "/api/mangadex/tags")
ROTAS_POST = ("/api/conta/criar", "/api/conta/entrar", "/api/conta/sair", "/api/conta/nome",
              "/api/conta/email", "/api/conta/senha", "/api/conta/apagar",
              "/api/preferencias", "/api/preferencias/restaurar")

CONTAS = Contas()
_generos: list[dict] = []     # a lista do MangaDex quase nunca muda
log = logging.getLogger("leitor")


def codigo_do_cookie(cabecalho: str | None) -> str | None:
    try:
        item = SimpleCookie(cabecalho or "").get(COOKIE)
    except CookieError:
        return None
    return item.value if item else None


def cookie(codigo: str) -> str:
    """O valor do Set-Cookie; código vazio apaga o cookie."""
    validade = VALIDADE_SESSAO_S if codigo else 0
    return f"{COOKIE}={codigo}; HttpOnly; SameSite=Strict; Path=/; Max-Age={validade}"


def _generos_do_mangadex() -> dict:
    if not _generos:
        try:
            _generos.extend(HOSTS["mangadex"].generos())
        except ErroHost as e:
            return {"tags": [], "erro": str(e)}
    return {"tags": _generos, "erro": ""}


def consultar(rota: str, codigo: str | None) -> dict:
    if rota == "/api/preferencias":
        return asdict(preferencias.ler())
    if rota == "/api/mangadex/tags":
        return _generos_do_mangadex()
    try:
        return {"existe": CONTAS.existe(), "usuario": CONTAS.usuario(codigo), "erro": ""}
    except ErroLogin as e:
        return {"existe": True, "usuario": None, "erro": str(e)}


def _mudar_preferencias(rota: str, corpo: dict) -> dict:
    novas = preferencias.restaurar() if rota.endswith("/restaurar") else preferencias.salvar(corpo)
    catalogo.esquecer()
    online.esquecer()
    return {"ok": True, "preferencias": asdict(novas)}


def executar(rota: str, corpo: dict, codigo: str | None) -> tuple[dict, str | None]:
    """(resposta, novo cookie). Cookie None: não muda; vazio: apaga."""
    try:
        if rota.startswith("/api/preferencias"):
            return _mudar_preferencias(rota, corpo), None
        novo = None
        acao = rota.rsplit("/", 1)[-1]
        if acao == "criar":
            novo = CONTAS.criar(corpo.get("nome"), corpo.get("email"), corpo.get("senha"))
        elif acao == "entrar":
            novo = CONTAS.entrar(corpo.get("email"), corpo.get("senha"))
        elif acao == "sair":
            CONTAS.sair(codigo)
            novo = ""
        elif acao == "nome":
            CONTAS.mudar_nome(codigo, corpo.get("nome"))
        elif acao == "email":
            CONTAS.mudar_email(codigo, corpo.get("email"), corpo.get("senha"))
        elif acao == "senha":
            novo = CONTAS.mudar_senha(codigo, corpo.get("senha"), corpo.get("nova"))
        elif acao == "apagar":
            CONTAS.apagar(codigo, corpo.get("senha"))
            novo = ""
        return {"ok": True, "mensagem": ""}, novo
    except ErroLogin as e:
        return {"ok": False, "mensagem": str(e)}, None
    except OSError as e:
        log.error("Não gravei a conta ou as configurações: %s", e)
        return {"ok": False, "mensagem": "Não consegui gravar no disco."}, None
