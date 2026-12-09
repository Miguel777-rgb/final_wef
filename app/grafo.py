"""Carga del grafo de conocimiento y utilidades de consulta SPARQL (RDFLib)."""
from __future__ import annotations

import re
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path

import rdflib.plugins.sparql as rdflib_sparql
from rdflib import Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS, XSD
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

# FROM y FROM NAMED solo se refieren a los grafos cargados: RDFLib no descarga URL ni lee archivos.
rdflib_sparql.SPARQL_LOAD_GRAPHS = False
# RDFLib llama a SERVICE con urlopen sin tiempo de espera: se fija uno global para no colgar la página.
socket.setdefaulttimeout(30)

RAIZ = Path(__file__).resolve().parent.parent
PA = Namespace("https://ejemplo.org/patrimonio-arequipa#")
MCT = Namespace("https://ejemplo.org/mincetur/vocab#")
MCTR = Namespace("https://ejemplo.org/mincetur/recurso/")
WD = Namespace("http://www.wikidata.org/entity/")
CRM = Namespace("http://www.cidoc-crm.org/cidoc-crm/")
SCHEMA = Namespace("https://schema.org/")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")
GEO = Namespace("http://www.w3.org/2003/01/geo/wgs84_pos#")

# Cada archivo va en un grafo con nombre; el grafo por defecto es la unión de todos.
GRAFOS = {
    "urn:grafo:ontologia": ("rdf/patrimonio_arequipa.ttl", "Ontología y datos del proyecto (afirmado)"),
    "urn:grafo:mincetur": ("datos/mincetur/inventario_arequipa.ttl", "Inventario de Recursos Turísticos de MINCETUR"),
    "urn:grafo:alineacion": ("enlaces/alineacion_esquemas.ttl", "Alineación con CIDOC CRM, FOAF, Geo y Schema.org"),
    "urn:grafo:enlaces": ("enlaces/enlaces_sameas.ttl", "Enlaces owl:sameAs con MINCETUR y Wikidata"),
    "urn:grafo:inferido": ("rdf/inferencias_hermit.ttl", "Hechos inferidos por HermiT"),
}
PREFIJOS = {"": PA, "pa": PA, "mct": MCT, "mctr": MCTR, "wd": WD, "crm": CRM, "schema": SCHEMA, "foaf": FOAF, "geo": GEO,
            "owl": OWL, "rdf": RDF, "rdfs": RDFS, "skos": SKOS, "xsd": XSD}


def cargar(con_inferencias: bool) -> Dataset:
    ds = Dataset(default_union=True)
    for nombre, (archivo, _) in GRAFOS.items():
        if nombre == "urn:grafo:inferido" and not con_inferencias:
            continue
        ruta = RAIZ / archivo
        if ruta.exists():
            ds.graph(URIRef(nombre)).parse(ruta, format="turtle")
    for p, ns in PREFIJOS.items():
        if p:
            ds.bind(p, ns, override=True)
    return ds


# DS: lo afirmado (ontología, MINCETUR, alineación y enlaces). DS_INF: lo mismo más lo inferido.
DS = cargar(False)
DS_INF = cargar(True)
ONT = DS.graph(URIRef("urn:grafo:ontologia"))
INF = DS_INF.graph(URIRef("urn:grafo:inferido"))


def corto(u) -> str:
    s = str(u)
    for p, ns in PREFIJOS.items():
        if p and s.startswith(str(ns)):
            return f"{p}:{s[len(str(ns)):]}"
    return s


def etiqueta(u) -> str:
    """rdfs:label en español si existe; si no, la forma corta de la URI."""
    if not isinstance(u, URIRef):
        return str(u)
    mejor = None
    for o in DS.objects(u, RDFS.label):
        if getattr(o, "language", None) == "es":
            return str(o)
        mejor = mejor or str(o)
    if mejor:
        return mejor
    nombre = DS.value(u, MCT.nombre)
    return str(nombre) if nombre else corto(u).split(":", 1)[-1]


@dataclass
class Resultado:
    tipo: str                      # SELECT, ASK, CONSTRUCT o DESCRIBE
    columnas: list = field(default_factory=list)
    filas: list = field(default_factory=list)
    booleano: bool | None = None
    turtle: str = ""
    milisegundos: float = 0.0
    error: str = ""
    truncado: bool = False         # True si el SELECT tenía más filas que el límite


TIPOS = {"SelectQuery": "SELECT", "AskQuery": "ASK", "ConstructQuery": "CONSTRUCT", "DescribeQuery": "DESCRIBE"}
SERVICIOS_PERMITIDOS = {URIRef("https://query.wikidata.org/sparql")}


def _servicios(nodo, vistos=None):
    """IRI de cada SERVICE que aparece en el álgebra de la consulta."""
    vistos = vistos if vistos is not None else set()
    if id(nodo) in vistos:
        return []
    vistos.add(id(nodo))
    encontrados = []
    if isinstance(nodo, CompValue):
        if nodo.name == "ServiceGraphPattern":
            encontrados.append(nodo.get("term"))
        hijos = nodo.values()
    elif isinstance(nodo, (list, tuple, set)):
        hijos = nodo
    elif isinstance(nodo, dict):
        hijos = nodo.values()
    else:
        return encontrados
    for h in hijos:
        encontrados += _servicios(h, vistos)
    return encontrados


def con_prefijos(texto: str) -> str:
    """Antepone las declaraciones PREFIX que falten (RDFLib no acepta el prefijo vacío en initNs).

    RDFLib asocia un solo prefijo a cada espacio de nombres, así que para pa: se declara «:» o «pa:»,
    según cuál use la consulta, pero no ambos."""
    sin_prologo = re.sub(r"(?im)^\s*PREFIX.*$", "", texto)
    omitir = "" if re.search(r"(?<![\w:/])pa:", sin_prologo) else "pa"
    faltan = [f"PREFIX {p}: <{ns}>" for p, ns in PREFIJOS.items()
              if p != omitir and not re.search(rf"PREFIX\s+{re.escape(p)}:", texto, re.I)]
    return "\n".join(faltan) + "\n" + texto if faltan else texto


def ejecutar(texto: str, enlaces: dict | None = None, limite: int = 1000, inferencias: bool = False) -> Resultado:
    """Ejecuta una consulta de solo lectura; con inferencias=True incluye el grafo de HermiT.

    El tipo se decide con el analizador de RDFLib, que no acepta operaciones de actualización
    (INSERT, DELETE, LOAD...). SERVICE solo puede apuntar al endpoint de Wikidata."""
    texto = con_prefijos(texto)
    t0 = time.perf_counter()
    try:
        consulta = prepareQuery(texto)
    except Exception as e:
        return Resultado("?", error=f"Consulta no válida; solo se admiten SELECT, ASK, CONSTRUCT o DESCRIBE. {type(e).__name__}: {e}")
    tipo = TIPOS.get(consulta.algebra.name)
    if tipo is None:
        return Resultado("?", error="Solo se permiten consultas SELECT, ASK, CONSTRUCT o DESCRIBE.")
    if any(s not in SERVICIOS_PERMITIDOS for s in _servicios(consulta.algebra)):
        return Resultado(tipo, error="SERVICE solo admite el endpoint de Wikidata: <https://query.wikidata.org/sparql>.")
    r = Resultado(tipo)
    try:  # RDFLib evalúa al iterar: SERVICE, REGEX y otros errores aparecen aquí
        res = (DS_INF if inferencias else DS).query(consulta, initBindings=enlaces or {})
        if res.type == "ASK":
            r.booleano = bool(res.askAnswer)
        elif res.type in ("CONSTRUCT", "DESCRIBE"):
            g = Graph()
            for p, ns in PREFIJOS.items():
                if p:
                    g.bind(p, ns)
            for t in res:
                g.add(t)
            r.turtle = g.serialize(format="turtle")
            r.filas = [[len(g)]]
        else:
            r.columnas = [str(v) for v in res.vars]
            for i, fila in enumerate(res):
                if i >= limite:
                    r.truncado = True
                    break
                r.filas.append(list(fila))
    except Exception as e:
        return Resultado(tipo, error=f"{type(e).__name__}: {e}")
    r.milisegundos = (time.perf_counter() - t0) * 1000
    return r


def tipos(u, grafo=None) -> list:
    g = grafo if grafo is not None else ONT
    return [c for c in g.objects(u, RDF.type) if c != OWL.NamedIndividual and str(c).startswith(str(PA))]


def resumen() -> dict:
    """Cifras del grafo que se muestran en la portada."""
    individuos = set(ONT.subjects(RDF.type, OWL.NamedIndividual))
    return {
        "triples": len(DS_INF),
        "triples_por_grafo": {n: (len(DS_INF.graph(URIRef(n))), d) for n, (_, d) in GRAFOS.items()},
        "clases": len({c for c in ONT.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}),
        "prop_objeto": len(set(ONT.subjects(RDF.type, OWL.ObjectProperty))),
        "prop_datos": len(set(ONT.subjects(RDF.type, OWL.DatatypeProperty))),
        "individuos": len(individuos),
        "sameas": len(set(DS.graph(URIRef("urn:grafo:enlaces")).subject_objects(OWL.sameAs))),
        "inferidos": len(INF),
    }
