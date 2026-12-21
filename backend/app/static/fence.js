document.addEventListener("DOMContentLoaded", () => {
  const el = document.getElementById("mapa");
  if (!el || !window.L) return;
  const editable = el.dataset.editable === "1";
  const map = L.map(el).setView([23.6, -102.5], 5);
  L.control.scale({ metric: true, imperial: false }).addTo(map);

  let areaLayer = null;
  let exclusionLayer = null;
  let draft = [];
  let draftLayer = null;
  let mode = "area";

  function paint(geo, style) {
    if (!geo) return null;
    return L.geoJSON(geo, { style }).addTo(map);
  }

  try {
    areaLayer = paint(JSON.parse(el.dataset.area), { color: "#0d5c63", weight: 2, fillOpacity: 0.2 });
    exclusionLayer = paint(JSON.parse(el.dataset.exclusion), { color: "#a12a2a", weight: 2, fillOpacity: 0.25 });
  } catch (_) { /* geometría previa ilegible: se redibuja */ }
  const bounds = L.featureGroup([areaLayer, exclusionLayer].filter(Boolean));
  if (bounds.getLayers().length) map.fitBounds(bounds.getBounds(), { padding: [24, 24] });

  function syncForm() {
    const area = document.getElementById("area");
    const exclusion = document.getElementById("exclusion");
    if (!area) return;
    area.value = areaLayer ? JSON.stringify(areaLayer.toGeoJSON().features[0].geometry) : "";
    exclusion.value = exclusionLayer ? JSON.stringify(exclusionLayer.toGeoJSON().features[0].geometry) : "";
  }
  syncForm();

  if (!editable) return;

  function setMode(next) {
    mode = next;
    document.getElementById("modo-area")?.setAttribute("aria-pressed", mode === "area" ? "true" : "false");
    document.getElementById("modo-exclusion")?.setAttribute("aria-pressed", mode === "exclusion" ? "true" : "false");
    draft = [];
    if (draftLayer) { map.removeLayer(draftLayer); draftLayer = null; }
  }

  function finish() {
    if (draft.length < 3) return;
    const ring = draft.concat([draft[0]]);
    const geo = { type: "Polygon", coordinates: [ring.map((p) => [p.lng, p.lat])] };
    const style = mode === "area"
      ? { color: "#0d5c63", weight: 2, fillOpacity: 0.2 }
      : { color: "#a12a2a", weight: 2, fillOpacity: 0.25 };
    if (mode === "area") {
      if (areaLayer) map.removeLayer(areaLayer);
      areaLayer = L.geoJSON(geo, { style }).addTo(map);
    } else {
      if (exclusionLayer) map.removeLayer(exclusionLayer);
      exclusionLayer = L.geoJSON(geo, { style }).addTo(map);
    }
    draft = [];
    if (draftLayer) { map.removeLayer(draftLayer); draftLayer = null; }
    syncForm();
  }

  map.on("click", (ev) => {
    draft.push(ev.latlng);
    if (draftLayer) map.removeLayer(draftLayer);
    draftLayer = L.polyline(draft, { color: mode === "area" ? "#0d5c63" : "#a12a2a", dashArray: "4 4" }).addTo(map);
  });
  map.on("dblclick", (ev) => {
    L.DomEvent.stop(ev);
    finish();
  });

  document.getElementById("modo-area")?.addEventListener("click", () => setMode("area"));
  document.getElementById("modo-exclusion")?.addEventListener("click", () => setMode("exclusion"));
  document.getElementById("borrar-dibujo")?.addEventListener("click", () => {
    if (areaLayer) { map.removeLayer(areaLayer); areaLayer = null; }
    if (exclusionLayer) { map.removeLayer(exclusionLayer); exclusionLayer = null; }
    draft = [];
    if (draftLayer) { map.removeLayer(draftLayer); draftLayer = null; }
    syncForm();
  });
  document.getElementById("form-zona")?.addEventListener("submit", syncForm);
});
