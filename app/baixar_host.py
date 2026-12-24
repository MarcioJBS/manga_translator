"""Baixa as páginas de uma obra de um host (ver hosts/) para capitulos_baixados.

Os capítulos já vêm em português, então as páginas vão para originais/ e são copiadas para
traduzidas_ptbr/, e o Tobi Manga's mostra tudo como traduzido.

Uso:
    python baixar_host.py https://astratoons.com/um-homem-de-verdade/
    python baixar_host.py https://tsundoku.com.br/manga/imperio-tearmoon/ --caps 1-10
    python baixar_host.py astratoons um-homem-de-verdade --caps 5,7,80-85
    python baixar_host.py tsundoku --buscar "herói"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from hosts import HOSTS, Capitulo, ErroHost, Host, id_valido, pegar_host
import progresso

BIBLIOTECA = Path(__file__).resolve().parent.parent / "capitulos_baixados"
EXTENSOES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
PARALELO = 4              # imagens baixadas ao mesmo tempo dentro de um capítulo
MAX_NOMES_FALHA = 5       # capítulos com falha citados pelo nome na guia Downloads
PAUSA_CDN = 0.1          # intervalo entre pedidos a um CDN de terceiros (i0.wp.com, por exemplo)
INCOMPLETO = ".incompleto"   # fica na pasta do capítulo enquanto faltar página
_PROIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def nome_de_pasta(texto: str) -> str:
    return _PROIBIDOS.sub("", texto).strip(" .")[:120] or "Sem titulo"


def de_url(url: str) -> tuple[Host, str]:
    """Endereço da obra (ou, em alguns sites, de um capítulo) -> (host, slug da obra)."""
    dominio = urlparse(url).netloc.removeprefix("www.")
    host = next((h for h in HOSTS.values() if urlparse(h.url).netloc.removeprefix("www.") == dominio), None)
    if host is None:
        raise ErroHost(f"Site não suportado: {dominio}. Suportados: {', '.join(HOSTS)}")
    return host, host.obra_do_link(url)


def escolher(capitulos: list[Capitulo], filtro: str | None) -> list[Capitulo]:
    """'1-10,15' -> capítulos com esses números. Sem filtro -> todos."""
    if not filtro:
        return capitulos
    faixas = []
    for parte in filtro.split(","):
        ini, _, fim = parte.strip().partition("-")
        faixas.append((float(ini), float(fim or ini)))
    return [c for c in capitulos if c.numero is not None and any(a <= c.numero <= b for a, b in faixas)]


def baixar_imagem(host: Host, url: str, destino_sem_ext: Path) -> Path:
    url = urljoin(host.url + "/", url)
    resp = host.sessao.get(url, headers=host.cabecalhos_imagem(), timeout=60)
    resp.raise_for_status()
    tipo = resp.headers.get("content-type", "").split(";")[0]
    ext = EXTENSOES.get(tipo) or Path(urlparse(url).path).suffix.lower() or ".jpg"
    caminho = destino_sem_ext.with_suffix(ext)
    gravar_inteiro(caminho, resp.content)
    return caminho


def gravar_inteiro(caminho: Path, conteudo: bytes) -> None:
    """Grava num arquivo temporário e renomeia: desligar no meio não deixa página cortada."""
    parte = caminho.with_name(caminho.name + ".parte")
    parte.write_bytes(conteudo)
    parte.replace(caminho)


def pagina_pronta(originais: Path, numero: int) -> Path | None:
    """A página já gravada inteira por uma tentativa anterior, se houver."""
    return next((a for a in originais.glob(f"{numero:03d}.*")
                 if a.suffix != ".parte" and a.stat().st_size > 0), None)


def salvar_info(host: Host, detalhe, pasta: Path) -> None:
    info = pasta / "info.json"
    if not info.exists():
        info.write_text(json.dumps({
            "titulo": detalhe.titulo, "descricao": detalhe.descricao, "tags": detalhe.tags,
            "status": detalhe.status, "fonte": host.nome, "fonte_id": detalhe.id,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    if detalhe.capa and not any((pasta / f"capa{e}").exists() for e in (".jpg", ".png", ".webp")):
        try:
            baixar_imagem(host, detalhe.capa, pasta / "capa")
        except Exception as e:  # sem capa o leitor ainda funciona
            print(f"  (capa não baixada: {e})")


def nome_do_capitulo(cap: Capitulo) -> str:
    volume = re.search(r"vol(?:ume)?\.?\s*(\d+)", cap.nome, re.I)
    prefixo = f"Vol {int(volume.group(1))} " if volume else ""
    return f"{prefixo}Cap {cap.numero:g}" if cap.numero is not None else nome_de_pasta(cap.nome)


class Cadencia:
    """Garante um intervalo mínimo entre o início de dois pedidos, mesmo vindos de várias threads."""

    def __init__(self, intervalo: float):
        self._intervalo = intervalo
        self._trava = threading.Lock()
        self._proximo = 0.0

    def esperar(self) -> None:
        with self._trava:
            agora = time.monotonic()
            espera = self._proximo - agora
            self._proximo = max(agora, self._proximo) + self._intervalo
        if espera > 0:
            time.sleep(espera)


def _cadencia_das_imagens(host: Host) -> Cadencia:
    """Imagens do próprio site seguem o limite dele; as de CDN de outro domínio, só uma pausa curta."""
    return Cadencia(host.intervalo)


def _do_site(host: Host, url: str) -> bool:
    dominio = urlparse(host.url).netloc.removeprefix("www.")
    return urlparse(urljoin(host.url + "/", url)).netloc.endswith(dominio)


def baixar_capitulo(host: Host, cap: Capitulo, pasta_obra: Path, ao_baixar=None) -> str:
    """Baixa um capítulo. ao_baixar(feitas, total) é chamado a cada página."""
    nome = nome_do_capitulo(cap)
    pasta = pasta_obra / nome
    originais, traduzidas = pasta / "originais", pasta / "traduzidas_ptbr"
    marca = pasta / INCOMPLETO
    retomando = marca.exists()
    if not retomando and traduzidas.is_dir() and any(traduzidas.iterdir()):
        ja = sum(1 for _ in traduzidas.iterdir())
        if ao_baixar:
            ao_baixar(ja, ja)
        return f"{nome}: já baixado"
    urls = host.paginas(cap)
    if not urls:
        raise ErroHost("capítulo sem páginas")
    originais.mkdir(parents=True, exist_ok=True)
    traduzidas.mkdir(parents=True, exist_ok=True)
    marca.touch()
    do_site, de_cdn = _cadencia_das_imagens(host), Cadencia(PAUSA_CDN)

    def uma_pagina(i: int, url: str) -> None:
        arquivo = pagina_pronta(originais, i) if retomando else None
        if arquivo is None:
            (do_site if _do_site(host, url) else de_cdn).esperar()
            try:
                arquivo = baixar_imagem(host, url, originais / f"{i:03d}")
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code == 404:
                    raise ErroHost(
                        f"a página {i} não existe nem no {host.nome} (o capítulo está fora do ar lá)") from e
                raise
        gravar_inteiro(traduzidas / arquivo.name, arquivo.read_bytes())

    with ThreadPoolExecutor(max_workers=PARALELO) as pool:
        futuros = [pool.submit(uma_pagina, i, url) for i, url in enumerate(urls, 1)]
        try:
            for i, futuro in enumerate(futuros, 1):
                futuro.result()   # se uma página falhou, o erro sobe aqui e o capítulo conta como falha
                if ao_baixar:
                    ao_baixar(i, len(urls))
        except BaseException:
            for futuro in futuros:
                futuro.cancel()
            pool.shutdown(wait=True)
            apagar_pastas_vazias(pasta)   # sem isso o leitor mostra um capítulo sem páginas
            raise
    marca.unlink()
    return f"{nome}: {len(urls)} páginas"


def apagar_pastas_vazias(pasta: Path) -> None:
    """Remove o capítulo que ficou sem nenhuma página; o que já foi baixado nunca é apagado."""
    paginas = (pasta / "originais", pasta / "traduzidas_ptbr")
    if not any(sub.is_dir() and any(sub.iterdir()) for sub in paginas):
        (pasta / INCOMPLETO).unlink(missing_ok=True)
    for sub in (*paginas, pasta):
        try:
            if sub.is_dir() and not any(sub.iterdir()):
                os.chmod(sub, stat.S_IWRITE)   # pasta copiada como "somente leitura" não deixa apagar
                sub.rmdir()
        except OSError as e:   # pasta aberta em outro programa: fica para a próxima, sem esconder o erro real
            print(f"  (não apaguei a pasta vazia {sub.name}: {e})", flush=True)
            return


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Baixa capítulos de hosts brasileiros para capitulos_baixados.")
    p.add_argument("alvo", help=f"endereço da obra, ou o código do host ({', '.join(HOSTS)})")
    p.add_argument("obra", nargs="?", help="slug da obra, quando 'alvo' é o código do host")
    p.add_argument("--caps", help="quais capítulos, ex.: 1-10,15 (padrão: todos)")
    p.add_argument("--buscar", help="só lista as obras encontradas com esse texto")
    a = p.parse_args()
    host = slug = None
    try:
        if a.alvo.startswith("http"):
            host, slug = de_url(a.alvo)
        else:
            host, slug = pegar_host(a.alvo), a.obra
        if a.buscar:
            for o in host.listar(1, a.buscar):
                print(f"{o.id:50} {o.titulo} {('[' + o.tipo + ']') if o.tipo else ''}")
            return 0
        if not slug or not id_valido(slug):
            raise ErroHost("Informe a obra (endereço ou slug).")
        detalhe = host.detalhes(slug)
    except ErroHost as e:
        print(f"Erro: {e}")
        if host and slug and not a.buscar and id_valido(slug):
            # a guia Downloads já mostra este download como "iniciando": fecha com o motivo
            progresso.Andamento(progresso.novo(
                f"{host.codigo}~{slug}", slug, "pt-br", False, host.nome, slug)).terminar(str(e))
        return 1
    pasta = BIBLIOTECA / nome_de_pasta(detalhe.titulo)
    pasta.mkdir(parents=True, exist_ok=True)
    salvar_info(host, detalhe, pasta)
    caps = escolher(detalhe.capitulos, a.caps)
    print(f"{detalhe.titulo} ({host.nome}): {len(caps)} de {len(detalhe.capitulos)} capítulos -> {pasta}")
    andamento = progresso.Andamento(progresso.novo(
        f"{host.codigo}~{slug}", detalhe.titulo, "pt-br", False, host.nome, slug))
    andamento.definir_capitulos([c.numero for c in caps], [nome_do_capitulo(c) for c in caps])
    andamento.pasta(pasta.name)
    falhas: list[tuple[str, str]] = []   # (capítulo, motivo)
    for cap in caps:
        if andamento.pausar_se_pedido():
            print("Pausado.")
            return 0
        nome = nome_do_capitulo(cap)
        andamento.capitulo_nome(nome, estado="baixando")

        def ao_baixar(feitas: int, total: int, nome: str = nome) -> None:
            andamento.capitulo_nome(nome, paginas=total, feitas=feitas)

        try:
            print(" ", baixar_capitulo(host, cap, pasta, ao_baixar), flush=True)
            andamento.capitulo_nome(nome, estado="ok")
        except Exception as e:  # um capítulo ruim (VIP, fora do ar) não para os outros
            falhas.append((nome, str(e)))
            andamento.capitulo_nome(nome, estado="erro")
            print(f"  {nome}: FALHOU - {e}", flush=True)
    andamento.terminar(resumo_das_falhas(falhas))
    print(f"Pronto. {len(caps) - len(falhas)} ok, {len(falhas)} com falha.")
    return 0 if not falhas else 2


def resumo_das_falhas(falhas: list[tuple[str, str]]) -> str:
    """Texto da guia Downloads: diz qual capítulo faltou (e o motivo, se foi só um)."""
    if not falhas:
        return ""
    if len(falhas) == 1:
        nome, motivo = falhas[0]
        return f"{nome} não baixado: {motivo}."
    nomes = ", ".join(n for n, _ in falhas[:MAX_NOMES_FALHA])
    fim = "…" if len(falhas) > MAX_NOMES_FALHA else "."
    return f"{len(falhas)} capítulos não baixados: {nomes}{fim}"


if __name__ == "__main__":
    sys.exit(main())
