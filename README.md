# Patrimonio Cultural, Arquitectura y Rutas Históricas de Arequipa

Proyecto final del curso **Web Semántica y Ontologías**, Universidad La Salle (Arequipa), 2026-2.
Este repositorio es exclusivo para el examen final. Integra y corrige los avances que están en
[Miguel777-rgb/Proyecto_WEFSEMANTICO](https://github.com/Miguel777-rgb/Proyecto_WEFSEMANTICO).

**Estudiantes:** Jhordan Steven Octavio Huamani Huamani · Jorge Luis Ortiz Castañeda · Miguel Angel Flores Leon
**Docente:** Josue Miguel Flores Parra

## Qué es

Un grafo de conocimiento sobre los bienes patrimoniales de Arequipa (templos, conventos, casonas,
puentes, molinos y canteras de sillar) y las rutas que los visitan, con una aplicación web que lo consulta:

- **Ontología OWL 2 DL** hecha en Protégé: 36 clases (5 definidas), 19 propiedades de objeto,
  15 de datos y 102 individuos, alineada con CIDOC CRM, FOAF, W3C Geo y Schema.org.
- **Datos RDF en Turtle**, validados con el razonador **HermiT**, que además materializa 703 triples inferidos.
- **Nueve consultas SPARQL** (SELECT, ASK, CONSTRUCT, agregación, federación y grafos con nombre).
- **Fuentes externas:** endpoint SPARQL de Wikidata, API REST de Wikipedia e Inventario de Recursos
  Turísticos de MINCETUR (datos abiertos convertidos a RDF), unidos con 39 enlaces `owl:sameAs` justificados.
- **Aplicación web Flask** con mapa, explorador de bienes, fichas integradas, rutas, editor SPARQL,
  comparación con fuentes externas y vista de la ontología.

## Cómo ejecutar la aplicación

Requiere Python 3.11 o superior y conexión a Internet para el mapa y los datos en vivo de Wikidata y
Wikipedia. Sin conexión, la aplicación usa la última respuesta guardada en `datos/cache_externo/`.

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app\app.py
```

Después abra <http://127.0.0.1:5000>. En Linux o macOS use `python3 -m venv .venv`,
`.venv/bin/pip install -r requirements.txt` y `.venv/bin/python app/app.py`.

| Página | Qué muestra |
|---|---|
| Inicio | Problema, arquitectura, cifras del grafo y mapa de los bienes |
| Bienes | Filtros por tipo, estilo, material, periodo, lugar y ruta; cada filtro genera la consulta SPARQL que se muestra. Con «Incluir inferencias» aparecen las clases definidas que asigna HermiT |
| Ficha de un bien | Datos afirmados, lo inferido por HermiT, rutas, enlaces `owl:sameAs` con su evidencia, datos de Wikidata y Wikipedia, comparación entre fuentes y mapa con la ubicación según cada fuente |
| Rutas | Itinerario ordenado de cada ruta sobre el mapa |
| Consultas SPARQL | Las nueve consultas de `consultas/` con su pregunta, código y resultado, y un editor libre |
| Integración externa | Comparación con Wikidata y MINCETUR, descubrimiento de bienes declarados que aún no están en el grafo y reporte de enlaces |
| Ontología | Jerarquía de clases con sus definiciones, propiedades y alineación con vocabularios externos |

Ninguna fuente requiere clave de API, así que el código no guarda credenciales.

## Estructura

```
app/          aplicación Flask (app.py), grafo y consultas (grafo.py), fuentes externas (externo.py)
ontologia/    ontología OWL editable en Protégé (versión 1.0)
rdf/          la ontología en Turtle e inferencias materializadas por HermiT
consultas/    nueve consultas SPARQL (.rq)
datos/        inventario de MINCETUR (CSV y RDF) y caché de las fuentes externas
enlaces/      alineación de esquemas, enlaces owl:sameAs, reporte de candidatos y catálogo para Protégé
python/       scripts con RDFLib: conversión a Turtle, prueba del grafo y generación de enlaces
validacion/   validación e inferencia con HermiT (OWL API)
docs/         informe final en PDF y capturas
```

## Consultas SPARQL

| Archivo | Pregunta |
|---|---|
| `q1_inmuebles_sillar.rq` | ¿Qué inmuebles están construidos con sillar, con qué estilo y dónde? |
| `q2_itinerario_rutas.rq` | ¿Qué paradas tiene cada ruta y en qué orden? |
| `q3_brechas_informacion.rq` | ¿Qué bienes no tienen año confirmado o tienen fechas en conflicto? |
| `q4_federada_wikidata.rq` | ¿Qué año y qué declaratoria registra Wikidata para cada inmueble? (`SERVICE`) |
| `q5_bienes_por_periodo.rq` | ¿Cuántos bienes hay por periodo histórico y cuántos son de sillar? |
| `q6_correspondencias_mincetur.rq` | ¿Qué bienes son la misma ficha del inventario MINCETUR y cuánto difieren? |
| `q7_ask_ruta_conventos.rq` | ¿Alguna parada de la Ruta de Conventos queda fuera del Centro Histórico? (`ASK`) |
| `q8_construct_schema.rq` | Exportación de los inmuebles con el vocabulario de Schema.org (`CONSTRUCT`) |
| `q9_clasificacion_inferida.rq` | ¿Qué bienes clasificó HermiT en las clases definidas? (`GRAPH`) |

## Otros scripts

```powershell
.venv\Scripts\python.exe python\owl_a_turtle.py      # regenera el Turtle desde el OWL y comprueba que son isomorfos
.venv\Scripts\python.exe python\prueba_rdflib.py     # carga, recorre, consulta y manipula el grafo con RDFLib
.venv\Scripts\python.exe python\generar_enlaces.py   # convierte MINCETUR a RDF y genera los enlaces owl:sameAs
validacion\validar_hermit.bat                        # perfil OWL 2 DL, consistencia y pruebas de alineación
validacion\materializar.bat                          # regenera rdf\inferencias_hermit.ttl
```

Los dos `.bat` usan las bibliotecas de Protégé 5.6.x (OWL API y HermiT) y un JDK con `javac` en el PATH.
Si Protégé no está en `D:\protege\Protege-5.6.9-win\Protege-5.6.9`, defina antes la variable `PROTEGE`.
Para abrir la integración completa en Protégé, abra `enlaces/enlaces_sameas.ttl`: el archivo
`enlaces/catalog-v001.xml` resuelve los `owl:imports` con los archivos locales.

## Fuentes de datos

- Wikidata (CC0), endpoint <https://query.wikidata.org/sparql>.
- Wikipedia en español (CC BY-SA), API REST `https://es.wikipedia.org/api/rest_v1/page/summary/{título}`.
- Inventario de Recursos Turísticos, MINCETUR, datos abiertos (corte 2026-11-28). En la fuente, las
  columnas de latitud y longitud están invertidas; `generar_enlaces.py` las corrige.
- UNESCO (ficha 1016) y evaluación de ICOMOS (2000), citadas en cada individuo con `pa:documentadoEn`.
- Mapas: © colaboradores de OpenStreetMap, con Leaflet.

Las URI usan el dominio provisional `ejemplo.org`, como en los ejemplos del curso.
