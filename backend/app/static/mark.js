document.addEventListener("DOMContentLoaded", () => {
  const forms = document.querySelectorAll("form[action='/marcar']");
  if (!forms.length || !navigator.geolocation) return;
  const status = document.getElementById("ubicacion-estado");
  const apply = (coords) => {
    forms.forEach((form) => {
      for (const [name, value] of Object.entries(coords)) {
        let input = form.querySelector(`input[name="${name}"]`);
        if (!input) {
          input = document.createElement("input");
          input.type = "hidden";
          input.name = name;
          form.appendChild(input);
        }
        input.value = value;
      }
    });
  };
  if (status) status.textContent = "Buscando ubicación opcional…";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      apply({
        lat: String(pos.coords.latitude),
        lon: String(pos.coords.longitude),
        precision: String(pos.coords.accuracy),
      });
      if (status) {
        status.textContent = pos.coords.accuracy > 100
          ? `Ubicación lista (precisión ~${Math.round(pos.coords.accuracy)} m, puede quedar en revisión).`
          : `Ubicación lista (precisión ~${Math.round(pos.coords.accuracy)} m).`;
      }
    },
    () => {
      if (status) status.textContent = "Sin ubicación: puedes marcar igual.";
    },
    { enableHighAccuracy: true, maximumAge: 60000, timeout: 8000 }
  );
});
