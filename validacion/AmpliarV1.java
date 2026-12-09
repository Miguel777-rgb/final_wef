import java.io.File;
import java.util.*;
import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.formats.RDFXMLDocumentFormat;
import org.semanticweb.owlapi.model.*;

/**
 * Cambio de la versión 0.2 a la 1.0 (examen final): seis bienes del Centro Histórico descritos por
 * ICOMOS (2000), la Ruta de Conventos y la propiedad inversa contiene. Se aplicó una sola vez con OWL API
 * (la misma biblioteca de Protégé) y el resultado se validó con HermiT. Uso: java AmpliarV1 entrada_v02.owl salida_v10.owl
 */
public class AmpliarV1 {
    static final String NS = "https://ejemplo.org/patrimonio-arequipa#";
    static final String SKOS = "http://www.w3.org/2004/02/skos/core#";
    static final String XSD = "http://www.w3.org/2001/XMLSchema#";
    static OWLOntologyManager m; static OWLDataFactory df; static OWLOntology o;

    static OWLNamedIndividual i(String s) { return df.getOWLNamedIndividual(IRI.create(NS + s)); }
    static OWLObjectProperty op(String s) { return df.getOWLObjectProperty(IRI.create(NS + s)); }
    static OWLDataProperty dp(String s) { return df.getOWLDataProperty(IRI.create(NS + s)); }
    static void add(OWLAxiom ax) { m.addAxiom(o, ax); }
    static void tipo(String ind, String clase) { add(df.getOWLDeclarationAxiom(i(ind))); add(df.getOWLClassAssertionAxiom(df.getOWLClass(IRI.create(NS + clase)), i(ind))); }
    static void label(String ind, String t) { add(df.getOWLAnnotationAssertionAxiom(df.getRDFSLabel(), i(ind).getIRI(), df.getOWLLiteral(t, "es"))); }
    static void comentario(String ind, String t) { add(df.getOWLAnnotationAssertionAxiom(df.getRDFSComment(), i(ind).getIRI(), df.getOWLLiteral(t, "es"))); }
    static void rel(String s, String p, String ob) { add(df.getOWLObjectPropertyAssertionAxiom(op(p), i(s), i(ob))); }
    static void lit(String s, String p, String v, String tipo) { add(df.getOWLDataPropertyAssertionAxiom(dp(p), i(s), df.getOWLLiteral(v, df.getOWLDatatype(IRI.create(XSD + tipo))))); }
    static void str(String s, String p, String v) { add(df.getOWLDataPropertyAssertionAxiom(dp(p), i(s), df.getOWLLiteral(v))); }
    static void wikidata(String ind, String qid, boolean exacto) {
        add(df.getOWLAnnotationAssertionAxiom(df.getOWLAnnotationProperty(IRI.create(SKOS + (exacto ? "exactMatch" : "closeMatch"))), i(ind).getIRI(), IRI.create("http://www.wikidata.org/entity/" + qid)));
        add(df.getOWLAnnotationAssertionAxiom(df.getRDFSSeeAlso(), i(ind).getIRI(), IRI.create("https://www.wikidata.org/wiki/" + qid)));
        str(ind, "qidWikidata", qid);
    }

    static void bien(String id, String clase, String etiqueta, String qid, boolean exacto, String lat, String lon) {
        tipo(id, clase); label(id, etiqueta); wikidata(id, qid, exacto);
        lit(id, "latitud", lat, "decimal"); lit(id, "longitud", lon, "decimal");
        rel(id, "ubicadoEn", "CentroHistoricoArequipa"); rel(id, "documentadoEn", "F_ICOMOS_1016"); rel(id, "documentadoEn", "F_Wikidata");
    }

    public static void main(String[] a) throws Exception {
        m = OWLManager.createOWLOntologyManager(); df = m.getOWLDataFactory();
        o = m.loadOntologyFromOntologyDocument(new File(a[0]));
        int antes = o.getLogicalAxiomCount();

        // Inversa de ubicadoEn: permite preguntar qué contiene un lugar.
        OWLObjectProperty contiene = op("contiene");
        add(df.getOWLDeclarationAxiom(contiene));
        add(df.getOWLInverseObjectPropertiesAxiom(op("ubicadoEn"), contiene));
        add(df.getOWLTransitiveObjectPropertyAxiom(contiene));
        add(df.getOWLAnnotationAssertionAxiom(df.getRDFSLabel(), contiene.getIRI(), df.getOWLLiteral("contiene", "es")));
        add(df.getOWLAnnotationAssertionAxiom(df.getRDFSComment(), contiene.getIRI(), df.getOWLLiteral("Inversa de ubicadoEn: lugar que contiene a un bien o a otro lugar.", "es")));

        // Bienes del Centro Histórico descritos por ICOMOS (2000); coordenadas de Wikidata (P625).
        bien("ConjuntoSanFrancisco", "EdificioReligioso", "Iglesia y convento de San Francisco", "Q26823266", true, "-16.3951507", "-71.5346227");
        lit("ConjuntoSanFrancisco", "anioReferencia", "1552", "integer");
        str("ConjuntoSanFrancisco", "notaFecha", "ICOMOS: el convento se fundó en 1552 y se construyó años después; la plaza, la iglesia, el convento y los claustros de la Tercera Orden se fechan en el siglo XVIII.");
        rel("ConjuntoSanFrancisco", "perteneceAPeriodo", "PeriodoFundacion");
        // Sin estilo: ICOMOS llama barroco mestizo al templo de la Tercera Orden, que es otro edificio de la plaza.
        comentario("ConjuntoSanFrancisco", "ICOMOS cita como barroco mestizo al templo de la Tercera Orden, un edificio aparte en la misma plaza; por eso no se afirma un estilo para la iglesia y el convento.");

        bien("IglesiaSantoDomingo", "EdificioReligioso", "Iglesia y convento de Santo Domingo", "Q42795180", true, "-16.400631", "-71.534244");
        str("IglesiaSantoDomingo", "notaFecha", "ICOMOS fecha capillas y conventos entre los siglos XVI y XVIII. Su portada lateral aparece como de inicios del siglo XVII en un pasaje y de fines del siglo XVII en otro; se conserva el conflicto.");
        rel("IglesiaSantoDomingo", "perteneceAPeriodo", "PeriodoEsplendorBarroco");
        rel("IglesiaSantoDomingo", "tieneEstilo", "BarrocoMestizo");

        bien("IglesiaSanAgustin", "Iglesia", "Iglesia de San Agustín", "Q42794909", false, "-16.397983282", "-71.538249248");
        lit("IglesiaSanAgustin", "anioReferencia", "1575", "integer");
        str("IglesiaSanAgustin", "notaFecha", "ICOMOS: fundación en 1575; el terremoto de 1868 destruyó la iglesia, que conserva su fachada principal.");
        rel("IglesiaSanAgustin", "afectadoPor", "Terremoto1868");
        rel("IglesiaSanAgustin", "perteneceAPeriodo", "PeriodoFundacion");
        comentario("IglesiaSanAgustin", "El elemento Q42794909 de Wikidata describe el conjunto de iglesia, claustro y convento; por eso se relaciona con skos:closeMatch y no con owl:sameAs.");

        bien("IglesiaLaMerced", "EdificioReligioso", "Iglesia y convento de La Merced", "Q42794840", true, "-16.401584", "-71.538806");
        lit("IglesiaLaMerced", "anioReferencia", "1548", "integer");
        str("IglesiaLaMerced", "notaFecha", "ICOMOS: la orden mercedaria se fundó en 1548, la segunda de la ciudad; los terremotos dañaron sus edificios.");
        rel("IglesiaLaMerced", "perteneceAPeriodo", "PeriodoFundacion");
        rel("IglesiaLaMerced", "tieneEstilo", "BarrocoMestizo");

        bien("MonasterioSantaTeresa", "Monasterio", "Monasterio de San José y Santa Teresa", "Q111688086", true, "-16.3963", "-71.5312");
        str("MonasterioSantaTeresa", "notaFecha", "ICOMOS lo cita como arquitectura del siglo XVIII restaurada después de 1958; año exacto sin verificar.");
        rel("MonasterioSantaTeresa", "perteneceAPeriodo", "PeriodoEsplendorBarroco");
        rel("MonasterioSantaTeresa", "tieneEstilo", "BarrocoMestizo");
        add(df.getOWLAnnotationAssertionAxiom(df.getOWLAnnotationProperty(IRI.create(SKOS + "closeMatch")), i("MonasterioSantaTeresa").getIRI(), IRI.create("http://www.wikidata.org/entity/Q42795138")));
        comentario("MonasterioSantaTeresa", "Wikidata tiene dos elementos para este bien: Q111688086 (monasterio) y Q42795138 (registro de Patrimonio Cultural de la Nación de la iglesia y el monasterio). Se usa el primero como identificador y el segundo queda como skos:closeMatch.");

        bien("PuenteGrau", "Puente", "Puente Grau", "Q16623022", true, "-16.39297083", "-71.5384");
        rel("PuenteGrau", "construidoCon", "Sillar");
        str("PuenteGrau", "notaFecha", "ICOMOS lo menciona junto al Puente Real como obra de sillar del siglo XVIII; año exacto sin verificar.");

        // Ruta propuesta por el proyecto: conventos y templos del Centro Histórico, de norte a sur.
        tipo("RutaConventos", "RutaPropuestaProyecto");
        label("RutaConventos", "Ruta de Conventos y Templos del Centro");
        comentario("RutaConventos", "Itinerario temático propuesto por el proyecto.");
        String[] paradas = {"MonasterioSantaTeresa", "ConjuntoSanFrancisco", "IglesiaSanAgustin", "IglesiaLaMerced", "IglesiaSantoDomingo"};
        for (int k = 0; k < paradas.length; k++) {
            String p = "ParadaConventos" + (k + 1);
            tipo(p, "ParadaRuta"); label(p, "Parada " + (k + 1) + " - Conventos");
            rel(p, "paradaDe", "RutaConventos"); rel("RutaConventos", "tieneParada", p); rel(p, "visitaA", paradas[k]);
            lit(p, "ordenParada", String.valueOf(k + 1), "positiveInteger");
        }

        // Versión y comentario de la ontología.
        List<OWLOntologyChange> ch = new ArrayList<>();
        for (OWLAnnotation an : o.getAnnotations()) {
            String p = an.getProperty().getIRI().getShortForm();
            if (p.equals("versionInfo") || p.equals("comment")) ch.add(new RemoveOntologyAnnotation(o, an));
        }
        ch.add(new AddOntologyAnnotation(o, df.getOWLAnnotation(df.getOWLVersionInfo(), df.getOWLLiteral("1.0 (Examen final)"))));
        ch.add(new AddOntologyAnnotation(o, df.getOWLAnnotation(df.getRDFSComment(), df.getOWLLiteral(
                "Versión 1.0 de la ontología del proyecto final. Integra los avances 1 y 2: modelo de bienes, contexto histórico, territorio, rutas y fuentes, alineado con CIDOC CRM. Las fechas en conflicto entre fuentes se conservan como notas y cada bien enlaza con la fuente que lo respalda.", "es"))));
        m.applyChanges(ch);

        RDFXMLDocumentFormat f = new RDFXMLDocumentFormat();
        f.setDefaultPrefix(NS); f.setPrefix("skos:", SKOS);
        m.saveOntology(o, f, IRI.create(new File(a[1]).toURI()));
        System.out.println("v1.0: axiomas " + o.getAxiomCount() + ", lógicos " + o.getLogicalAxiomCount() + " (antes " + antes + "), individuos " + o.getIndividualsInSignature().size());
    }
}
