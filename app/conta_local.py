"""A conta do Tobi Manga's: cadastro, login e sessão, tudo guardado neste computador.

A senha nunca é gravada, só o hash (scrypt com sal). Da sessão também fica só o hash do
código que vai no cookie. Não há envio de e-mail: quem esquece a senha apaga o arquivo
dados_usuario/conta.json e cria a conta de novo.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "dados_usuario" / "conta.json"
SENHA_MINIMA, SENHA_MAXIMA = 8, 128
NOME_MAXIMO = 40
VALIDADE_SESSAO_S = 30 * 24 * 3600
MAX_SESSOES = 5
TENTATIVAS, ESPERA_S = 5, 30          # depois de 5 erros seguidos, espera 30 s
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class ErroLogin(Exception):
    """Mensagem para mostrar na tela."""


def _hash_senha(senha: str, sal: bytes) -> str:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=2 ** 14, r=8, p=1).hex()


def _hash_sessao(codigo: str) -> str:
    return hashlib.sha256(codigo.encode("utf-8")).hexdigest()


def _nome(valor) -> str:
    nome = str(valor or "").strip()
    if not 2 <= len(nome) <= NOME_MAXIMO:
        raise ErroLogin(f"O nome precisa ter de 2 a {NOME_MAXIMO} letras.")
    return nome


def _email(valor) -> str:
    email = str(valor or "").strip().lower()
    if len(email) > 200 or not _EMAIL.fullmatch(email):
        raise ErroLogin("Esse e-mail não parece válido.")
    return email


def _nova_senha(valor) -> str:
    if not isinstance(valor, str) or not SENHA_MINIMA <= len(valor) <= SENHA_MAXIMA:
        raise ErroLogin(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
    return valor


class Contas:
    """Uma conta por instalação."""

    def __init__(self, arquivo: Path = ARQUIVO):
        self.arquivo = arquivo
        self._trava = threading.RLock()
        self._erros = 0
        self._liberado_em = 0.0

    def _ler(self) -> dict | None:
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            raise ErroLogin("O arquivo da conta está ilegível.") from e
        return dados if isinstance(dados, dict) else None

    def _gravar(self, dados: dict) -> None:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.arquivo.with_suffix(".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        temporario.replace(self.arquivo)

    def existe(self) -> bool:
        with self._trava:
            return self._ler() is not None

    def _senha_confere(self, conta: dict, senha) -> None:
        espera = self._liberado_em - time.monotonic()
        if espera > 0:
            raise ErroLogin(f"Muitas tentativas. Espere {int(espera) + 1} segundos.")
        certo = isinstance(senha, str) and len(senha) <= SENHA_MAXIMA and hmac.compare_digest(
            _hash_senha(senha, bytes.fromhex(conta["sal"])), conta["hash"])
        if certo:
            self._erros = 0
            return
        self._erros += 1
        if self._erros >= TENTATIVAS:
            self._erros = 0
            self._liberado_em = time.monotonic() + ESPERA_S
        raise ErroLogin("Senha incorreta.")

    def _abrir_sessao(self, conta: dict) -> str:
        codigo = secrets.token_urlsafe(32)
        agora = time.time()
        vivas = {k: v for k, v in conta.get("sessoes", {}).items() if v > agora}
        recentes = sorted(vivas.items(), key=lambda s: s[1])[-(MAX_SESSOES - 1):]
        self._gravar({**conta, "sessoes": {**dict(recentes), _hash_sessao(codigo): agora + VALIDADE_SESSAO_S}})
        return codigo

    def _da_sessao(self, codigo: str | None) -> dict:
        conta = self._ler()
        if conta and codigo and conta.get("sessoes", {}).get(_hash_sessao(codigo), 0) > time.time():
            return conta
        raise ErroLogin("Entre na sua conta de novo.")

    def criar(self, nome, email, senha) -> str:
        with self._trava:
            if self._ler() is not None:
                raise ErroLogin("Já existe uma conta neste computador. Entre com ela.")
            sal = secrets.token_bytes(16)
            conta = {"nome": _nome(nome), "email": _email(email), "sal": sal.hex(),
                     "hash": _hash_senha(_nova_senha(senha), sal), "criada": int(time.time()), "sessoes": {}}
            return self._abrir_sessao(conta)

    def entrar(self, email, senha) -> str:
        with self._trava:
            conta = self._ler()
            if conta is None:
                raise ErroLogin("Ainda não há conta neste computador. Crie uma.")
            self._senha_confere(conta, senha)
            if str(email or "").strip().lower() not in (conta["email"], conta["nome"].lower()):
                raise ErroLogin("E-mail ou nome não confere.")
            return self._abrir_sessao(conta)

    def usuario(self, codigo: str | None) -> dict | None:
        with self._trava:
            try:
                conta = self._da_sessao(codigo)
            except ErroLogin:
                return None
            return {"nome": conta["nome"], "email": conta["email"], "criada": conta["criada"]}

    def sair(self, codigo: str | None) -> None:
        with self._trava:
            conta = self._ler()
            if conta and codigo:
                sessoes = {k: v for k, v in conta.get("sessoes", {}).items() if k != _hash_sessao(codigo)}
                self._gravar({**conta, "sessoes": sessoes})

    def mudar_nome(self, codigo, nome) -> None:
        with self._trava:
            self._gravar({**self._da_sessao(codigo), "nome": _nome(nome)})

    def mudar_email(self, codigo, email, senha) -> None:
        with self._trava:
            conta = self._da_sessao(codigo)
            self._senha_confere(conta, senha)
            self._gravar({**conta, "email": _email(email)})

    def mudar_senha(self, codigo, atual, nova) -> str:
        """Encerra as outras sessões e devolve o código da nova."""
        with self._trava:
            conta = self._da_sessao(codigo)
            self._senha_confere(conta, atual)
            sal = secrets.token_bytes(16)
            return self._abrir_sessao(
                {**conta, "sal": sal.hex(), "hash": _hash_senha(_nova_senha(nova), sal), "sessoes": {}})

    def apagar(self, codigo, senha) -> None:
        with self._trava:
            self._senha_confere(self._da_sessao(codigo), senha)
            self.arquivo.unlink(missing_ok=True)
