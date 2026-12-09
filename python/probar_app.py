"""Pruebas de la aplicación: las nueve consultas SPARQL, todas las páginas y los controles de seguridad.

Uso (desde la raíz del repositorio):  .venv\\Scripts\\python.exe python\\probar_app.py
Termina con código 1 si alguna prueba falla. La consulta federada q4 necesita Internet; sin red se
informa como omitida.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "app"))
import app as A  # noqa: E402
import grafo as G  # noqa: E402
from rdflib import RDF, URIRef  # noqa: E402
from rdflib.namespace import OWL  # noqa: E402

logging.getLogger("rdflib").setLevel(logging.ERROR)  # la prueba de URI fabricada genera un aviso esperado
fallos: list[str] = []


def comprobar(nombre: str, condicion: bool, detalle: str = "") -> None:
    print(f"  [{'ok' if condicion else 'FALLA'}] {nombre}{' · ' + detalle if detalle else ''}")
    if not condicion:
        fallos.append(nombre)


# Resultado esperado de cada consulta: número de filas, booleano del ASK o triples del CONSTRUCT.
ESPERADO = {"q1_inmuebles_sillar": 7, "q2_itinerario_rutas": 18, "q3_brechas_informacion": 13, "q4_federada_wikidata": 16,
            "q5_bienes_por_periodo": 3, "q6_correspondencias_mincetur": 16, "q7_ask_ruta_conventos": False,
            "q8_construct_schema": 129, "q9_clasificacion_inferida": 30}

print("1. Consultas SPARQL")
for archivo, esperado in ESPERADO.items():
    texto = (RAIZ / "consultas" / f"{archivo}.rq").read_text(encoding="utf-8")
    t0 = time.perf_counter()
    r = G.ejecutar(texto, inferencias="requiere: inferencias" in texto)
    ms = (time.perf_counter() - t0) * 1000
    if r.error and archivo == "q4_federada_wikidata":
        print(f"  [omitida] {archivo} · sin conexión con Wikidata ({r.error[:60]})")
        continue
    obtenido = r.booleano if r.booleano is not None else (r.filas[0][0] if r.turtle else len(r.filas))
    comprobar(archivo, not r.error and obtenido == esperado, f"esperado {esperado}, obtenido {obtenido}, {ms:.0f} ms{' · ' + r.error if r.error else ''}")

print("2. Páginas de la aplicación")
cliente = A.app.test_client()
individuos = sorted(A.local(s) for s in G.ONT.subjects(RDF.type, OWL.NamedIndividual) if A.es_propio(s))
rutas = sorted({A.local(s) for s in G.ONT.subjects(G.PA.tieneParada, None)})
urls = (["/", "/bienes", "/rutas", "/consultas", "/sparql", "/integracion", "/ontologia",
         "/bienes?tipo=InmuebleDeSillar&inferencias=1", "/bienes?estilo=BarrocoMestizo&lugar=CentroHistoricoArequipa&texto=igl",
         "/consultas/q8_construct_schema.ttl"]
        + [f"/consultas/{a}" for a in ESPERADO] + [f"/bien/{i}" for i in individuos] + [f"/ruta/{r}" for r in rutas])
errores = [(u, cliente.get(u).status_code) for u in urls]
errores = [(u, c) for u, c in errores if c != 200]
comprobar(f"{len(urls)} páginas responden 200", not errores, ", ".join(f"{u} → {c}" for u, c in errores[:5]))
comprobar("recurso inexistente responde 404", cliente.get("/bien/NoExiste").status_code == 404)


def filas_bienes(url: str) -> int:
    html = cliente.get(url).get_data(as_text=True)
    return int(html.split("<p><b>", 1)[1].split("</b>", 1)[0])


comprobar("clase definida sin inferencias: 0 bienes", filas_bienes("/bienes?tipo=InmuebleDeSillar") == 0)
comprobar("clase definida con inferencias: 7 bienes", filas_bienes("/bienes?tipo=InmuebleDeSillar&inferencias=1") == 7)

print("3. Seguridad")
comprobar("se rechaza una actualización (DELETE)", "Consulta no válida" in G.ejecutar("DELETE WHERE { ?s ?p ?o }").error)
comprobar("se rechaza INSERT escondido tras un IRI con #",
          bool(G.ejecutar("SELECT * WHERE { ?s <http://x#> ?o } INSERT DATA { <a> <b> <c> }").error))
comprobar("una palabra como «delete» dentro de un literal no bloquea la consulta",
          not G.ejecutar('SELECT ?x WHERE { BIND("delete this" AS ?x) }').error)
comprobar("SERVICE a otro endpoint se rechaza", "SERVICE solo admite" in G.ejecutar("SELECT * WHERE { SERVICE <http://localhost:9/> { ?s ?p ?o } }").error)
r = G.ejecutar("SELECT (COUNT(*) AS ?n) FROM <file:///C:/Windows/win.ini> WHERE { ?s ?p ?o }")
comprobar("FROM no lee archivos locales", not r.error and int(r.filas[0][0]) == 0)
comprobar("un error al evaluar (REGEX inválida) se informa sin excepción", bool(G.ejecutar('SELECT * WHERE { FILTER(REGEX("a", "(")) }').error))
html = cliente.get("/bienes?ruta=RutaConventos&texto=" + "x%22)%20%7D%20DELETE").get_data(as_text=True)
comprobar("texto con comillas y llaves en el filtro no rompe la consulta", 'class="error"' not in html)
html = cliente.post("/sparql", data={"consulta": 'SELECT ?r WHERE { BIND(IRI("https://ejemplo.org/mincetur/recurso/1\\"><script>alert(1)</script>") AS ?r) }'}).get_data(as_text=True)
comprobar("una URI fabricada no inyecta HTML", "<script>alert(1)</script>" not in html)

print(f"\n{'Todas las pruebas pasaron.' if not fallos else f'{len(fallos)} pruebas fallaron: ' + ', '.join(fallos)}")
sys.exit(1 if fallos else 0)
