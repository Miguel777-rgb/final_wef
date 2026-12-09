"""Prueba del grafo RDF del proyecto con Python y RDFLib.

Demuestra que el archivo Turtle se puede cargar, recorrer, consultar con SPARQL y
manipular. Uso:  python python/prueba_rdflib.py [--parte 1|2]
(la opción --parte divide la salida en dos tramos para mostrarla en pantalla).
"""
import argparse
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF, RDFS, XSD

RAIZ = Path(__file__).resolve().parents[1]
TTL = RAIZ / "rdf" / "patrimonio_arequipa.ttl"
OWL_FILE = RAIZ / "ontologia" / "patrimonio_arequipa.owl"
PA = Namespace("https://ejemplo.org/patrimonio-arequipa#")
NS = {"pa": PA, "rdfs": RDFS, "owl": OWL}


def titulo(texto: str) -> None:
    print(f"\n=== {texto} " + "=" * max(0, 66 - len(texto)))


def etiqueta(g: Graph, recurso) -> str:
    return str(g.value(recurso, RDFS.label) or recurso.split("#")[-1])


def cargar() -> Graph:
    titulo("1. Carga del archivo Turtle")
    g = Graph()
    g.parse(TTL, format="turtle")
    g.bind("wdpagina", "https://www.wikidata.org/wiki/")
    print(f"Archivo: {TTL.relative_to(RAIZ)}  |  triples: {len(g)}")
    clases = {s for s in g.subjects(RDF.type, OWL.Class) if isinstance(s, URIRef)}
    print(f"Clases: {len(clases)}  |  propiedades de objeto: {len(set(g.subjects(RDF.type, OWL.ObjectProperty)))}"
          f"  |  de datos: {len(set(g.subjects(RDF.type, OWL.DatatypeProperty)))}"
          f"  |  individuos: {len(set(g.subjects(RDF.type, OWL.NamedIndividual)))}")
    owl = Graph().parse(OWL_FILE, format="xml")
    print(f"¿El Turtle representa el mismo grafo que el OWL de Protégé? {isomorphic(g, owl)}")
    return g


def recorrer(g: Graph) -> None:
    titulo("2. Recorrido de triples")
    for clase in (PA.InmuebleHistorico, PA.Iglesia, PA.Casona, PA.RutaHistorica, PA.Persona):
        subclases = set(g.transitive_subjects(RDFS.subClassOf, clase))  # incluye la propia clase
        miembros = sorted({etiqueta(g, s) for c in subclases for s in g.subjects(RDF.type, c)})
        texto = ", ".join(miembros)
        print(f"{clase.split('#')[1]:<18} {len(miembros):>2}  {texto if len(texto) <= 60 else texto[:59] + '…'}")
    print("Triples con sujeto pa:IglesiaCayma:")
    for p, o in sorted(g.predicate_objects(PA.IglesiaCayma), key=lambda x: str(x[0])):
        if isinstance(o, URIRef):
            valor = etiqueta(g, o) if o.startswith(str(PA)) else g.namespace_manager.qname(o)
        else:
            valor = str(o)
        print(f"   {g.namespace_manager.qname(p):<20} {valor[:52]}")


def recuperar(g: Graph) -> None:
    titulo("3. Recuperación de información de un recurso")
    c = PA.BasilicaCatedral
    print(f"{etiqueta(g, c)} ({g.value(c, PA.qidWikidata)}), año {g.value(c, PA.anioReferencia)}")
    print(f"  Materiales: {', '.join(sorted(etiqueta(g, m) for m in g.objects(c, PA.construidoCon)))}")
    print(f"  Eventos:    {', '.join(sorted(etiqueta(g, e) for e in g.objects(c, PA.afectadoPor)))}")
    print(f"  Fuentes:    {len(list(g.objects(c, PA.documentadoEn)))}; nota: {str(g.value(c, PA.notaFecha))[:44]}...")


CONSULTAS = {
    "Inmuebles de sillar con estilo y ubicación": """
        SELECT ?inmueble ?estilo ?ubicacion WHERE {
          ?b pa:construidoCon pa:Sillar ; rdfs:label ?inmueble ; pa:ubicadoEn/rdfs:label ?ubicacion .
          OPTIONAL { ?b pa:tieneEstilo/rdfs:label ?estilo }
        } ORDER BY ?ubicacion ?inmueble""",
    "Itinerario de la Ruta de los Templos Barrocos": """
        SELECT ?orden ?destino WHERE {
          pa:RutaTemplosBarrocos pa:tieneParada ?p .
          ?p pa:ordenParada ?orden ; pa:visitaA/rdfs:label ?destino .
        } ORDER BY ?orden""",
    "Bienes por periodo (agregación)": """
        SELECT ?periodo (COUNT(?b) AS ?bienes) WHERE {
          ?b pa:perteneceAPeriodo ?p . ?p rdfs:label ?periodo .
        } GROUP BY ?periodo ORDER BY DESC(?bienes)""",
}


def consultar(g: Graph) -> None:
    titulo("4. Consultas SPARQL ejecutadas desde Python")
    for nombre, q in CONSULTAS.items():
        filas = list(g.query(q, initNs=NS))
        print(f"-- {nombre}: {len(filas)} filas")
        for f in filas:
            print("   " + " | ".join("" if v is None else str(v) for v in f))
    q = "ASK { ?b pa:ubicadoEn+ pa:ProvinciaArequipa ; pa:construidoCon pa:Sillar }"
    print(f"-- ASK ¿hay inmuebles de sillar en la provincia (ruta ubicadoEn+)? {bool(g.query(q, initNs=NS).askAnswer)}")


def manipular(g: Graph) -> None:
    titulo("5. Manipulación del grafo")
    antes = len(g)
    nuevo = PA.IglesiaSantaMarta  # individuo de prueba que no existe en la ontología
    g.add((nuevo, RDF.type, OWL.NamedIndividual))
    g.add((nuevo, RDF.type, PA.Iglesia))
    g.add((nuevo, RDFS.label, Literal("Iglesia de Santa Marta", lang="es")))
    g.add((nuevo, PA.ubicadoEn, PA.CentroHistoricoArequipa))
    g.add((nuevo, PA.documentadoEn, PA.F_ICOMOS_1016))
    n_igl = len(set(g.subjects(RDF.type, PA.Iglesia)))
    print(f"Agregado {etiqueta(g, nuevo)}: {len(g) - antes} triples nuevos; iglesias ahora: {n_igl}")

    viejo = g.value(PA.RutaDelSillar, PA.longitudKm)
    g.set((PA.RutaDelSillar, PA.longitudKm, Literal("2.5", datatype=XSD.decimal)))
    print(f"Actualizada longitudKm de la Ruta del Sillar: {viejo} -> {g.value(PA.RutaDelSillar, PA.longitudKm)}")
    g.set((PA.RutaDelSillar, PA.longitudKm, viejo))

    sub = g.query("""CONSTRUCT { ?p pa:ordenParada ?o ; pa:visitaA ?d . ?d rdfs:label ?n }
                     WHERE { pa:RutaDelSillar pa:tieneParada ?p . ?p pa:ordenParada ?o ; pa:visitaA ?d .
                             ?d rdfs:label ?n }""", initNs=NS).graph
    print(f"CONSTRUCT de la Ruta del Sillar: subgrafo de {len(sub)} triples serializable en Turtle")

    g.remove((nuevo, None, None))
    print(f"Eliminado el individuo de prueba: triples {len(g)} (igual al inicio: {len(g) == antes})")


def validar(g: Graph) -> None:
    titulo("6. Comprobaciones de coherencia")
    sin_orden = g.query("""SELECT (COUNT(?p) AS ?n) WHERE { ?p a pa:ParadaRuta
                           FILTER NOT EXISTS { ?p pa:ordenParada ?o } }""", initNs=NS)
    print(f"Paradas sin orden: {next(iter(sin_orden))[0]}")
    huerfanos = [s for s in set(g.subjects(RDF.type, OWL.NamedIndividual))
                 if not any(o for o in g.objects(s, RDF.type) if o != OWL.NamedIndividual)]
    print(f"Individuos sin clase del dominio: {len(huerfanos)}")
    sin_fuente = g.query("""SELECT (COUNT(DISTINCT ?b) AS ?n) WHERE { ?b a ?c . ?c rdfs:subClassOf* pa:BienPatrimonial
                            FILTER NOT EXISTS { ?b pa:documentadoEn ?f } }""", initNs=NS)
    print(f"Bienes sin fuente documental: {next(iter(sin_fuente))[0]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Prueba del grafo RDF con RDFLib")
    ap.add_argument("--parte", type=int, choices=(1, 2), help="1: carga, recorrido y recuperación; 2: SPARQL, manipulación y coherencia")
    parte = ap.parse_args().parte
    if parte == 2:
        grafo = Graph().parse(TTL, format="turtle")
        print(f"Grafo cargado desde {TTL.relative_to(RAIZ)}: {len(grafo)} triples")
    else:
        grafo = cargar()
    if parte in (None, 1):
        recorrer(grafo)
        recuperar(grafo)
    if parte in (None, 2):
        consultar(grafo)
        manipular(grafo)
        validar(grafo)
    print("\nPrueba completada." if parte != 1 else "\nFin de la parte 1.")
