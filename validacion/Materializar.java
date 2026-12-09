import java.io.File;
import java.util.*;
import java.util.stream.*;
import org.semanticweb.HermiT.ReasonerFactory;
import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.formats.TurtleDocumentFormat;
import org.semanticweb.owlapi.model.*;
import org.semanticweb.owlapi.model.parameters.AxiomAnnotations;
import org.semanticweb.owlapi.model.parameters.Imports;
import org.semanticweb.owlapi.reasoner.*;
import org.semanticweb.owlapi.util.SimpleIRIMapper;

/**
 * Materializa con HermiT lo que se infiere de la ontología, la alineación, el conjunto MINCETUR
 * y los enlaces owl:sameAs, y lo guarda en rdf/inferencias_hermit.ttl. Solo escribe lo que NO
 * estaba afirmado: tipos (clases definidas, superclases, equivalencias con CIDOC CRM), valores de
 * propiedades de objeto (inversas, transitivas, subpropiedades) e identidades owl:sameAs.
 * La aplicación carga ese archivo aparte para distinguir lo afirmado de lo inferido.
 */
public class Materializar {
    static final String PA = "https://ejemplo.org/patrimonio-arequipa#";

    public static void main(String[] a) throws Exception {
        String raiz = a[0];
        OWLOntologyManager m = OWLManager.createOWLOntologyManager();
        OWLDataFactory df = m.getOWLDataFactory();
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/patrimonio-arequipa"), IRI.create(new File(raiz, "ontologia/patrimonio_arequipa.owl"))));
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/patrimonio-arequipa/alineacion"), IRI.create(new File(raiz, "enlaces/alineacion_esquemas.ttl"))));
        m.getIRIMappers().add(new SimpleIRIMapper(IRI.create("https://ejemplo.org/mincetur/inventario-arequipa"), IRI.create(new File(raiz, "datos/mincetur/inventario_arequipa.ttl"))));
        OWLOntology enl = m.loadOntologyFromOntologyDocument(new File(raiz, "enlaces/enlaces_sameas.ttl"));
        OWLOntology o = m.createOntology(IRI.create("urn:integracion"), enl.getImportsClosure());

        OWLReasoner r = new ReasonerFactory().createReasoner(o);
        if (!r.isConsistent()) { System.out.println("La integración es inconsistente; no se materializa."); return; }
        r.precomputeInferences(InferenceType.CLASS_HIERARCHY, InferenceType.CLASS_ASSERTIONS, InferenceType.OBJECT_PROPERTY_ASSERTIONS, InferenceType.SAME_INDIVIDUAL);

        Set<OWLNamedIndividual> propios = o.getIndividualsInSignature().stream()
                .filter(i -> i.getIRI().toString().startsWith(PA)).collect(Collectors.toCollection(TreeSet::new));
        // Recursos externos (MINCETUR, Wikidata) enlazados con owl:sameAs a un individuo propio.
        Set<OWLNamedIndividual> enlazados = new TreeSet<>();
        for (OWLSameIndividualAxiom ax : o.getAxioms(AxiomType.SAME_INDIVIDUAL))
            for (OWLIndividual x : ax.getIndividuals())
                if (x.isNamed() && !x.asOWLNamedIndividual().getIRI().toString().startsWith(PA)) enlazados.add(x.asOWLNamedIndividual());

        Set<OWLAxiom> inferidos = new LinkedHashSet<>();
        Set<OWLNamedIndividual> conTipos = new TreeSet<>(propios);
        conTipos.addAll(enlazados);
        for (OWLNamedIndividual i : conTipos)
            for (OWLClass c : r.getTypes(i, false).getFlattened())
                if (!c.isOWLThing()) inferidos.add(df.getOWLClassAssertionAxiom(c, i));

        List<OWLObjectProperty> props = o.getObjectPropertiesInSignature().stream()
                .filter(p -> !p.isOWLTopObjectProperty() && !p.isOWLBottomObjectProperty()).sorted().collect(Collectors.toList());
        for (OWLNamedIndividual i : propios)
            for (OWLObjectProperty p : props)
                for (OWLNamedIndividual v : r.getObjectPropertyValues(i, p).getFlattened())
                    if (v.getIRI().toString().startsWith(PA)) inferidos.add(df.getOWLObjectPropertyAssertionAxiom(p, i, v));

        // Identidades: se agrupan los individuos unidos por owl:sameAs afirmados y se pide a HermiT
        // cada par del grupo (getSameIndividuals no siempre devuelve la clausura completa).
        Map<OWLNamedIndividual, Set<OWLNamedIndividual>> grupo = new HashMap<>();
        for (OWLSameIndividualAxiom ax : o.getAxioms(AxiomType.SAME_INDIVIDUAL)) {
            Set<OWLNamedIndividual> union = new TreeSet<>();
            for (OWLIndividual x : ax.getIndividuals())
                if (x.isNamed()) union.addAll(grupo.getOrDefault(x.asOWLNamedIndividual(), Set.of(x.asOWLNamedIndividual())));
            for (OWLNamedIndividual x : union) grupo.put(x, union);
        }
        for (Set<OWLNamedIndividual> g : new HashSet<>(grupo.values()))
            for (OWLNamedIndividual x : g)
                for (OWLNamedIndividual y : g)
                    if (x.compareTo(y) < 0 && r.isEntailed(df.getOWLSameIndividualAxiom(x, y)))
                        inferidos.add(df.getOWLSameIndividualAxiom(x, y));
        r.dispose();

        Map<String, Integer> conteo = new TreeMap<>();
        Set<OWLAxiom> nuevos = new LinkedHashSet<>();
        for (OWLAxiom ax : inferidos) {
            if (o.containsAxiom(ax, Imports.EXCLUDED, AxiomAnnotations.IGNORE_AXIOM_ANNOTATIONS)) continue;
            if (ax instanceof OWLSameIndividualAxiom) {
                List<OWLIndividual> ids = ((OWLSameIndividualAxiom) ax).getIndividualsAsList();
                OWLAxiom inverso = df.getOWLSameIndividualAxiom(ids.get(1), ids.get(0));
                if (o.containsAxiom(inverso, Imports.EXCLUDED, AxiomAnnotations.IGNORE_AXIOM_ANNOTATIONS)) continue;
            }
            nuevos.add(ax);
            conteo.merge(ax.getAxiomType().getName(), 1, Integer::sum);
        }

        IRI iri = IRI.create("https://ejemplo.org/patrimonio-arequipa/inferencias");
        OWLOntology salida = m.createOntology(iri);
        m.applyChange(new AddOntologyAnnotation(salida, df.getOWLAnnotation(df.getRDFSComment(), df.getOWLLiteral(
                "Hechos inferidos por HermiT 1.4.3 a partir de la ontología, la alineación, el inventario MINCETUR y los enlaces owl:sameAs. Solo contiene lo que no estaba afirmado. Se regenera con validacion/materializar.bat.", "es"))));
        m.addAxioms(salida, nuevos);
        TurtleDocumentFormat f = new TurtleDocumentFormat();
        f.setPrefix("pa:", PA);
        f.setPrefix("mctr:", "https://ejemplo.org/mincetur/recurso/");
        f.setPrefix("mct:", "https://ejemplo.org/mincetur/vocab#");
        f.setPrefix("wd:", "http://www.wikidata.org/entity/");
        f.setPrefix("crm:", "http://www.cidoc-crm.org/cidoc-crm/");
        f.setPrefix("schema:", "https://schema.org/");
        f.setPrefix("foaf:", "http://xmlns.com/foaf/0.1/");
        File destino = new File(raiz, "rdf/inferencias_hermit.ttl").getCanonicalFile();
        m.saveOntology(salida, f, IRI.create(destino.toURI()));
        System.out.println("Individuos propios: " + propios.size() + " | recursos externos enlazados: " + enlazados.size());
        System.out.println("Axiomas inferidos nuevos: " + nuevos.size() + " " + conteo);
        System.out.println("Archivo: " + destino);
    }
}
