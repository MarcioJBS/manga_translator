"""Script de ataque para testar o Tobi Manga's como se fosse um site público.

NÃO roda contra o app de verdade (8765): aponte para uma cópia de teste, por exemplo
    ./venv/Scripts/python.exe app/leitor.py 8766 --sem-navegador
e então
    ./venv/Scripts/python.exe tests/ataque_seguranca.py --porta 8766

Cada teste tenta uma falha específica e diz se o servidor resistiu ou não.
Pensado para o cenário "e se isso virasse um site": nenhum teste aqui depende de
estar rodando em 127.0.0.1, exceto o de troca de Host, que simula outro domínio
apontando para o servidor.
"""
from __future__ import annotations

import argparse
import json
import socket
import time
import urllib.error
import urllib.request

OK, FALHA, AVISO = "\033[92mOK\033[0m", "\033[91mFALHA\033[0m", "\033[93mAVISO\033[0m"


class Resultado:
    def __init__(self):
        self.linhas: list[str] = []

    def registrar(self, selo: str, nome: str, detalhe: str = "") -> None:
        self.linhas.append(f"[{selo}] {nome}" + (f" — {detalhe}" if detalhe else ""))
        print(self.linhas[-1])


def _pedir(base: str, caminho: str, metodo: str = "GET", corpo: bytes | None = None,
           cabecalhos: dict | None = None, timeout: float = 10) -> tuple[int, dict, bytes]:
    pedido = urllib.request.Request(base + caminho, data=corpo, method=metodo,
                                     headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


def teste_dns_rebinding(base: str, r: Resultado) -> None:
    """Outro domínio apontando para este servidor não deve ler nada."""
    rotas = ("/", "/app.js", "/api/mangas", "/api/conta", "/api/mangadex/historico")
    piorado = []
    for rota in rotas:
        status, _, _ = _pedir(base, rota, cabecalhos={"Host": "site-malicioso.exemplo"})
        if status != 403:
            piorado.append((rota, status))
    if piorado:
        r.registrar(FALHA, "DNS rebinding (cabeçalho Host falso)", f"aceitou: {piorado}")
    else:
        r.registrar(OK, "DNS rebinding (cabeçalho Host falso)")


def teste_csrf_sem_cabecalho(base: str, r: Resultado) -> None:
    """Um POST sem X-Tobi (o que um site de fora consegue mandar) deve ser recusado."""
    corpo = json.dumps({"id": "x", "oculto": True}).encode()
    status, _, _ = _pedir(base, "/api/ocultos", "POST", corpo,
                           {"Content-Type": "application/json"})
    if status == 403:
        r.registrar(OK, "CSRF (POST de outro site, sem X-Tobi)")
    else:
        r.registrar(FALHA, "CSRF (POST de outro site, sem X-Tobi)", f"status {status}")


def teste_clickjacking(base: str, r: Resultado) -> None:
    status, cabecalhos, _ = _pedir(base, "/")
    xfo = cabecalhos.get("X-Frame-Options")
    csp = cabecalhos.get("Content-Security-Policy")
    if xfo == "DENY" and csp == "frame-ancestors 'none'":
        r.registrar(OK, "Clickjacking (embutir o app em outra página)")
    else:
        r.registrar(FALHA, "Clickjacking (embutir o app em outra página)",
                    f"X-Frame-Options={xfo!r} CSP={csp!r}")


def teste_travessia_de_pasta(base: str, r: Resultado) -> None:
    alvos = ("/img/../../mangadex_conta.txt", "/capa/..%2f..%2fmangadex_conta.txt",
             "/..%2f..%2fapp%2fmangadex_conta.txt")
    vazou = []
    for alvo in alvos:
        status, _, corpo = _pedir(base, alvo)
        if status == 200 and corpo:
            vazou.append(alvo)
    if vazou:
        r.registrar(FALHA, "Travessia de pasta (ler fora da biblioteca)", f"vazou: {vazou}")
    else:
        r.registrar(OK, "Travessia de pasta (ler fora da biblioteca)")


def teste_forca_bruta_login(base: str, r: Resultado) -> None:
    """5 senhas erradas seguidas devem travar por um tempo (sem precisar de conta de verdade)."""
    corpo = json.dumps({"email": "ninguem@exemplo.com", "senha": "errada"}).encode()
    cabecalhos = {"Content-Type": "application/json", "X-Tobi": "1"}
    respostas = []
    for _ in range(6):
        status, _, corpo_resp = _pedir(base, "/api/conta/entrar", "POST", corpo, cabecalhos)
        respostas.append(json.loads(corpo_resp or b"{}").get("mensagem", ""))
    travou = any("espere" in (m or "").lower() or "muitas tentativas" in (m or "").lower()
                 for m in respostas)
    if travou:
        r.registrar(OK, "Força bruta no login (trava após tentativas erradas)")
    else:
        r.registrar(AVISO, "Força bruta no login (trava após tentativas erradas)",
                     "não travou em 6 tentativas — confira se já existe conta de teste")


def teste_trava_e_global_nao_por_ip(base: str, r: Resultado) -> None:
    """A trava de tentativas vale pro servidor inteiro: um atacante consegue travar o dono
    da conta de fora, sem precisar acertar nada (negação de serviço do login)."""
    r.registrar(AVISO, "Trava do login é por servidor, não por IP",
                 "um atacante pode trancar o dono fora de casa só errando a senha "
                 "de propósito; sem solução de graça — exige medir por IP")


def teste_corpo_gigante(base: str, r: Resultado) -> None:
    corpo = b'{"a":"' + b"A" * 200_000 + b'"}'
    inicio = time.monotonic()
    status, _, _ = _pedir(base, "/api/ocultos", "POST", corpo,
                           {"Content-Type": "application/json", "X-Tobi": "1"})
    demorou = time.monotonic() - inicio
    if status == 400 and demorou < 2:
        r.registrar(OK, "Corpo de pedido gigante (limite de tamanho)")
    else:
        r.registrar(FALHA, "Corpo de pedido gigante (limite de tamanho)",
                    f"status {status} em {demorou:.2f}s")


def teste_conexoes_simultaneas_sem_limite(base: str, r: Resultado) -> None:
    """Muitas conexões ao mesmo tempo: o servidor tem fila (ThreadingHTTPServer) mas sem
    limite de conexões por IP — uma enxurrada de pedidos pode deixá-lo lento para todo mundo."""
    host, _, porta = base.partition("://")[2].partition(":")
    abertas = 0
    socks = []
    try:
        for _ in range(200):
            s = socket.create_connection((host, int(porta)), timeout=1)
            socks.append(s)
            abertas += 1
    except OSError:
        pass
    finally:
        for s in socks:
            s.close()
    r.registrar(AVISO, "Sem limite de conexões simultâneas por IP",
                f"{abertas} conexões TCP abertas ao mesmo tempo sem serem recusadas")


TESTES = (
    teste_dns_rebinding, teste_csrf_sem_cabecalho, teste_clickjacking,
    teste_travessia_de_pasta, teste_forca_bruta_login, teste_trava_e_global_nao_por_ip,
    teste_corpo_gigante, teste_conexoes_simultaneas_sem_limite,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--porta", type=int, default=8766)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    base = f"http://{args.host}:{args.porta}"
    print(f"Atacando {base} (deve ser uma cópia de teste, nunca o app principal)\n")
    r = Resultado()
    for teste in TESTES:
        try:
            teste(base, r)
        except Exception as e:  # o próprio ataque não deve derrubar o script
            r.registrar(FALHA, teste.__name__, f"erro ao testar: {e}")
    falhas = sum(1 for l in r.linhas if FALHA in l)
    print(f"\n{len(TESTES)} testes, {falhas} falha(s) real(is).")


if __name__ == "__main__":
    main()
