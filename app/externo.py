"""Consumo de fuentes externas: endpoint SPARQL de Wikidata y API REST de Wikipedia.

Las respuestas se guardan en datos/cache_externo/ (JSON). Si la red falla, la aplicación usa
la última respuesta guardada e indica su fecha. Ninguna de las dos fuentes requiere clave de API.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
CACHE = RAIZ / "datos" / "cache_externo"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIPEDIA_REST = "https://es.wikipedia.org/api/rest_v1/page/summary/"
CABECERAS = {"User-Agent": "academic-sparql-client/1.0"}
VIGENCIA_HORAS = 24
AREQUIPA_PROVINCIA = "Q601118"


class Respuesta:
    """Datos externos junto con su procedencia: 'en vivo', 'caché' o 'sin datos'."""

    def __init__(self, datos, origen: str, fecha: str = "", error: str = ""):
        self.datos, self.origen, self.fecha, self.error = datos, origen, fecha, error

    @property
    def ok(self) -> bool:
        return self.datos is not None


def _ruta(clave: str) -> Path:
    return CACHE / f"{hashlib.sha1(clave.encode()).hexdigest()[:16]}.json"


def _leer_cache(clave: str):
    """Lee una respuesta guardada; un archivo dañado o a medio escribir se trata como inexistente."""
    try:
        contenido = json.loads(_ruta(clave).read_text(encoding="utf-8"))
        return contenido["datos"], contenido["fecha"], float(contenido["guardado"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, "", 0.0


def escribir_json(ruta: Path, contenido) -> None:
    """Escribe en un archivo temporal y lo renombra: otra petición nunca ve un JSON incompleto."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f"{ruta.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(contenido, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def _guardar_cache(clave: str, datos, descripcion: str) -> str:
    fecha = datetime.now().strftime("%Y-%m-%d %H:%M")
    escribir_json(_ruta(clave), {"descripcion": descripcion, "fecha": fecha, "guardado": time.time(), "datos": datos})
    return fecha


def _obtener(clave: str, descripcion: str, pedir, forzar: bool = False) -> Respuesta:
    """Devuelve la caché vigente, o pide los datos a la fuente; si la fuente falla, usa la caché vencida.
    Con forzar=True se consulta la fuente aunque la caché esté vigente (botón «Actualizar»)."""
    datos, fecha, guardado = _leer_cache(clave)
    if not forzar and datos is not None and time.time() - guardado < VIGENCIA_HORAS * 3600:
        return Respuesta(datos, "caché", fecha)
    try:
        nuevos = pedir()
        return Respuesta(nuevos, "en vivo", _guardar_cache(clave, nuevos, descripcion))
    except (requests.RequestException, ValueError, KeyError) as e:
        if datos is not None:
            return Respuesta(datos, "caché", fecha, f"No se pudo actualizar: {type(e).__name__}")
        return Respuesta(None, "sin datos", error=f"{type(e).__name__}: {e}")


def sparql_wikidata(consulta: str, descripcion: str, forzar: bool = False) -> Respuesta:
    """Ejecuta una consulta SELECT en el endpoint público de Wikidata (JSON de resultados SPARQL 1.1)."""
    def pedir():
        for intento in range(3):
            r = requests.get(WIKIDATA_SPARQL, params={"query": consulta, "format": "json"},
                             headers={**CABECERAS, "Accept": "application/sparql-results+json"}, timeout=30)
            if r.status_code == 429 and intento < 2:  # el servicio limita la frecuencia de consultas
                espera = r.headers.get("Retry-After", "5")
                time.sleep(min(int(espera) if espera.isdigit() else 5, 10))
                continue
            r.raise_for_status()
            return [{k: v["value"] for k, v in fila.items()} for fila in r.json()["results"]["bindings"]]
    return _obtener("wd:" + consulta, descripcion, pedir, forzar)


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def _punto(wkt: str):
    """Convierte 'Point(lon lat)' de Wikidata en (lat, lon)."""
    if not wkt or not wkt.startswith("Point("):
        return None
    lon, lat = wkt[6:-1].split()
    return float(lat), float(lon)


def fichas_wikidata(qids: list[str], forzar: bool = False) -> Respuesta:
    """Datos de Wikidata para varios elementos: etiqueta, descripción, imagen, coordenadas,
    declaratorias (P1435), fecha de inicio (P571), estilo (P149), categoría de Commons y artículo en Wikipedia."""
    qids = sorted(set(qids))
    valores = " ".join(f"wd:{q}" for q in qids)
    consulta = f"""SELECT ?item ?etiqueta ?descripcion (SAMPLE(?img) AS ?imagen) (SAMPLE(?coord) AS ?punto)
       (GROUP_CONCAT(DISTINCT ?declEt; separator=" | ") AS ?declaratorias)
       (MIN(YEAR(?inicio)) AS ?anio) (GROUP_CONCAT(DISTINCT ?estiloEt; separator=" | ") AS ?estilos)
       (SAMPLE(?cat) AS ?commons) (SAMPLE(?art) AS ?articulo)
WHERE {{
  VALUES ?item {{ {valores} }}
  OPTIONAL {{ ?item rdfs:label ?etiqueta FILTER(LANG(?etiqueta) = "es") }}
  OPTIONAL {{ ?item schema:description ?descripcion FILTER(LANG(?descripcion) = "es") }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item wdt:P625 ?coord }}
  OPTIONAL {{ ?item wdt:P1435 ?decl . ?decl rdfs:label ?declEt FILTER(LANG(?declEt) = "es") }}
  OPTIONAL {{ ?item wdt:P571 ?inicio }}
  OPTIONAL {{ ?item wdt:P149 ?estilo . ?estilo rdfs:label ?estiloEt FILTER(LANG(?estiloEt) = "es") }}
  OPTIONAL {{ ?item wdt:P373 ?cat }}
  OPTIONAL {{ ?art schema:about ?item ; schema:isPartOf <https://es.wikipedia.org/> }}
}} GROUP BY ?item ?etiqueta ?descripcion"""
    r = sparql_wikidata(consulta, f"Fichas de Wikidata ({len(qids)} elementos)", forzar)
    if r.ok:
        fichas = {}
        for f in r.datos:
            punto = _punto(f.get("punto", ""))
            fichas[_qid(f["item"])] = {
                "etiqueta": f.get("etiqueta", ""), "descripcion": f.get("descripcion", ""),
                "imagen": f.get("imagen", ""), "lat": punto[0] if punto else None, "lon": punto[1] if punto else None,
                "declaratorias": [d for d in f.get("declaratorias", "").split(" | ") if d],
                "anio": int(float(f["anio"])) if f.get("anio") else None,
                "estilos": [e for e in f.get("estilos", "").split(" | ") if e],
                "commons": f.get("commons", ""), "articulo": f.get("articulo", ""),
            }
        r.datos = fichas
    return r


def miniatura(imagen: str, ancho: int = 480) -> str:
    """URL de una versión reducida de una imagen de Wikimedia Commons."""
    if not imagen:
        return ""
    archivo = urllib.parse.unquote(imagen.rsplit("/", 1)[-1])
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(archivo)}?width={ancho}"


def resumen_wikipedia(articulo: str, forzar: bool = False) -> Respuesta:
    """Resumen del artículo de Wikipedia en español mediante su API REST (/page/summary)."""
    if not articulo:
        return Respuesta(None, "sin datos", error="El elemento de Wikidata no tiene artículo en es.wikipedia.")
    titulo = urllib.parse.unquote(articulo.rsplit("/wiki/", 1)[-1])

    def pedir():
        r = requests.get(WIKIPEDIA_REST + urllib.parse.quote(titulo, safe=""), headers=CABECERAS, timeout=20)
        r.raise_for_status()
        j = r.json()
        return {"titulo": j.get("title", titulo), "extracto": j.get("extract", ""),
                "url": j.get("content_urls", {}).get("desktop", {}).get("page", articulo)}
    return _obtener("wp:" + titulo, f"Resumen de Wikipedia: {titulo}", pedir, forzar)


def patrimonio_wikidata_arequipa(forzar: bool = False) -> Respuesta:
    """Elementos de Wikidata con declaratoria patrimonial (P1435) dentro de la provincia de Arequipa."""
    consulta = f"""SELECT ?item ?etiqueta (SAMPLE(?coord) AS ?punto)
       (GROUP_CONCAT(DISTINCT ?claseEt; separator=", ") AS ?clases)
       (GROUP_CONCAT(DISTINCT ?declEt; separator=" | ") AS ?declaratorias)
WHERE {{
  ?item wdt:P131+ wd:{AREQUIPA_PROVINCIA} ; wdt:P1435 ?decl .
  ?decl rdfs:label ?declEt FILTER(LANG(?declEt) = "es")
  OPTIONAL {{ ?item rdfs:label ?etiqueta FILTER(LANG(?etiqueta) = "es") }}
  OPTIONAL {{ ?item wdt:P625 ?coord }}
  OPTIONAL {{ ?item wdt:P31 ?c . ?c rdfs:label ?claseEt FILTER(LANG(?claseEt) = "es") }}
}} GROUP BY ?item ?etiqueta ORDER BY ?etiqueta"""
    r = sparql_wikidata(consulta, "Bienes con declaratoria patrimonial en la provincia de Arequipa", forzar)
    if r.ok:
        lista = []
        for f in r.datos:
            punto = _punto(f.get("punto", ""))
            lista.append({"qid": _qid(f["item"]), "etiqueta": f.get("etiqueta", "") or _qid(f["item"]),
                          "lat": punto[0] if punto else None, "lon": punto[1] if punto else None,
                          "clases": f.get("clases", ""), "declaratorias": f.get("declaratorias", "")})
        r.datos = lista
    return r


def distancia_m(a, b) -> float | None:
    """Distancia en metros entre dos puntos (lat, lon) con la fórmula del haverseno."""
    if not a or not b or None in (*a, *b):
        return None
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))
