"""Genera rdf/patrimonio_arequipa.ttl a partir de la ontología OWL (RDF/XML) de Protégé.

Uso:  python python/owl_a_turtle.py
"""
from datetime import date
from pathlib import Path

from rdflib import Graph
from rdflib.compare import isomorphic

RAIZ = Path(__file__).resolve().parents[1]
ORIGEN = RAIZ / "ontologia" / "patrimonio_arequipa.owl"
DESTINO = RAIZ / "rdf" / "patrimonio_arequipa.ttl"

PREFIJOS = {
    "pa": "https://ejemplo.org/patrimonio-arequipa#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "wd": "http://www.wikidata.org/entity/",
    "schema": "https://schema.org/",
    "crm": "http://www.cidoc-crm.org/cidoc-crm/",
    "aat": "http://vocab.getty.edu/aat/",
}


def main() -> None:
    g = Graph()
    g.parse(ORIGEN, format="xml")
    for p, ns in PREFIJOS.items():
        g.bind(p, ns, override=True, replace=True)

    cuerpo = g.serialize(format="turtle")
    encabezado = (
        "# Ontología de Patrimonio Cultural, Arquitectura y Rutas Históricas de Arequipa (v1.0)\n"
        "# Representación RDF en Turtle generada desde ontologia/patrimonio_arequipa.owl\n"
        f"# con RDFLib el {date.today().isoformat()}. Contiene el esquema (clases y propiedades)\n"
        "# y los individuos con sus características y relaciones.\n\n"
    )
    DESTINO.write_text(encabezado + cuerpo, encoding="utf-8")

    comprobacion = Graph().parse(DESTINO, format="turtle")
    print(f"Triples en el OWL: {len(g)}")
    print(f"Triples en el Turtle: {len(comprobacion)}")
    print(f"Grafos isomorfos: {isomorphic(g, comprobacion)}")
    print(f"Archivo: {DESTINO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
