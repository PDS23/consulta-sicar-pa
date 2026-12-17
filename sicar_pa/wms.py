"""Consulta ao WMS/GeoServer público do SICAR-PA (sem token).

Complementa a API autenticada (`client.py`): dado o código do CAR, devolve a ficha do
imóvel, o(s) titular(es) com CPF/CNPJ, o polígono e a área dos temas (área consolidada,
reserva legal, vegetação nativa...). Ver docs/wms_reference.md para o que foi validado
contra a API e para as limitações conhecidas.

Como funciona (resumo):

1. Um GetMap em KML, filtrado por `cod_imovel`, localiza o imóvel e dá a sua caixa (bbox).
2. Para cada camada, um GetFeatureInfo cuja janela tem exatamente o tamanho do imóvel
   devolve as feições dali. A janela justa é essencial: janelas maiores pegam linhas de
   vizinhos com SRID inconsistente e o servidor responde com erro para a camada inteira.
3. Os temas são filtrados por `idt_imovel` (as feições vizinhas que cruzam a janela são
   descartadas) e as áreas vêm do atributo `num_area`, que bate com a API.
"""

from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import (
    TEMAS_WMS,
    URL_WMS,
    WMS_CAMADA_IMOVEL,
    WMS_CAMADA_TITULARIDADE,
    WMS_USER_AGENT,
)
from .parsing import chave_nome, data_brasilia, normalizar_cpf_cnpj

AVISO_USO = (
    "Os dados do WMS vêm de um serviço público da SEMAS-PA. Esta ferramenta apenas facilita o "
    "acesso a dados que o próprio serviço já disponibiliza: não os altera e não se "
    "responsabiliza pelo uso que cada pessoa faz deles. Nome e CPF/CNPJ de titulares são "
    "dados pessoais (LGPD): consulte um imóvel por vez e só com finalidade legítima."
)
AVISO_STATUS = (
    "A situação do CAR no WMS pode estar defasada em relação ao portal (imóveis suspensos "
    "aparecem como ativos). Confirme no portal ou no Demonstrativo antes de usar."
)

SITUACOES = {"AT": "Ativo", "PE": "Pendente", "SU": "Suspenso", "CA": "Cancelado"}
CRS_PADRAO = "EPSG:4674"  # SIRGAS 2000, o que o GetFeatureInfo devolve

_PADRAO_CAR = re.compile(r"^[A-Z]{2}-\d{7}-[A-Z0-9]{32}$")
_PAUSA_RETENTATIVA = 2.0  # segundos × nº da tentativa; os testes zeram isto
_JANELA_PX = 101
_PAD_GRAUS = 1e-5  # ~1 m de folga em volta do imóvel


class WmsErro(RuntimeError):
    """Falha de comunicação com o WMS (rede, HTTP, resposta inesperada)."""


class WmsErroServidor(WmsErro):
    """O GeoServer respondeu com um ServiceException (ex.: 'different SRIDs')."""


@dataclass
class Titular:
    nome: str
    documento: str


@dataclass
class TemaWms:
    chave: str
    rotulo: str
    camada: str
    status: str = "ok"  # ok | vazio | erro
    area_ha: float | None = None
    feicoes: list[dict[str, Any]] = field(default_factory=list)
    aviso: str | None = None


@dataclass
class ImovelWms:
    codigo_car: str
    encontrado: bool = False
    id_imovel: int | None = None
    protocolo: str | None = None
    nome: str | None = None
    tipo: str | None = None
    situacao: str | None = None
    area_declarada_ha: float | None = None
    municipio: str | None = None
    cod_ibge: int | None = None
    data_criacao: str | None = None  # ISO, UTC (= dataProtocolo da API)
    data_atualizacao: str | None = None
    id_versao_anterior: int | None = None
    id_versao_posterior: int | None = None
    titulares: list[Titular] = field(default_factory=list)
    geometria: dict[str, Any] | None = None
    crs_geometria: str = CRS_PADRAO
    bbox: tuple[float, float, float, float] | None = None
    temas: dict[str, TemaWms] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ saídas
    def to_feature_collection(self) -> dict[str, Any]:
        """GeoJSON do imóvel e dos temas para abrir no QGIS. Sem dados pessoais (titular/CPF)."""
        feicoes: list[dict[str, Any]] = []
        if self.geometria:
            feicoes.append(
                {
                    "type": "Feature",
                    "geometry": self.geometria,
                    "properties": {
                        "camada": "imovel",
                        "codigo_car": self.codigo_car,
                        "nome": self.nome,
                        "area_declarada_ha": self.area_declarada_ha,
                        "situacao_wms": self.situacao,
                    },
                }
            )
        for tema in self.temas.values():
            for f in tema.feicoes:
                feicoes.append(
                    {
                        "type": "Feature",
                        "geometry": f.get("geometry"),
                        "properties": {
                            "camada": tema.chave,
                            "rotulo": tema.rotulo,
                            "area_ha": (f.get("properties") or {}).get("num_area"),
                        },
                    }
                )
        return {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": f"urn:ogc:def:crs:{self.crs_geometria.replace(':', '::')}"}},
            "features": feicoes,
        }

    def registro_plano(self) -> dict[str, Any]:
        """Campos `wms_*` para planilha/lote (mesmas chaves de `config.CAMPOS_WMS`)."""
        if not self.encontrado:
            msg = "NAO ENCONTRADO NO WMS"
            reg: dict[str, Any] = {k: msg for k in ("wms_situacao", "wms_dataProtocolo", "wms_titular", "wms_documento", "wms_tipo")}
            reg.update({f"wms_area_{k}": msg for k in TEMAS_WMS})
            reg["wms_observacao"] = "; ".join(a for a in self.avisos if a != AVISO_STATUS) or msg
            return reg
        reg = {
            "wms_situacao": self.situacao,
            "wms_dataProtocolo": data_brasilia(self.data_criacao),
            "wms_titular": "; ".join(t.nome for t in self.titulares) or None,
            "wms_documento": "; ".join(t.documento for t in self.titulares) or None,
            "wms_tipo": self.tipo,
        }
        observacoes = [a for a in self.avisos if a != AVISO_STATUS]
        for chave, tema in self.temas.items():
            if tema.status == "ok":
                reg[f"wms_area_{chave}"] = tema.area_ha
            else:
                reg[f"wms_area_{chave}"] = "ERRO" if tema.status == "erro" else "SEM FEICAO"
                observacoes.append(f"{tema.rotulo}: {tema.aviso}")
        reg["wms_observacao"] = "; ".join(observacoes) or None
        return reg


# ---------------------------------------------------------------------- entrada
def normalizar_codigo_car(valor: Any) -> str | None:
    """'PA-1500107-EB81.01C6…' → código em maiúsculas sem pontos; None se não tiver o formato do CAR.

    A validação estrita também protege o filtro CQL, que recebe o código entre aspas.
    """
    codigo = re.sub(r"[^A-Z0-9-]", "", str(valor or "").upper())
    return codigo if _PADRAO_CAR.match(codigo) else None


# --------------------------------------------------------------------- transporte
def _get(params: dict[str, Any], tentativas: int = 3) -> bytes:
    """GET no WMS com User-Agent próprio e retentativas só para falhas transitórias."""
    ultimo: WmsErro | None = None
    for i in range(tentativas):
        if i:
            time.sleep(_PAUSA_RETENTATIVA * i)
        try:
            res = requests.get(URL_WMS, params=params, headers={"User-Agent": WMS_USER_AGENT}, timeout=(10, 60))
        except requests.RequestException as e:
            ultimo = WmsErro(f"falha de rede: {e}")
            continue
        if res.status_code in (429, 500, 502, 503, 504):
            ultimo = WmsErro(f"HTTP {res.status_code}")
            continue
        if res.status_code != 200:
            raise WmsErro(f"HTTP {res.status_code}")
        corpo = res.content
        if b"ServiceExceptionReport" in corpo[:600]:
            achado = re.search(rb"<ServiceException[^>]*>(.*?)</ServiceException>", corpo, re.S)
            msg = achado.group(1).decode("utf-8", "replace").strip() if achado else "erro do servidor"
            primeira = msg.splitlines()[-1].strip() if msg else "erro do servidor"
            raise WmsErroServidor(primeira[:200])
        return corpo
    raise ultimo or WmsErro("falha desconhecida")


def _parametros_base(request: str, camada: str) -> dict[str, Any]:
    q = f"secar-pa:{camada}"
    base: dict[str, Any] = {"service": "WMS", "version": "1.1.1", "request": request, "srs": "EPSG:4326"}
    if request == "GetMap":
        base.update(layers=q, styles="", width=1024, height=1024)
    else:
        base.update(layers=q, query_layers=q, width=_JANELA_PX, height=_JANELA_PX)
    return base


# ------------------------------------------------------------------- localização
_RE_POLIGONO = re.compile(r"<Polygon[^>]*>(.*?)</Polygon>", re.S)
_RE_EXTERNO = re.compile(r"<outerBoundaryIs>.*?<coordinates>(.*?)</coordinates>", re.S)


def _bbox_do_kml(kml: str) -> tuple[float, float, float, float] | None:
    """Caixa (minx, miny, maxx, maxy) dos anéis externos de um KML do GeoServer."""
    xs: list[float] = []
    ys: list[float] = []
    for poligono in _RE_POLIGONO.findall(kml):
        externo = _RE_EXTERNO.search(poligono)
        if not externo:
            continue
        for ponto in externo.group(1).split():
            partes = ponto.split(",")
            if len(partes) >= 2:
                try:
                    xs.append(float(partes[0]))
                    ys.append(float(partes[1]))
                except ValueError:
                    continue
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _localizar_bbox(codigo: str) -> tuple[float, float, float, float] | None:
    params = _parametros_base("GetMap", WMS_CAMADA_IMOVEL)
    params.update(
        bbox="-59,-10,-46,3",  # Pará inteiro: quem escolhe o imóvel é só o filtro
        format="application/vnd.google-earth.kml+xml",
        format_options="kmscore:100",
        CQL_FILTER=f"cod_imovel='{codigo}'",
    )
    return _bbox_do_kml(_get(params).decode("utf-8", "replace"))


# -------------------------------------------------------------- consulta por janela
def _params_janela(camada: str, bbox: tuple[float, float, float, float], formato: str) -> dict[str, Any]:
    x0, y0, x1, y1 = bbox
    params = _parametros_base("GetFeatureInfo", camada)
    params.update(
        bbox=f"{x0 - _PAD_GRAUS},{y0 - _PAD_GRAUS},{x1 + _PAD_GRAUS},{y1 + _PAD_GRAUS}",
        x=_JANELA_PX // 2,
        y=_JANELA_PX // 2,
        info_format=formato,
        feature_count=1000,
        # metade da janela + 1: a busca cobre exatamente o imóvel, nada além
        buffer=_JANELA_PX // 2 + 1,
    )
    return params


def _feicoes(camada: str, bbox: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    corpo = _get(_params_janela(camada, bbox, "application/json"))
    try:
        dados = json.loads(corpo)
    except ValueError as e:
        raise WmsErro(f"resposta não é JSON ({camada})") from e
    feicoes = dados.get("features") if isinstance(dados, dict) else None
    if not isinstance(feicoes, list):
        raise WmsErro(f"resposta sem 'features' ({camada})")
    return [f for f in feicoes if isinstance(f, dict)]


def _registros_texto(camada: str, bbox: tuple[float, float, float, float]) -> list[dict[str, str | None]]:
    """GetFeatureInfo em `text/plain`: os timestamps vêm corretos (o JSON os desloca em +3 h)."""
    texto = _get(_params_janela(camada, bbox, "text/plain")).decode("utf-8", "replace")
    registros: list[dict[str, str | None]] = []
    atual: dict[str, str | None] = {}
    for linha in texto.splitlines():
        if linha.startswith("-----"):
            if atual:
                registros.append(atual)
                atual = {}
        elif " = " in linha and not linha.startswith("Results for"):
            chave, valor = linha.split(" = ", 1)
            valor = valor.strip()
            atual[chave.strip()] = None if valor == "null" else valor
    if atual:
        registros.append(atual)
    return registros


# ------------------------------------------------------------------------ ficha
def _titulares(pessoas: str | None, documentos: str | None) -> tuple[list[Titular], list[str]]:
    """Separa 'A,B' / '111,222' em titulares. Se as contagens não casam, não adivinha o pareamento."""
    nomes = [n.strip() for n in (pessoas or "").split(",") if n.strip()]
    docs = [normalizar_cpf_cnpj(d) or d.strip() for d in (documentos or "").split(",") if d.strip()]
    if not nomes and not docs:
        return [], []
    if len(nomes) == len(docs):
        return [Titular(n, d) for n, d in zip(nomes, docs)], []
    aviso = (
        f"Titulares: {len(nomes)} nome(s) para {len(docs)} documento(s); o pareamento não é "
        "confiável (nome com vírgula?). Conferir no portal."
    )
    return [Titular((pessoas or "").strip(), (documentos or "").strip())], [aviso]


def _inteiro(valor: Any) -> int | None:
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _decimal(valor: Any) -> float | None:
    try:
        return float(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _iso_utc(valor: str | None) -> str | None:
    """'2026-01-15 22:41:38.649' (sem fuso, na verdade UTC) → '2026-01-15T22:41:38.649Z'."""
    return f"{valor.strip().replace(' ', 'T', 1)}Z" if valor else None


def _preencher_ficha(imovel: ImovelWms, registro: dict[str, str | None]) -> None:
    imovel.id_imovel = _inteiro(registro.get("id_imovel"))
    imovel.protocolo = registro.get("protocolo")
    imovel.nome = registro.get("nome")
    imovel.tipo = registro.get("tipo")
    sigla = (registro.get("situacao") or "").upper()
    imovel.situacao = SITUACOES.get(sigla, registro.get("situacao"))
    imovel.area_declarada_ha = _decimal(registro.get("area_ha"))
    imovel.municipio = registro.get("municipio")
    imovel.cod_ibge = _inteiro(registro.get("id_municipio"))
    imovel.data_criacao = _iso_utc(registro.get("dat_criacao"))
    imovel.data_atualizacao = _iso_utc(registro.get("dat_atualizacao"))
    imovel.id_versao_anterior = _inteiro(registro.get("idt_imovel_anterior"))
    imovel.id_versao_posterior = _inteiro(registro.get("idt_imovel_posterior"))
    imovel.titulares, avisos = _titulares(registro.get("pessoas"), registro.get("cpfs_cnpjs"))
    imovel.avisos.extend(avisos)


def _montar_tema(chave: str, resultado: list[dict[str, Any]] | WmsErro, id_imovel: int | None, incluir_geometria: bool) -> TemaWms:
    cfg = TEMAS_WMS[chave]
    tema = TemaWms(chave=chave, rotulo=str(cfg["rotulo"]), camada=str(cfg["camada"]))
    if isinstance(resultado, WmsErro):
        tema.status, tema.aviso = "erro", f"indisponível por erro do servidor ({resultado})"
        return tema
    if id_imovel is None:
        tema.status, tema.aviso = "erro", "não foi possível identificar o imóvel (id) para filtrar o tema"
        return tema
    # a janela também pega feições de imóveis vizinhos que a cruzam: só vale o `idt_imovel` do imóvel
    proprias = [f for f in resultado if _inteiro((f.get("properties") or {}).get("idt_imovel")) == id_imovel]
    if not proprias:
        tema.status, tema.aviso = "vazio", "tema não publicado no WMS para este imóvel (não prova que ele não exista)"
        return tema
    tema.area_ha = sum(_decimal((f.get("properties") or {}).get("num_area")) or 0.0 for f in proprias)
    tema.feicoes = proprias if incluir_geometria else [{"properties": f.get("properties")} for f in proprias]
    return tema


# ------------------------------------------------------------------ orquestração
def consultar_imovel_wms(
    codigo_car: Any,
    temas: list[str] | None = None,
    incluir_geometria: bool = True,
    max_workers: int = 3,
) -> ImovelWms:
    """Consulta um imóvel pelo código do CAR. Nunca levanta por falha do WMS: preenche `avisos`.

    `max_workers` é baixo de propósito: o servidor é lento e devolve 504 sob carga.
    """
    imovel = ImovelWms(codigo_car=str(codigo_car or "").strip())
    codigo = normalizar_codigo_car(codigo_car)
    if codigo is None:
        imovel.avisos.append("Código do CAR inválido (esperado: UF-7 dígitos IBGE-32 caracteres).")
        return imovel
    imovel.codigo_car = codigo

    try:
        bbox = _localizar_bbox(codigo)
    except WmsErro as e:
        imovel.avisos.append(f"Falha ao localizar o imóvel no WMS: {e}")
        return imovel
    if bbox is None:
        imovel.avisos.append("Imóvel não encontrado no WMS.")
        return imovel

    imovel.encontrado = True
    imovel.bbox = bbox
    imovel.avisos.append(AVISO_STATUS)
    escolhidos = [t for t in (list(TEMAS_WMS) if temas is None else temas) if t in TEMAS_WMS]

    tarefas: dict[str, Any] = {
        "_imovel": lambda: _feicoes(WMS_CAMADA_IMOVEL, bbox),
        "_ficha": lambda: _registros_texto(WMS_CAMADA_TITULARIDADE, bbox),
    }
    for t in escolhidos:
        tarefas[t] = lambda t=t: _feicoes(str(TEMAS_WMS[t]["camada"]), bbox)

    resultados: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futuros = {k: pool.submit(f) for k, f in tarefas.items()}
        for k, fut in futuros.items():
            try:
                resultados[k] = fut.result()
            except WmsErro as e:
                resultados[k] = e

    # ficha (titular, datas, município)
    ficha = resultados["_ficha"]
    if isinstance(ficha, WmsErro):
        imovel.avisos.append(f"Titularidade indisponível por erro do servidor ({ficha}).")
    else:
        registro = next((r for r in ficha if r.get("codigo") == codigo), None)
        if registro is None:
            imovel.avisos.append("Titularidade: imóvel ausente na camada de titularidade do WMS.")
        else:
            _preencher_ficha(imovel, registro)

    # polígono do imóvel (e id, caso a ficha tenha falhado)
    base = resultados["_imovel"]
    if isinstance(base, WmsErro):
        imovel.avisos.append(f"Polígono do imóvel indisponível por erro do servidor ({base}).")
    else:
        feicao = next((f for f in base if (f.get("properties") or {}).get("cod_imovel") == codigo), None)
        if feicao is not None:
            props = feicao.get("properties") or {}
            if imovel.id_imovel is None:
                imovel.id_imovel = _inteiro(props.get("gid"))
            if imovel.situacao is None:
                imovel.situacao = str(props.get("status_imovel") or "").title() or None
            if imovel.area_declarada_ha is None:
                imovel.area_declarada_ha = _decimal(props.get("num_area_imovel"))
            if imovel.nome is None:
                imovel.nome = props.get("nom_imovel")
            if incluir_geometria:
                imovel.geometria = feicao.get("geometry")

    for t in escolhidos:
        imovel.temas[t] = _montar_tema(t, resultados[t], imovel.id_imovel, incluir_geometria)
    return imovel


# ------------------------------------------------------------------ comparações
def _igual(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-5)


def comparar_com_api(imovel: ImovelWms, areas_camadas_api: dict[str, float] | None) -> list[dict[str, Any]]:
    """Compara a área de cada tema do WMS com a da API autenticada (`areas_camadas` do registro)."""
    api = {chave_nome(k): v for k, v in (areas_camadas_api or {}).items()}
    linhas: list[dict[str, Any]] = []
    for chave, tema in imovel.temas.items():
        ref = next((api[chave_nome(n)] for n in TEMAS_WMS[chave]["ref_api"] if chave_nome(n) in api), None)  # type: ignore[union-attr]
        wms = tema.area_ha if tema.status == "ok" else None
        if tema.status == "erro":
            resultado = "indisponível no WMS (erro do servidor)"
        elif ref is None and wms is None:
            resultado = "sem dado nos dois"
        elif ref is None:
            resultado = "sem referência na API"
        elif wms is None:
            resultado = "ausente no WMS"
        else:
            resultado = "igual" if _igual(ref, wms) else "diferente"
        linhas.append(
            {
                "tema": tema.rotulo,
                "api_ha": ref,
                "wms_ha": wms,
                "diferenca_ha": (wms - ref) if (ref is not None and wms is not None) else None,
                "resultado": resultado,
            }
        )
    return linhas


def comparar_titularidade(imovel: ImovelWms, proprietarios_api: list[dict[str, Any]] | None) -> dict[str, str]:
    """Confere nomes e documentos do WMS contra os proprietários da API ('igual' | 'diferente' | 'indisponível')."""
    if not imovel.titulares or not proprietarios_api:
        return {"nomes": "indisponível", "documentos": "indisponível"}
    docs_wms = {normalizar_cpf_cnpj(t.documento) or t.documento for t in imovel.titulares}
    docs_api = {normalizar_cpf_cnpj(p.get("documento")) for p in proprietarios_api if p.get("documento")}
    nomes_wms = {chave_nome(t.nome) for t in imovel.titulares}
    nomes_api = {chave_nome(p.get("nome")) for p in proprietarios_api if p.get("nome")}
    return {
        "nomes": ("igual" if nomes_wms == nomes_api else "diferente") if nomes_api else "indisponível",
        "documentos": ("igual" if docs_wms == docs_api else "diferente") if docs_api else "indisponível",
    }
