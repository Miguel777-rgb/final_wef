import java.io.File;
import java.util.*;
import java.util.stream.*;
import org.semanticweb.HermiT.ReasonerFactory;
import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.model.*;
import org.semanticweb.owlapi.profiles.*;
import org.semanticweb.owlapi.reasoner.*;
import org.semanticweb.owlapi.util.SimpleIRIMapper;

/** Valida con HermiT la ontología junto con la alineación, el conjunto MINCETUR y los enlaces owl:sameAs. */
public class Integracion {
    static final String PA = "https://ejemplo.org/patrimonio-arequipa#";
    static final String MCT = "https://ejemplo.org/mincetur/vocab#";
    static final String MCTR = "https://ejemplo.org/mincetur/recurso/";
    static final String WD = "http://www.wikidata.org/entity/";
    static OWLDataFactory df;

    static String corto(IRI i) {
        String s = i.toString();
        if (s.startsWith(PA)) return "pa:" + s.substring(PA.length());
        if (s.startsWith(MCTR)) return "mctr:" + s.substring(MCTR.length());
        if (s.startsWith(WD)) return "wd:" + s.substring(WD.length());
        if (s.startsWith("https://schema.org/")) return "schema:" + s.substring(19);
        if (s.startsWith("http://xmlns.com/foaf/0.1/")) return "foaf:" + s.substring(26);
        return i.getShortForm();
    }

    static boolean consistente(OWLOntology o) {
        OWLReasoner r = new ReasonerFactory().createReasoner(o);
        try { return r.isConsistent(); } finally { r.dispose(); }
    }

    public static void main(String[] a) throws Exception {
        String raiz = a[0];
        OWLOntologyManager m = OWLManager.createOWLOntologyManager();
        df = m.getOWLDataFactory();
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/patrimonio-arequipa"), IRI.create(new File(raiz, "ontologia/patrimonio_arequipa.owl"))));
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/patrimonio-arequipa/alineacion"), IRI.create(new File(raiz, "enlaces/alineacion_esquemas.ttl"))));
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/mincetur/inventario-arequipa"), IRI.create(new File(raiz, "datos/mincetur/inventario_arequipa.ttl"))));
        OWLOntology enl = m.loadOntologyFromOntologyDocument(new File(raiz, "enlaces/enlaces_sameas.ttl"));
        Set<OWLOntology> cierre = enl.getImportsClosure();
        OWLOntology o = m.createOntology(IRI.create("urn:integracion"), cierre);

        System.out.println("=== Integración: ontología + alineación + MINCETUR + enlaces ===");
        for (OWLOntology x : cierre) System.out.println("  " + x.getOntologyID().getOntologyIRI().get() + "  (" + x.getAxiomCount() + " axiomas)");
        OWLProfileReport rep = new OWL2DLProfile().checkOntology(o);
        System.out.println("Perfil OWL 2 DL: " + (rep.isInProfile() ? "sí" : "no, " + rep.getViolations().size() + " violaciones"));
        rep.getViolations().stream().limit(3).forEach(v -> System.out.println("   " + v));
        System.out.println("Axiomas lógicos: " + o.getLogicalAxiomCount() + " | owl:sameAs: " + o.getAxiomCount(AxiomType.SAME_INDIVIDUAL));

        OWLReasoner r = new ReasonerFactory().createReasoner(o);
        System.out.println("Consistente (HermiT): " + r.isConsistent());
        r.precomputeInferences(InferenceType.CLASS_HIERARCHY, InferenceType.CLASS_ASSERTIONS, InferenceType.SAME_INDIVIDUAL);

        for (String ind : new String[]{WD + "Q2942282", MCTR + "973"}) {
            OWLNamedIndividual i = df.getOWLNamedIndividual(IRI.create(ind));
            List<String> tipos = r.getTypes(i, false).getFlattened().stream().filter(c -> !c.isOWLThing())
                    .map(c -> corto(c.getIRI())).sorted().collect(Collectors.toList());
            List<String> iguales = o.getIndividualsInSignature().stream()
                    .filter(x -> !x.equals(i) && r.isEntailed(df.getOWLSameIndividualAxiom(i, x)))
                    .map(x -> corto(x.getIRI())).sorted().collect(Collectors.toList());
            System.out.println("\n" + corto(i.getIRI()) + " = " + iguales);
            System.out.println("  tipos inferidos: " + tipos);
        }
        OWLNamedIndividual lucas = df.getOWLNamedIndividual(IRI.create(PA + "LucasPoblete"));
        System.out.println("\npa:LucasPoblete es crm:E21_Person (equivalencia) y foaf:Person (subclase): "
                + r.isEntailed(df.getOWLClassAssertionAxiom(df.getOWLClass(IRI.create("http://www.cidoc-crm.org/cidoc-crm/E21_Person")), lucas)) + " / "
                + r.isEntailed(df.getOWLClassAssertionAxiom(df.getOWLClass(IRI.create("http://xmlns.com/foaf/0.1/Person")), lucas)));
        System.out.println("pa:CentroHistoricoArequipa es crm:E53_Place (equivalencia): "
                + r.isEntailed(df.getOWLClassAssertionAxiom(df.getOWLClass(IRI.create("http://www.cidoc-crm.org/cidoc-crm/E53_Place")), df.getOWLNamedIndividual(IRI.create(PA + "CentroHistoricoArequipa")))));
        OWLDataProperty geoLat = df.getOWLDataProperty(IRI.create("http://www.w3.org/2003/01/geo/wgs84_pos#lat"));
        OWLNamedIndividual cat = df.getOWLNamedIndividual(IRI.create(PA + "BasilicaCatedral"));
        OWLLiteral latCat = df.getOWLLiteral("-16.3981", df.getOWLDatatype(IRI.create("http://www.w3.org/2001/XMLSchema#decimal")));
        System.out.println("pa:BasilicaCatedral geo:lat -16.3981 (por subpropiedad): " + r.isEntailed(df.getOWLDataPropertyAssertionAxiom(geoLat, cat, latCat)));
        r.dispose();

        System.out.println("\n=== Pruebas de correspondencias que NO deben declararse ===");
        OWLDataProperty geoLatN = df.getOWLDataProperty(IRI.create("http://www.w3.org/2003/01/geo/wgs84_pos#lat"));
        OWLClass lugar = df.getOWLClass(IRI.create(PA + "Lugar"));
        OWLClass place = df.getOWLClass(IRI.create("https://schema.org/Place"));
        OWLClass church = df.getOWLClass(IRI.create("https://schema.org/Church"));
        List<OWLAxiom> n1 = List.of(df.getOWLEquivalentClassesAxiom(lugar, place), df.getOWLSubClassOfAxiom(church, place));
        m.addAxioms(o, new HashSet<>(n1));
        System.out.println("pa:Lugar ≡ schema:Place (con schema:Church ⊑ schema:Place): " + (consistente(o) ? "consistente" : "INCONSISTENTE"));
        m.removeAxioms(o, new HashSet<>(n1));

        OWLAxiom n2 = df.getOWLEquivalentDataPropertiesAxiom(df.getOWLDataProperty(IRI.create(MCT + "latitud")), df.getOWLDataProperty(IRI.create(PA + "latitud")));
        m.addAxiom(o, n2);
        System.out.println("mct:latitud ≡ pa:latitud (pa:latitud funcional + owl:sameAs): " + (consistente(o) ? "consistente" : "INCONSISTENTE"));
        m.removeAxiom(o, n2);

        OWLDataProperty paLat = df.getOWLDataProperty(IRI.create(PA + "latitud"));
        OWLNamedIndividual lucasN = df.getOWLNamedIndividual(IRI.create(PA + "LucasPoblete"));
        List<OWLAxiom> n4 = List.of(df.getOWLEquivalentDataPropertiesAxiom(paLat, geoLatN),
                df.getOWLDataPropertyAssertionAxiom(geoLatN, lucasN, df.getOWLLiteral("-16.40", df.getOWLDatatype(IRI.create("http://www.w3.org/2001/XMLSchema#decimal")))));
        m.addAxioms(o, new HashSet<>(n4));
        System.out.println("pa:latitud ≡ geo:lat (y una persona con geo:lat): " + (consistente(o) ? "consistente" : "INCONSISTENTE"));
        m.removeAxioms(o, new HashSet<>(n4));

        OWLAxiom n5 = df.getOWLEquivalentClassesAxiom(df.getOWLClass(IRI.create(MCT + "RecursoTuristico")), df.getOWLClass(IRI.create(PA + "BienPatrimonial")));
        m.addAxiom(o, n5);
        System.out.println("mct:RecursoTuristico ≡ pa:BienPatrimonial: " + (consistente(o) ? "consistente" : "INCONSISTENTE"));
        m.removeAxiom(o, n5);

        OWLAxiom n3 = df.getOWLSameIndividualAxiom(df.getOWLNamedIndividual(IRI.create(PA + "IglesiaCompania")), df.getOWLNamedIndividual(IRI.create(MCTR + "12941")));
        m.addAxiom(o, n3);
        System.out.println("pa:IglesiaCompania = mctr:12941 (Claustros de la Compañía): " + (consistente(o) ? "consistente: el razonador no detecta este error; lo evita la regla de tipos" : "INCONSISTENTE"));
        m.removeAxiom(o, n3);
        System.out.println("Ontología restaurada consistente: " + consistente(o));
    }
}
