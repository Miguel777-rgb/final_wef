"""Conjunto de prueba MINCETUR y generación de enlaces RDF (owl:sameAs).

Pasos:
  1. Convierte datos/mincetur/inventario_arequipa.csv (recursos turísticos de la provincia
     de Arequipa) a RDF con un mapeo personalizado: cada fila es un recurso mctr:<código>,
     ocho columnas se convierten en propiedades mct:, la URL en rdfs:seeAlso y la fecha de
     corte en metadato del conjunto. Corrige las coordenadas, que en la fuente vienen con
     latitud y longitud invertidas, y descarta las que caen fuera de la provincia.
  2. Compara los bienes y lugares de la ontología con los recursos del inventario según
     tipo compatible, similitud del nombre, distancia y distrito, y decide qué pares
     representan la misma entidad.
  3. Verifica en Wikidata los QID curados en el Avance 1 (etiqueta o distancia a la ficha
     de MINCETUR) y publica owl:sameAs solo para los verificados que denotan la misma entidad.
  4. Escribe enlaces/enlaces_sameas.ttl y enlaces/reporte_enlaces.csv.

Uso:  python python/generar_enlaces.py [--sin-red]
"""
import argparse
import csv
import json
import math
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, XSD

RAIZ = Path(__file__).resolve().parents[1]
CSV_MCT = RAIZ / "datos" / "mincetur" / "inventario_arequipa.csv"
TTL_MCT = RAIZ / "datos" / "mincetur" / "inventario_arequipa.ttl"
TTL_PA = RAIZ / "rdf" / "patrimonio_arequipa.ttl"
TTL_ENL = RAIZ / "enlaces" / "enlaces_sameas.ttl"
REPORTE = RAIZ / "enlaces" / "reporte_enlaces.csv"

PA = Namespace("https://ejemplo.org/patrimonio-arequipa#")
MCT = Namespace("https://ejemplo.org/mincetur/vocab#")
MCTR = Namespace("https://ejemplo.org/mincetur/recurso/")
WD = Namespace("http://www.wikidata.org/entity/")
ONT_PA = URIRef("https://ejemplo.org/patrimonio-arequipa")
ONT_MCT = URIRef("https://ejemplo.org/mincetur/inventario-arequipa")
ONT_ALI = URIRef("https://ejemplo.org/patrimonio-arequipa/alineacion")
ONT_ENL = URIRef("https://ejemplo.org/patrimonio-arequipa/enlaces")

# Alineación de valores: subtipos del inventario compatibles con cada clase de la ontología.
TIPOS_COMPATIBLES = {
    PA.Iglesia: {"Iglesias", "Basílica", "Capilla", "Santuario"},
    PA.Monasterio: {"Monasterio", "Convento"},
    # Conjuntos de iglesia y convento: el inventario los registra como iglesia o como complejo.
    PA.EdificioReligioso: {"Iglesias", "Convento", "Monasterio", "Complejo monumental"},
    PA.Casona: {"Casa de Valor Arquitectónico", "Casona", "Casas Museo"},
    PA.Puente: {"Puentes"},
    PA.Molino: {"Molino"},
    PA.ZonaPatrimonial: {"Centros Históricos"},
    PA.SitioDeInteres: {"Formaciones rocosas(bosque de piedra)"},
}
UMBRAL_METROS = {PA.ZonaPatrimonial: 1000}  # una zona de 166 ha admite puntos representativos distintos
UMBRAL_DEFECTO = 150
SIMILITUD_MINIMA = 0.5
# Palabras que describen el tipo y no distinguen una entidad de otra.
GENERICAS = {"de", "del", "la", "las", "el", "los", "y", "o", "iglesia", "basilica", "monasterio",
             "casa", "casona", "palacio", "molino", "puente", "canteras", "cantera", "antiguo", "real",
             "distrito", "provincia"}
# Individuos con QID que NO se enlazan con owl:sameAs y su justificación (en la ontología
# se relacionan con skos:closeMatch o skos:relatedMatch).
SIN_SAMEAS_WIKIDATA = {
    PA.IglesiaYanahuara: "Q42798678 describe el conjunto iglesia y convento; la iglesia es parte de él (skos:closeMatch)",
    PA.IglesiaSanAgustin: "Q42794909 describe el conjunto iglesia, claustro y convento; la iglesia es parte de él (skos:closeMatch)",
}
# Rectángulo aproximado de la provincia de Arequipa para validar coordenadas corregidas.
PROVINCIA = {"lat": (-17.0, -15.8), "lon": (-72.2, -71.0)}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", " ", texto)


def tokens(texto: str) -> set:
    return {t for t in normalizar(texto).split() if t not in GENERICAS and len(t) > 1}


def similitud(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def distancia_m(lat1, lon1, lat2, lon2) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- 1. CSV -> RDF
@dataclass
class Recurso:
    uri: URIRef
    codigo: str
    nombre: str
    distrito: str
    categoria: str
    subtipo: str
    lat: float | None
    lon: float | None


def corregir_coordenadas(lat_txt: str, lon_txt: str):
    """En la fuente, la columna LATITUD trae la longitud y viceversa."""
    try:
        a, b = float(lat_txt.strip()), float(lon_txt.strip())
    except ValueError:
        return None, None, "sin coordenadas"
    if -82 <= a <= -68 and -19 <= b <= 0:
        lat, lon, estado = b, a, "invertidas y corregidas"
    elif -19 <= a <= 0 and -82 <= b <= -68:
        lat, lon, estado = a, b, "correctas"
    else:
        return None, None, "fuera del territorio peruano"
    if not (PROVINCIA["lat"][0] <= lat <= PROVINCIA["lat"][1] and PROVINCIA["lon"][0] <= lon <= PROVINCIA["lon"][1]):
        return None, None, "fuera de la provincia (descartadas)"
    return lat, lon, estado


def convertir_mincetur() -> tuple[Graph, list]:
    g = Graph()
    for p, ns in (("mct", MCT), ("mctr", MCTR), ("owl", OWL), ("dcterms", DCTERMS)):
        g.bind(p, ns)
    g.add((ONT_MCT, RDF.type, OWL.Ontology))
    g.add((ONT_MCT, RDFS.label, Literal("Inventario de Recursos Turísticos de MINCETUR: provincia de Arequipa (conjunto de prueba)", lang="es")))
    g.add((ONT_MCT, DCTERMS.source, URIRef("https://www.mincetur.gob.pe/Datos_abiertos/DGET/Inventario_recursos_turisticos.csv")))
    g.add((ONT_MCT, DCTERMS.created, Literal(date.today().isoformat(), datatype=XSD.date)))
    g.add((MCT.RecursoTuristico, RDF.type, OWL.Class))
    g.add((MCT.RecursoTuristico, RDFS.label, Literal("Recurso turístico", lang="es")))
    for prop, rango in (("codigo", XSD.string), ("nombre", XSD.string), ("categoria", XSD.string),
                        ("tipo", XSD.string), ("subtipo", XSD.string), ("distrito", XSD.string),
                        ("latitud", XSD.decimal), ("longitud", XSD.decimal)):
        g.add((MCT[prop], RDF.type, OWL.DatatypeProperty))
        g.add((MCT[prop], RDFS.domain, MCT.RecursoTuristico))
        g.add((MCT[prop], RDFS.range, rango))
    for a in (DCTERMS.source, DCTERMS.created, DCTERMS.date):
        g.add((a, RDF.type, OWL.AnnotationProperty))

    recursos, estados, cortes = [], {}, set()
    with CSV_MCT.open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    for fila in filas:
        codigo = fila["CODIGO DEL RECURSO"].strip()
        uri = MCTR[codigo]
        nombre = fila["NOMBRE DEL RECURSO"].strip()
        lat, lon, estado = corregir_coordenadas(fila["LATITUD"], fila["LONGITUD"])
        estados[estado] = estados.get(estado, 0) + 1
        g.add((uri, RDF.type, OWL.NamedIndividual))
        g.add((uri, RDF.type, MCT.RecursoTuristico))
        g.add((uri, RDFS.label, Literal(nombre, lang="es")))
        g.add((uri, RDFS.seeAlso, URIRef(fila["URL"].strip())))
        g.add((uri, MCT.codigo, Literal(codigo)))
        g.add((uri, MCT.nombre, Literal(nombre)))
        g.add((uri, MCT.categoria, Literal(fila["CATEGORÍA"].strip())))
        g.add((uri, MCT.tipo, Literal(fila["TIPO DE CATEGORÍA"].strip())))
        g.add((uri, MCT.subtipo, Literal(fila["SUB TIPO CATEGORÍA"].strip())))
        g.add((uri, MCT.distrito, Literal(fila["DISTRITO"].strip())))
        corte = fila["FECHA_DE_CORTE"].strip()
        cortes.add(f"{corte[:4]}-{corte[4:6]}-{corte[6:]}")
        if lat is not None:
            g.add((uri, MCT.latitud, Literal(Decimal(str(lat)), datatype=XSD.decimal)))
            g.add((uri, MCT.longitud, Literal(Decimal(str(lon)), datatype=XSD.decimal)))
        recursos.append(Recurso(uri, codigo, nombre, fila["DISTRITO"].strip(), fila["CATEGORÍA"].strip(),
                                fila["SUB TIPO CATEGORÍA"].strip(), lat, lon))

    for c in sorted(cortes):  # fecha de corte del inventario (dato del conjunto, no de cada recurso)
        g.add((ONT_MCT, DCTERMS.date, Literal(c, datatype=XSD.date)))
    encabezado = ("# Conjunto de prueba: Inventario de Recursos Turísticos de MINCETUR (provincia de Arequipa)\n"
                  "# Generado por python/generar_enlaces.py desde datos/mincetur/inventario_arequipa.csv.\n"
                  "# Mapeo personalizado: cada fila es un recurso mctr:<código>; ocho columnas son propiedades\n"
                  "# mct:, la URL es rdfs:seeAlso y la fecha de corte es metadato del conjunto. REGIÓN y\n"
                  "# PROVINCIA se omiten porque son constantes; las coordenadas se intercambian (vienen invertidas).\n\n")
    TTL_MCT.write_text(encabezado + g.serialize(format="turtle"), encoding="utf-8")
    print(f"[1] {len(recursos)} recursos convertidos -> {TTL_MCT.relative_to(RAIZ)} ({len(g)} triples)")
    print("    Coordenadas: " + ", ".join(f"{v} {k}" for k, v in sorted(estados.items())))
    return g, recursos


# ---------------------------------------------------------------- 2. Comparación
@dataclass
class Bien:
    uri: URIRef
    clase: URIRef
    nombre: str
    lat: float | None
    lon: float | None
    distrito: str | None
    qid: str | None


CONSULTA_BIENES = """
SELECT ?x ?clase ?nombre ?lat ?lon ?distrito ?qid WHERE {
  VALUES ?clase { pa:Iglesia pa:EdificioReligioso pa:Monasterio pa:Casona pa:Puente pa:Molino pa:ZonaPatrimonial pa:SitioDeInteres }
  ?x a ?clase ; rdfs:label ?nombre .
  OPTIONAL { ?x pa:latitud ?lat ; pa:longitud ?lon }
  OPTIONAL { ?x pa:ubicadoEn+ ?d . ?d a pa:Distrito ; rdfs:label ?distrito }
  OPTIONAL { ?x pa:qidWikidata ?qid }
}"""


def leer_bienes(g: Graph) -> list:
    bienes = []
    for f in g.query(CONSULTA_BIENES, initNs={"pa": PA, "rdfs": RDFS}):
        bienes.append(Bien(f.x, f.clase, str(f.nombre), float(f.lat) if f.lat is not None else None,
                           float(f.lon) if f.lon is not None else None,
                           str(f.distrito) if f.distrito is not None else None,
                           str(f.qid) if f.qid is not None else None))
    return bienes


def comparar(b: Bien, r: Recurso) -> dict:
    sim = similitud(b.nombre, r.nombre)
    dist = distancia_m(b.lat, b.lon, r.lat, r.lon) if None not in (b.lat, b.lon, r.lat, r.lon) else None
    compatible = r.subtipo in TIPOS_COMPATIBLES.get(b.clase, set())
    distrito = None
    if b.distrito:
        distrito = normalizar(b.distrito).replace("distrito de ", "").strip() == normalizar(r.distrito).strip()
    umbral = UMBRAL_METROS.get(b.clase, UMBRAL_DEFECTO)
    if not compatible:
        ok, motivo = False, f"tipo incompatible: {b.clase.split('#')[1]} frente a «{r.subtipo}»"
    elif sim < SIMILITUD_MINIMA:
        ok, motivo = False, f"nombre distinto (similitud {sim:.2f})"
    elif dist is not None:
        ok = dist <= umbral
        motivo = (f"tipo compatible, nombre {sim:.2f} y {dist:.0f} m" if ok
                  else f"a {dist:.0f} m, supera el umbral de {umbral} m")
    elif distrito:
        ok, motivo = True, f"sin coordenadas propias; tipo, nombre ({sim:.2f}) y distrito coinciden"
    else:
        ok, motivo = False, "sin coordenadas y sin distrito confirmado"
    return {"bien": b, "recurso": r, "similitud": sim, "distancia": dist, "compatible": compatible,
            "distrito": distrito, "enlazar": ok, "motivo": motivo}


def generar_candidatos(bienes, recursos) -> list:
    pares = []
    for b in bienes:
        for r in recursos:
            c = comparar(b, r)
            d = c["distancia"]
            cerca = d is not None and (d <= 100 or (c["compatible"] and d <= 1000))
            if c["enlazar"] or c["similitud"] >= 0.3 or cerca:
                pares.append(c)
    # Un individuo solo puede ser la misma entidad que un recurso: se conserva el mejor par.
    elegidos = {}
    for c in sorted((c for c in pares if c["enlazar"]), key=lambda c: (-c["similitud"], c["distancia"] or 0)):
        if c["bien"].uri in {x["bien"].uri for x in elegidos.values()} or c["recurso"].uri in elegidos:
            c["enlazar"], c["motivo"] = False, "descartado: ya existe un par mejor para este individuo"
            continue
        elegidos[c["recurso"].uri] = c
    return pares


# ---------------------------------------------------------------- 3. Wikidata
def verificar_wikidata(qids: list) -> dict:
    valores = " ".join(f"wd:{q}" for q in qids)
    consulta = f"""SELECT ?item ?etiqueta (GROUP_CONCAT(DISTINCT ?claseEtiqueta; separator=", ") AS ?clases)
                   (SAMPLE(CONCAT(STR(?la), " ", STR(?lo))) AS ?coord) WHERE {{
      VALUES ?item {{ {valores} }}
      OPTIONAL {{ ?item rdfs:label ?etiqueta FILTER(LANG(?etiqueta) = "es") }}
      OPTIONAL {{ ?item wdt:P31 ?c . ?c rdfs:label ?claseEtiqueta FILTER(LANG(?claseEtiqueta) = "es") }}
      OPTIONAL {{ ?item p:P625/psv:P625 [ wikibase:geoLatitude ?la ; wikibase:geoLongitude ?lo ] }}
    }} GROUP BY ?item ?etiqueta"""
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": consulta, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": "academic-sparql-client/1.0",
                                               "Accept": "application/sparql-results+json"})
    for intento in range(4):  # el servicio limita la frecuencia de consultas (HTTP 429)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                datos = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or intento == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * (intento + 1))
    res = {}
    for b in datos["results"]["bindings"]:
        q = b["item"]["value"].rsplit("/", 1)[1]
        la, lo = (float(x) for x in b["coord"]["value"].split()) if "coord" in b else (None, None)
        res[q] = {"etiqueta": b.get("etiqueta", {}).get("value", ""), "clases": b.get("clases", {}).get("value", ""),
                  "lat": la, "lon": lo}
    return res


# ---------------------------------------------------------------- 4. Salida
def anotar(g: Graph, s, o, texto: str) -> None:
    ax = BNode()
    g.add((ax, RDF.type, OWL.Axiom))
    g.add((ax, OWL.annotatedSource, s))
    g.add((ax, OWL.annotatedProperty, OWL.sameAs))
    g.add((ax, OWL.annotatedTarget, o))
    g.add((ax, RDFS.comment, Literal(texto, lang="es")))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sin-red", action="store_true", help="no consultar Wikidata")
    args = ap.parse_args()

    _, recursos = convertir_mincetur()
    g_pa = Graph().parse(TTL_PA, format="turtle")
    bienes = leer_bienes(g_pa)
    print(f"[2] {len(bienes)} bienes y lugares de la ontología comparados con {len(recursos)} recursos")
    pares = generar_candidatos(bienes, recursos)
    enlaces_mct = [c for c in pares if c["enlazar"]]
    rechazados = [c for c in pares if not c["enlazar"]]
    print(f"    {len(pares)} candidatos: {len(enlaces_mct)} enlaces aceptados y {len(rechazados)} rechazados")

    enl = Graph()
    for p, ns in (("pa", PA), ("mctr", MCTR), ("wd", WD), ("owl", OWL), ("dcterms", DCTERMS)):
        enl.bind(p, ns)
    enl.add((ONT_ENL, RDF.type, OWL.Ontology))
    enl.add((ONT_ENL, OWL.imports, ONT_ALI))
    enl.add((ONT_ENL, RDFS.label, Literal("Enlaces owl:sameAs del proyecto de patrimonio de Arequipa", lang="es")))
    enl.add((ONT_ENL, DCTERMS.created, Literal(date.today().isoformat(), datatype=XSD.date)))
    for a in (DCTERMS.created,):
        enl.add((a, RDF.type, OWL.AnnotationProperty))
    for c in enlaces_mct:
        b, r = c["bien"], c["recurso"]
        enl.add((b.uri, OWL.sameAs, r.uri))
        anotar(enl, b.uri, r.uri, f"MINCETUR ficha {r.codigo} «{r.nombre}»: {c['motivo']}.")

    # Wikidata: los QID se curaron a mano en el Avance 1. Aquí se verifican: se publica
    # owl:sameAs si la etiqueta coincide (similitud >= 0.5) o si la coordenada de Wikidata
    # está dentro del umbral respecto de la ficha de MINCETUR enlazada; si no, queda para
    # revisión manual. Sin conexión se publican los QID curados y se avisa.
    con_qid = sorted({(s, str(o)) for s, o in g_pa.subject_objects(PA.qidWikidata)}, key=lambda x: str(x[0]))
    verif, en_linea = {}, False
    if not args.sin_red:
        try:
            verif = verificar_wikidata([q for _, q in con_qid])
            en_linea = True
            print(f"[3] Wikidata respondió para {len(verif)} de {len(con_qid)} QID")
        except Exception as e:  # sin conexión o servicio no disponible
            print(f"[3] Wikidata no disponible ({type(e).__name__} {getattr(e, 'code', '')}); se usan los QID curados sin verificar")
    mct_por_bien = {c["bien"].uri: c for c in enlaces_mct}
    clase_de = {b.uri: b.clase for b in bienes}
    filas_wd = []
    for s, q in con_qid:
        etiqueta = str(g_pa.value(s, RDFS.label))
        v = verif.get(q, {})
        sim = similitud(etiqueta, v["etiqueta"]) if v else None
        dist = None
        c_mct = mct_por_bien.get(s)
        if c_mct and v.get("lat") is not None and c_mct["recurso"].lat is not None:
            dist = distancia_m(v["lat"], v["lon"], c_mct["recurso"].lat, c_mct["recurso"].lon)
        if s in SIN_SAMEAS_WIKIDATA:
            filas_wd.append([etiqueta, q, sim, dist, "rechazar", SIN_SAMEAS_WIKIDATA[s], v.get("clases", "")])
            continue
        umbral = UMBRAL_METROS.get(clase_de.get(s), UMBRAL_DEFECTO)
        pruebas = []
        if sim is not None and sim >= SIMILITUD_MINIMA:
            pruebas.append(f"etiqueta «{v['etiqueta']}» (similitud {sim:.2f})")
        if dist is not None and dist <= umbral:
            pruebas.append(f"coordenada a {dist:.0f} m de la ficha {c_mct['recurso'].codigo} de MINCETUR")
        if en_linea and not pruebas:
            motivo = "revisión manual: la etiqueta no coincide y no hay ficha de MINCETUR cercana"
            filas_wd.append([etiqueta, q, sim, dist, "revisar", motivo, v.get("clases", "")])
            continue
        motivo = "QID curado en el Avance 1; " + ("; ".join(pruebas) if pruebas else "sin verificación en línea")
        if v:
            enl.add((WD[q], RDFS.label, Literal(v["etiqueta"] or etiqueta, lang="es")))
        enl.add((WD[q], RDF.type, OWL.NamedIndividual))
        enl.add((s, OWL.sameAs, WD[q]))
        anotar(enl, s, WD[q], f"Wikidata {q}: {motivo}.")
        filas_wd.append([etiqueta, q, sim, dist, "enlazar", motivo, v.get("clases", "")])
    # Individuos que la ontología solo relaciona con Wikidata (sin identidad).
    for s, o in g_pa.subject_objects(URIRef("http://www.w3.org/2004/02/skos/core#relatedMatch")):
        if str(o).startswith(str(WD)):
            filas_wd.append([str(g_pa.value(s, RDFS.label)), str(o).rsplit("/", 1)[1], None, None, "rechazar",
                             str(g_pa.value(s, RDFS.comment)), ""])

    encabezado = ("# Enlaces RDF (RDF Link Generation) - Proyecto final\n"
                  "# Generado por python/generar_enlaces.py. Cada owl:sameAs lleva una anotación de axioma\n"
                  "# (owl:Axiom + rdfs:comment) con la evidencia que justifica la identidad.\n\n")
    TTL_ENL.write_text(encabezado + enl.serialize(format="turtle"), encoding="utf-8")
    total_sameas = len(list(enl.triples((None, OWL.sameAs, None))))
    print(f"[4] {total_sameas} enlaces owl:sameAs -> {TTL_ENL.relative_to(RAIZ)}")

    with REPORTE.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["destino", "individuo", "clase", "recurso_o_qid", "nombre_externo", "subtipo_o_clases",
                    "similitud", "distancia_m", "decision", "motivo"])
        for c in sorted(pares, key=lambda c: (c["bien"].nombre, not c["enlazar"], c["recurso"].codigo)):
            b, r = c["bien"], c["recurso"]
            w.writerow(["MINCETUR", b.nombre, b.clase.split("#")[1], r.codigo, r.nombre, r.subtipo,
                        f"{c['similitud']:.2f}", "" if c["distancia"] is None else f"{c['distancia']:.0f}",
                        "enlazar" if c["enlazar"] else "rechazar", c["motivo"]])
        for et, q, sim, dist, dec, mot, clases in filas_wd:
            w.writerow(["Wikidata", et, "", q, "", clases, "" if sim is None else f"{sim:.2f}",
                        "" if dist is None else f"{dist:.0f}", dec, mot])
    print(f"    Reporte de candidatos -> {REPORTE.relative_to(RAIZ)}")

    print("\nEnlaces aceptados con MINCETUR:")
    for c in sorted(enlaces_mct, key=lambda c: c["bien"].nombre):
        print(f"  {c['bien'].nombre:<40} = ficha {c['recurso'].codigo:<6} ({c['motivo']})")
    print("\nCandidatos rechazados con nombre parecido o muy cercanos:")
    destacados = [c for c in rechazados if c["similitud"] >= 0.3 or (c["distancia"] is not None and c["distancia"] <= 60)]
    for c in sorted(destacados, key=lambda c: c["bien"].nombre)[:12]:
        print(f"  {c['bien'].nombre:<40} x {c['recurso'].nombre[:34]:<34} -> {c['motivo']}")
    if len(destacados) > 12:
        print(f"  ... y {len(destacados) - 12} más en el reporte")
    print("\nWikidata: " + ", ".join(f"{sum(1 for f in filas_wd if f[4] == d)} {d}" for d in ("enlazar", "revisar", "rechazar")))
    for f in filas_wd:
        if f[4] != "enlazar":
            print(f"  {f[0]:<40} {f[1]:<11} -> {f[5][:78]}")
    print(f"Ejecutado el {datetime.now():%Y-%m-%d %H:%M}")


if __name__ == "__main__":
    main()
