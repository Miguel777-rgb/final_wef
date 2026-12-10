"""Aplicación web del proyecto «Patrimonio Cultural, Arquitectura y Rutas Históricas de Arequipa».

Ejecutar desde la raíz del repositorio:  python app/app.py   (abre http://127.0.0.1:5000)
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from flask import Flask, Response, abort, render_template, request, url_for
from markupsafe import Markup, escape
from rdflib import BNode, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

sys.path.insert(0, str(Path(__file__).resolve().parent))
import externo  # noqa: E402
import grafo as G  # noqa: E402
from grafo import MCT, PA  # noqa: E402

app = Flask(__name__)
CONSULTAS = G.RAIZ / "consultas"
CACHE_CONSULTAS = G.RAIZ / "datos" / "cache_externo" / "consultas"


# ---------------------------------------------------------------- utilidades de presentación

def es_propio(u) -> bool:
    return isinstance(u, URIRef) and str(u).startswith(str(PA))


def local(u) -> str:
    return str(u)[len(str(PA)):]


def enlace(u) -> Markup:
    """Enlace HTML a un recurso: ficha interna si es propio, página externa si no."""
    if isinstance(u, Literal):
        return escape(str(u))
    if isinstance(u, BNode) or u is None:
        return Markup("—") if u is None else escape("[nodo en blanco]")
    if es_propio(u):
        if (u, RDF.type, OWL.NamedIndividual) in G.ONT:
            return Markup(f'<a href="{url_for("ficha", nombre=local(u))}">{escape(G.etiqueta(u))}</a>')
        return Markup(f'<span title="{escape(G.corto(u))}">{escape(G.etiqueta(u))}</span>')
    s = str(u)
    codigo = s[len(str(G.MCTR)):] if s.startswith(str(G.MCTR)) else ""
    if codigo.isdigit():  # solo códigos numéricos de ficha; cualquier otra URI se muestra como texto
        return Markup(f'<a href="https://consultasenlinea.mincetur.gob.pe/fichaInventario/index.aspx?cod_Ficha={codigo}" '
                      f'target="_blank" rel="noopener">{escape(G.corto(u))}</a>')
    if codigo:
        return escape(G.corto(u))
    if s.startswith("http"):
        destino = s.replace("http://www.wikidata.org/entity/", "https://www.wikidata.org/wiki/")
        return Markup(f'<a href="{escape(destino)}" target="_blank" rel="noopener">{escape(G.corto(u))}</a>')
    return escape(G.corto(u))


app.jinja_env.globals.update(enlace=enlace, etiqueta=G.etiqueta, corto=G.corto, local=local, es_propio=es_propio)


def opciones(clase) -> list:
    """Individuos (o subclases) de una clase, ordenados por etiqueta, para las listas desplegables."""
    return sorted(((local(s), G.etiqueta(s)) for s in set(G.ONT.subjects(RDF.type, clase)) if es_propio(s)),
                  key=lambda x: x[1])


def subclases(raiz) -> list:
    res = []
    for c in set(G.ONT.transitive_subjects(RDFS.subClassOf, raiz)):
        if isinstance(c, URIRef):
            res.append((local(c), G.etiqueta(c)))
    return sorted(res, key=lambda x: x[1])


CLASES_DEFINIDAS = [c for c in G.ONT.subjects(OWL.equivalentClass, None) if es_propio(c)]


def coordenadas(u):
    la, lo = G.ONT.value(u, PA.latitud), G.ONT.value(u, PA.longitud)
    return (float(la), float(lo)) if la is not None and lo is not None else None


def grupo_visual(u) -> str:
    """Categoría para el color del marcador en el mapa."""
    tipos = {local(t) for t in G.tipos(u)}
    for t in list(tipos):
        tipos |= {local(s) for s in G.ONT.transitive_objects(PA[t], RDFS.subClassOf) if es_propio(s)}
    if "EdificioReligioso" in tipos:
        return "religioso"
    if tipos & {"Casona", "Molino", "Puente"}:
        return "civil"
    if "SitioDeInteres" in tipos:
        return "sitio"
    return "otro"


def bienes_con_coordenadas() -> list:
    puntos = []
    for s in set(G.ONT.subjects(PA.latitud, None)):
        c = coordenadas(s)
        if c and es_propio(s):
            puntos.append({"id": local(s), "nombre": G.etiqueta(s), "lat": c[0], "lon": c[1],
                           "grupo": grupo_visual(s), "tipo": ", ".join(G.etiqueta(t) for t in G.tipos(s)),
                           "url": url_for("ficha", nombre=local(s))})
    return sorted(puntos, key=lambda p: p["nombre"])


def similitud(a: str, b: str) -> float:
    def norm(x: str) -> str:  # sin tildes ni eñes, para que «Compañía» y «Compania» coincidan
        x = unicodedata.normalize("NFKD", x.lower()).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9 ]", "", x)
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


# ---------------------------------------------------------------- inicio

@app.route("/")
def inicio():
    return render_template("inicio.html", r=G.resumen(), puntos=bienes_con_coordenadas())


# ---------------------------------------------------------------- explorador de bienes

FILTROS = [  # (parámetro, etiqueta, patrón SPARQL, función de opciones)
    ("tipo", "Tipo de bien", "?b a/rdfs:subClassOf* {v} .", lambda: subclases(PA.BienPatrimonial) + [(local(c), G.etiqueta(c) + " (clase definida)") for c in CLASES_DEFINIDAS if "Ruta" not in local(c)]),
    ("estilo", "Estilo", "?b :tieneEstilo {v} .", lambda: opciones(PA.EstiloArquitectonico)),
    ("material", "Material", "?b :construidoCon {v} .", lambda: opciones(PA.Material)),
    ("periodo", "Periodo", "?b :perteneceAPeriodo {v} .", lambda: opciones(PA.PeriodoHistorico)),
    ("lugar", "Ubicado en", "?b :ubicadoEn+ {v} .", lambda: sorted(set(opciones(PA.Distrito) + opciones(PA.ZonaPatrimonial) + opciones(PA.Ciudad)), key=lambda x: x[1])),
    ("ruta", "En la ruta", "{v} :tieneParada/:visitaA ?b .", lambda: sorted(set(opciones(PA.RutaPropuestaProyecto) + opciones(PA.RutaPromocionada)), key=lambda x: x[1])),
]


@app.route("/bienes")
def bienes():
    inferencias = request.args.get("inferencias") == "1"
    patrones, elegidos, listas = [], {}, {}
    for clave, nombre, patron, fn in FILTROS:
        listas[clave] = fn()
        v = request.args.get(clave, "")
        if v and v in {o[0] for o in listas[clave]}:  # solo valores de la lista: no se inyecta texto libre
            patrones.append("  " + patron.format(v=f":{v}"))  # v es un nombre local de la lista
            elegidos[clave] = v
    texto = request.args.get("texto", "").strip()[:60]
    if texto:
        patrones.append(f"  FILTER (CONTAINS(LCASE(STR(?nombre)), LCASE({Literal(texto).n3()})))")
    consulta = ("SELECT DISTINCT ?b ?nombre ?anio\nWHERE {\n"
                "  ?b a/rdfs:subClassOf* :BienPatrimonial ;\n     rdfs:label ?nombre .\n"
                "  FILTER (STRSTARTS(STR(?b), STR(:)))\n"
                + ("\n".join(patrones) + "\n" if patrones else "")
                + "  OPTIONAL { ?b :anioReferencia ?anio }\n}\nORDER BY ?nombre")
    res = G.ejecutar(consulta, inferencias=inferencias)
    filas = []
    for b, nombre, anio in res.filas:
        filas.append({"b": b, "nombre": nombre, "anio": anio, "tipos": G.tipos(b),
                      "estilo": list(G.ONT.objects(b, PA.tieneEstilo)), "material": list(G.ONT.objects(b, PA.construidoCon)),
                      "lugar": list(G.ONT.objects(b, PA.ubicadoEn))})
    aviso = ""
    if elegidos.get("tipo") and PA[elegidos["tipo"]] in CLASES_DEFINIDAS and not inferencias:
        aviso = ("Es una clase definida (owl:equivalentClass): ningún bien la tiene afirmada. "
                 "Active «Incluir inferencias de HermiT» para ver los bienes que el razonador clasificó en ella.")
    return render_template("bienes.html", filtros=FILTROS, listas=listas, elegidos=elegidos, texto=texto,
                           inferencias=inferencias, consulta=consulta, res=res, filas=filas, aviso=aviso)


# ---------------------------------------------------------------- ficha de un bien o recurso

def ficha_mincetur(r) -> dict:
    g = G.DS.graph(URIRef("urn:grafo:mincetur"))
    d = {local_mct: g.value(r, MCT[local_mct]) for local_mct in
         ("codigo", "nombre", "categoria", "tipo", "subtipo", "distrito", "latitud", "longitud")}
    d["uri"] = r
    return d


def evidencia_enlace(s, o) -> str:
    """rdfs:comment de la anotación de axioma (owl:Axiom) que justifica un owl:sameAs."""
    g = G.DS.graph(URIRef("urn:grafo:enlaces"))
    for ax in g.subjects(OWL.annotatedSource, s):
        if (ax, OWL.annotatedProperty, OWL.sameAs) in g and (ax, OWL.annotatedTarget, o) in g:
            return str(g.value(ax, RDFS.comment) or "")
    return ""


@app.route("/bien/<nombre>")
def ficha(nombre):
    u = PA[nombre]
    if (u, RDF.type, OWL.NamedIndividual) not in G.ONT:
        abort(404)
    afirmados, relaciones = [], []
    omitir = {RDF.type, RDFS.label, RDFS.comment, OWL.sameAs, SKOS.exactMatch, SKOS.closeMatch,
              SKOS.relatedMatch, RDFS.seeAlso, PA.latitud, PA.longitud}
    for p, o in sorted(G.ONT.predicate_objects(u), key=lambda x: (G.etiqueta(x[0]), str(x[1]))):
        if p in omitir:
            continue
        (relaciones if isinstance(o, URIRef) else afirmados).append((p, o))
    tipos_afirmados = G.tipos(u)
    tipos_inferidos = [c for c in G.INF.objects(u, RDF.type) if es_propio(c) and c not in tipos_afirmados]
    externos_inferidos = [c for c in G.INF.objects(u, RDF.type) if not es_propio(c) and c != OWL.NamedIndividual]
    rel_inferidas = sorted(((p, o) for p, o in G.INF.predicate_objects(u) if p not in (RDF.type, OWL.sameAs)),
                           key=lambda x: (G.etiqueta(x[0]), G.etiqueta(x[1])))
    rutas = []
    for parada in G.ONT.subjects(PA.visitaA, u):
        for ruta in G.ONT.objects(parada, PA.paradaDe):
            rutas.append((ruta, G.ONT.value(parada, PA.ordenParada)))
    enlaces = G.DS.graph(URIRef("urn:grafo:enlaces"))
    mincetur = [dict(ficha_mincetur(o), evidencia=evidencia_enlace(u, o))
                for o in enlaces.objects(u, OWL.sameAs) if str(o).startswith(str(G.MCTR))]
    wd_sameas = [(o, evidencia_enlace(u, o)) for o in enlaces.objects(u, OWL.sameAs) if str(o).startswith(str(G.WD))]
    correspondencias = [(p, o) for p in (SKOS.exactMatch, SKOS.closeMatch, SKOS.relatedMatch) for o in G.ONT.objects(u, p)]

    qid = G.ONT.value(u, PA.qidWikidata)
    wd, wp = None, None
    if qid:
        forzar = request.args.get("actualizar") == "1"  # botón «Actualizar desde Wikidata y Wikipedia»
        resp = externo.fichas_wikidata([str(qid)], forzar)
        wd = {"resp": resp, "d": (resp.datos or {}).get(str(qid))}
        if wd["d"] and wd["d"]["articulo"]:
            wp = externo.resumen_wikipedia(wd["d"]["articulo"], forzar)

    local_c = coordenadas(u)
    comparacion = []
    if wd and wd["d"]:
        d = wd["d"]
        wd_c = (d["lat"], d["lon"]) if d["lat"] is not None else None
        dist = externo.distancia_m(local_c, wd_c)
        comparacion.append(("Nombre", G.etiqueta(u), d["etiqueta"], f"similitud {similitud(G.etiqueta(u), d['etiqueta']):.2f}"))
        comparacion.append(("Coordenadas", f"{local_c[0]:.5f}, {local_c[1]:.5f}" if local_c else "—",
                            f"{wd_c[0]:.5f}, {wd_c[1]:.5f}" if wd_c else "—",
                            f"{dist:.0f} m de diferencia" if dist is not None else "no comparable"))
        anio_local = G.ONT.value(u, PA.anioReferencia)
        comparacion.append(("Año de referencia", str(anio_local) if anio_local else "—", str(d["anio"]) if d["anio"] else "—",
                            "Wikidata no registra fecha: el proyecto la aporta" if anio_local and not d["anio"]
                            else ("coincide" if anio_local and d["anio"] and int(anio_local) == d["anio"] else
                                  ("difieren" if anio_local and d["anio"] else "sin dato en ambas"))))
        decl_local = [G.etiqueta(x) for x in G.ONT.objects(u, PA.tieneDeclaratoria)]
        comparacion.append(("Declaratorias", "; ".join(decl_local) or "—", "; ".join(d["declaratorias"]) or "—", ""))
        estilos_local = [G.etiqueta(x) for x in G.ONT.objects(u, PA.tieneEstilo)]
        comparacion.append(("Estilo", "; ".join(estilos_local) or "—", "; ".join(d["estilos"]) or "—",
                            "Wikidata no registra estilo" if estilos_local and not d["estilos"] else ""))
    puntos = []
    if local_c:
        puntos.append({"nombre": "Proyecto (Turtle)", "lat": local_c[0], "lon": local_c[1], "grupo": "religioso", "radio": 13})
    if wd and wd["d"] and wd["d"]["lat"] is not None:
        puntos.append({"nombre": "Wikidata (P625)", "lat": wd["d"]["lat"], "lon": wd["d"]["lon"], "grupo": "wikidata", "radio": 8})
    for m in mincetur:
        if m["latitud"] is not None:
            puntos.append({"nombre": f"MINCETUR ficha {m['codigo']}", "lat": float(m["latitud"]), "lon": float(m["longitud"]), "grupo": "mincetur"})
    contiene = sorted(G.INF.objects(u, PA.contiene), key=G.etiqueta)
    return render_template("ficha.html", u=u, nombre=nombre, comentario=G.ONT.value(u, RDFS.comment),
                           tipos_afirmados=tipos_afirmados, tipos_inferidos=tipos_inferidos,
                           externos_inferidos=externos_inferidos, afirmados=afirmados, relaciones=relaciones,
                           rel_inferidas=rel_inferidas, rutas=sorted(rutas, key=lambda x: G.etiqueta(x[0])),
                           mincetur=mincetur, wd_sameas=wd_sameas, correspondencias=correspondencias,
                           qid=qid, wd=wd, wp=wp, miniatura=externo.miniatura(wd["d"]["imagen"]) if wd and wd["d"] else "",
                           comparacion=comparacion, puntos=puntos, coords=local_c, contiene=contiene,
                           turtle=turtle_de(u))


def turtle_de(u) -> str:
    """Triples afirmados del recurso en Turtle (lo que el informe llama «la ficha en RDF»)."""
    from rdflib import Graph
    g = Graph()
    for p_, ns in G.PREFIJOS.items():
        if p_:
            g.bind(p_, ns)
    for t in G.ONT.triples((u, None, None)):
        g.add(t)
    return g.serialize(format="turtle").split("\n\n", 1)[-1].strip()


# ---------------------------------------------------------------- rutas

def paradas(ruta) -> list:
    res = []
    for p in G.ONT.objects(ruta, PA.tieneParada):
        destino = G.ONT.value(p, PA.visitaA)
        res.append({"orden": int(G.ONT.value(p, PA.ordenParada)), "destino": destino, "coords": coordenadas(destino),
                    "tipos": G.tipos(destino), "estilo": list(G.ONT.objects(destino, PA.tieneEstilo)),
                    "material": list(G.ONT.objects(destino, PA.construidoCon))})
    res.sort(key=lambda x: x["orden"])
    tramo_total = 0.0
    for a, b in zip(res, res[1:]):
        d = externo.distancia_m(a["coords"], b["coords"])
        b["tramo"] = d
        tramo_total += d or 0
    return res, tramo_total


@app.route("/rutas")
def rutas():
    lista = []
    for r in set(G.ONT.subjects(RDF.type, PA.RutaPropuestaProyecto)) | set(G.ONT.subjects(RDF.type, PA.RutaPromocionada)):
        ps, total = paradas(r)
        lista.append({"r": r, "paradas": ps, "total": total, "tipo": G.tipos(r),
                      "inferidas": [c for c in G.INF.objects(r, RDF.type) if es_propio(c) and c not in G.tipos(r)],
                      "comentario": G.ONT.value(r, RDFS.comment), "km": G.ONT.value(r, PA.longitudKm)})
    lista.sort(key=lambda x: G.etiqueta(x["r"]))
    return render_template("rutas.html", rutas=lista)


@app.route("/ruta/<nombre>")
def ruta(nombre):
    r = PA[nombre]
    if (r, PA.tieneParada, None) not in G.ONT:
        abort(404)
    ps, total = paradas(r)
    puntos = [{"nombre": f"{p['orden']}. {G.etiqueta(p['destino'])}", "lat": p["coords"][0], "lon": p["coords"][1],
               "grupo": grupo_visual(p["destino"]), "url": url_for("ficha", nombre=local(p["destino"]))}
              for p in ps if p["coords"]]
    return render_template("ruta.html", r=r, paradas=ps, total=total, puntos=puntos,
                           inferidas=[c for c in G.INF.objects(r, RDF.type) if es_propio(c) and c not in G.tipos(r)],
                           comentario=G.ONT.value(r, RDFS.comment))


# ---------------------------------------------------------------- consultas SPARQL

def leer_consultas() -> list:
    lista = []
    for f in sorted(CONSULTAS.glob("*.rq")):
        texto = f.read_text(encoding="utf-8")
        meta = dict(re.findall(r"^#\s*(\w+):\s*(.+)$", texto, re.M))
        lista.append({"archivo": f.stem, "texto": texto, **meta})
    return lista


def resultado_serializable(res) -> dict:
    return {"tipo": res.tipo, "columnas": res.columnas, "booleano": res.booleano, "turtle": res.turtle,
            "milisegundos": res.milisegundos,
            "filas": [[None if x is None else (str(x) if isinstance(x, Literal) else {"uri": str(x)}) for x in f] for f in res.filas]}


@app.route("/consultas")
def consultas():
    return render_template("consultas.html", consultas=leer_consultas())


@app.route("/consultas/<archivo>")
def consulta(archivo):
    q = next((c for c in leer_consultas() if c["archivo"] == archivo), None)
    if not q:
        abort(404)
    res = G.ejecutar(q["texto"], inferencias=q.get("requiere") == "inferencias")
    respaldo = None
    cache = CACHE_CONSULTAS / f"{archivo}.json"
    if q.get("fuente"):  # consulta federada: se guarda la última ejecución correcta como respaldo
        if res.error:
            try:
                respaldo = json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                respaldo = None
        else:
            externo.escribir_json(cache, {"fecha": time.strftime("%Y-%m-%d %H:%M"), **resultado_serializable(res)})
    return render_template("consulta.html", q=q, res=res, respaldo=respaldo)


@app.route("/consultas/<archivo>.ttl")
def consulta_turtle(archivo):
    q = next((c for c in leer_consultas() if c["archivo"] == archivo), None)
    if not q:
        abort(404)
    res = G.ejecutar(q["texto"], inferencias=q.get("requiere") == "inferencias")
    if not res.turtle:
        abort(404)
    return Response(res.turtle, mimetype="text/turtle", headers={"Content-Disposition": f"attachment; filename={archivo}.ttl"})


EJEMPLO = """# Escriba una consulta SELECT, ASK o CONSTRUCT. Los prefijos pa:, mct:, wd:, owl:, rdfs:... ya están declarados.
SELECT ?bien ?estilo
WHERE {
  ?b a/rdfs:subClassOf* :EdificioReligioso ;
     rdfs:label ?bien .
  OPTIONAL { ?b :tieneEstilo/rdfs:label ?estilo }
}
ORDER BY ?bien"""


@app.route("/sparql", methods=["GET", "POST"])
def sparql():
    texto = request.form.get("consulta", EJEMPLO) if request.method == "POST" else request.args.get("consulta", EJEMPLO)
    inferencias = (request.form if request.method == "POST" else request.args).get("inferencias") == "1"
    res = G.ejecutar(texto[:8000], inferencias=inferencias, limite=500) if request.method == "POST" or "consulta" in request.args else None
    return render_template("sparql.html", texto=texto, res=res, inferencias=inferencias)


# ---------------------------------------------------------------- integración con fuentes externas

def reporte_mincetur() -> list:
    ruta = G.RAIZ / "enlaces" / "reporte_enlaces.csv"
    with ruta.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=";"))


@app.route("/integracion")
def integracion():
    propios = {}
    for b, q in G.ONT.subject_objects(PA.qidWikidata):
        propios[str(q)] = b
    vinculos = {}  # QID -> (bien, tipo de correspondencia)
    for p, nombre in ((SKOS.exactMatch, "exactMatch"), (SKOS.closeMatch, "closeMatch"), (SKOS.relatedMatch, "relatedMatch")):
        for b, o in G.ONT.subject_objects(p):
            if str(o).startswith(str(G.WD)):
                vinculos.setdefault(str(o).rsplit("/", 1)[1], (b, nombre))
    enl = G.DS.graph(URIRef("urn:grafo:enlaces"))
    sameas = {str(o).rsplit("/", 1)[1] for o in enl.objects(None, OWL.sameAs) if str(o).startswith(str(G.WD))}

    bienes_qid = sorted((b for b in propios.values() if (b, RDF.type, OWL.NamedIndividual) in G.ONT and coordenadas(b)),
                        key=G.etiqueta)
    forzar = request.args.get("actualizar") == "1"
    resp = externo.fichas_wikidata([str(G.ONT.value(b, PA.qidWikidata)) for b in bienes_qid], forzar)
    filas, totales = [], {"coinciden": 0, "aporta_anio": 0, "sin_imagen": 0, "lejanos": 0, "mct": []}
    for b in bienes_qid:
        q = str(G.ONT.value(b, PA.qidWikidata))
        d = (resp.datos or {}).get(q)
        if not d:
            continue
        dist = externo.distancia_m(coordenadas(b), (d["lat"], d["lon"]) if d["lat"] is not None else None)
        anio = G.ONT.value(b, PA.anioReferencia)
        # MINCETUR es una medición independiente: las coordenadas del proyecto se curaron desde Wikidata (P625).
        dist_mct = None
        for r in enl.objects(b, OWL.sameAs):
            m = ficha_mincetur(r) if str(r).startswith(str(G.MCTR)) else None
            if m and m["latitud"] is not None:
                dist_mct = externo.distancia_m(coordenadas(b), (float(m["latitud"]), float(m["longitud"])))
                totales["mct"].append(dist_mct)
        f = {"b": b, "qid": q, "wd": d, "dist": dist, "dist_mct": dist_mct, "sim": similitud(G.etiqueta(b), d["etiqueta"]), "anio": anio,
             "relacion": "owl:sameAs" if q in sameas else "skos:" + vinculos.get(q, (None, "—"))[1]}
        filas.append(f)
        totales["coinciden"] += dist is not None and dist <= 150
        totales["lejanos"] += dist is not None and dist > 150
        totales["aporta_anio"] += bool(anio) and not d["anio"]
        totales["sin_imagen"] += not d["imagen"]

    totales["mct_mediana"] = statistics.median(totales["mct"]) if totales["mct"] else None
    descubrimiento = externo.patrimonio_wikidata_arequipa(forzar)
    en_kb, candidatos = [], []
    for item in descubrimiento.datos or []:
        b = propios.get(item["qid"]) or vinculos.get(item["qid"], (None,))[0]
        (en_kb if b else candidatos).append({**item, "b": b})
    # Los bienes ya modelados se dibujan al final para que queden encima de los candidatos.
    puntos = ([{"nombre": i["etiqueta"], "lat": i["lat"], "lon": i["lon"], "grupo": "wikidata",
                "url": f"https://www.wikidata.org/wiki/{i['qid']}"} for i in candidatos if i["lat"] is not None]
              + [{"nombre": G.etiqueta(i["b"]), "lat": i["lat"], "lon": i["lon"], "grupo": "religioso",
                  "url": url_for("ficha", nombre=local(i["b"]))} for i in en_kb if i["lat"] is not None])
    rep = reporte_mincetur()
    return render_template("integracion.html", filas=filas, totales=totales, resp=resp, descubrimiento=descubrimiento,
                           en_kb=en_kb, candidatos=candidatos, puntos=puntos, reporte=rep,
                           candidatos_mapa=sum(1 for i in candidatos if i["lat"] is not None),
                           aceptados=[r for r in rep if r.get("decision", "").startswith("enlazar")])


# ---------------------------------------------------------------- ontología

def expresion(n) -> str:
    """Escribe una expresión de clase OWL en sintaxis Manchester (subconjunto usado por la ontología)."""
    g = G.ONT
    if isinstance(n, URIRef):
        return G.etiqueta(n) if es_propio(n) else G.corto(n)
    if (n, OWL.intersectionOf, None) in g:
        return " and ".join(expresion(x) for x in g.items(g.value(n, OWL.intersectionOf)))
    if (n, OWL.unionOf, None) in g:
        return "(" + " or ".join(expresion(x) for x in g.items(g.value(n, OWL.unionOf))) + ")"
    if (n, OWL.oneOf, None) in g:
        return "{" + ", ".join(G.etiqueta(x) for x in g.items(g.value(n, OWL.oneOf))) + "}"
    prop = g.value(n, OWL.onProperty)
    if prop is not None:
        p = G.etiqueta(prop)
        for pred, palabra in ((OWL.someValuesFrom, "some"), (OWL.allValuesFrom, "only")):
            v = g.value(n, pred)
            if v is not None:
                return f"({p} {palabra} {expresion(v)})"
        v = g.value(n, OWL.hasValue)
        if v is not None:
            return f"({p} value {G.etiqueta(v)})"
        for pred, palabra in ((OWL.minQualifiedCardinality, "min"), (OWL.maxQualifiedCardinality, "max"),
                              (OWL.qualifiedCardinality, "exactly"), (OWL.minCardinality, "min"),
                              (OWL.maxCardinality, "max"), (OWL.cardinality, "exactly")):
            v = g.value(n, pred)
            if v is not None:
                clase = g.value(n, OWL.onClass)
                return f"({p} {palabra} {v}{' ' + expresion(clase) if clase is not None else ''})"
    return "[expresión]"


def arbol(c) -> dict:
    hijos = sorted((s for s in G.ONT.subjects(RDFS.subClassOf, c) if isinstance(s, URIRef)), key=G.etiqueta)
    afirmados = {s for s in G.ONT.subjects(RDF.type, c) if es_propio(s)}
    inferidos = {s for s in G.INF.subjects(RDF.type, c) if es_propio(s)} - afirmados
    return {"c": c, "afirmados": len(afirmados), "inferidos": len(inferidos), "hijos": [arbol(h) for h in hijos],
            "definicion": [expresion(e) for e in G.ONT.objects(c, OWL.equivalentClass)],
            "restricciones": [expresion(e) for e in G.ONT.objects(c, RDFS.subClassOf) if isinstance(e, BNode)],
            "comentario": G.ONT.value(c, RDFS.comment)}


@app.route("/ontologia")
def ontologia():
    clases = [c for c in G.ONT.subjects(RDF.type, OWL.Class) if es_propio(c)]
    raices = sorted((c for c in clases if not [o for o in G.ONT.objects(c, RDFS.subClassOf) if es_propio(o)]), key=G.etiqueta)
    props = []
    for tipo, nombre in ((OWL.ObjectProperty, "objeto"), (OWL.DatatypeProperty, "datos")):
        for p in sorted(set(G.ONT.subjects(RDF.type, tipo)), key=G.etiqueta):
            car = [G.corto(t).split(":")[1].replace("Property", "") for t in G.ONT.objects(p, RDF.type) if t not in (tipo,)]
            inversa = G.ONT.value(p, OWL.inverseOf) or next(iter(G.ONT.subjects(OWL.inverseOf, p)), None)
            props.append({"p": p, "tipo": nombre, "dominio": [expresion(d) for d in G.ONT.objects(p, RDFS.domain)],
                          "rango": [expresion(r) if isinstance(r, BNode) or es_propio(r) else G.corto(r)
                                    for r in G.ONT.objects(p, RDFS.range)],
                          "caracteristicas": car, "inversa": inversa, "comentario": G.ONT.value(p, RDFS.comment)})
    ali = G.DS.graph(URIRef("urn:grafo:alineacion"))
    alineacion = []
    for pred in (OWL.equivalentClass, OWL.equivalentProperty, RDFS.subClassOf, RDFS.subPropertyOf,
                 SKOS.exactMatch, SKOS.closeMatch, SKOS.relatedMatch):
        for s, o in ali.subject_objects(pred):
            if isinstance(s, URIRef) and isinstance(o, URIRef):
                coment = ""
                for ax in ali.subjects(OWL.annotatedSource, s):
                    if (ax, OWL.annotatedTarget, o) in ali:
                        coment = str(ali.value(ax, RDFS.comment) or "")
                alineacion.append({"s": s, "pred": G.corto(pred), "o": o, "comentario": coment})
    no_aplica = [str(c) for c in ali.objects(URIRef("https://ejemplo.org/patrimonio-arequipa/alineacion"), RDFS.comment)]
    return render_template("ontologia.html", arboles=[arbol(r) for r in raices], props=props, alineacion=alineacion,
                           notas_alineacion=no_aplica, r=G.resumen())


@app.errorhandler(404)
def no_encontrado(e):
    return render_template("base.html", contenido_404=True), 404


if __name__ == "__main__":
    print(f"Grafo cargado: {len(G.DS_INF)} triples. Abra http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
