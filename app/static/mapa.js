// Dibuja puntos en un mapa Leaflet. grupo: religioso, civil, sitio, otro, wikidata, mincetur.
const COLORES = { religioso: "#8c3b2b", civil: "#2f5d8a", sitio: "#6b7d3a", otro: "#777777", wikidata: "#e08a1e", mincetur: "#2e8b57" };
function dibujarMapa(id, puntos, opciones = {}) {
  const el = document.getElementById(id);
  if (!el) return;
  if (typeof L === "undefined") { el.innerHTML = "<p class='muted' style='padding:12px'>No se pudo cargar la biblioteca del mapa (requiere conexión a Internet).</p>"; return; }
  const mapa = L.map(id, { scrollWheelZoom: false });
  el.__mapa = mapa;  // acceso al mapa desde la página (por ejemplo, para acercar un punto)
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "&copy; colaboradores de OpenStreetMap"
  }).addTo(mapa);
  const capas = [];
  puntos.forEach(p => {
    const m = L.circleMarker([p.lat, p.lon], { radius: p.radio || opciones.radio || 7, color: "#fff", weight: 1.5,
      fillColor: COLORES[p.grupo] || "#555", fillOpacity: 0.9 });
    // Los nombres pueden venir de Wikidata: se insertan como texto, nunca como HTML.
    const caja = document.createElement("div");
    const titulo = document.createElement(p.url ? "a" : "b");
    titulo.textContent = p.nombre;
    if (p.url) { titulo.href = p.url; titulo.style.fontWeight = "700"; }
    caja.appendChild(titulo);
    if (p.tipo) { caja.appendChild(document.createElement("br")); caja.appendChild(document.createTextNode(p.tipo)); }
    m.bindPopup(caja);
    if (opciones.etiquetas) { const t = document.createElement("span"); t.textContent = p.nombre; m.bindTooltip(t, { permanent: false }); }
    m.addTo(mapa); capas.push(m);
  });
  if (opciones.linea && puntos.length > 1) L.polyline(puntos.map(p => [p.lat, p.lon]), { color: "#8c3b2b", weight: 3, dashArray: "6 6" }).addTo(mapa);
  if (capas.length) mapa.fitBounds(L.featureGroup(capas).getBounds().pad(0.15), { maxZoom: opciones.zoomMax || 17 });
  else mapa.setView([-16.3989, -71.5369], 14);
  // Cada punto lleva su nombre como atributo (Leaflet crea los trazos al fijar la vista).
  capas.forEach((m, i) => { const el = m.getElement && m.getElement(); if (el) el.setAttribute("data-nombre", puntos[i].nombre); });
}
