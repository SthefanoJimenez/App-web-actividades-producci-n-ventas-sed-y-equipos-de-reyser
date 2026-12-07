// Comportamientos comunes de la interfaz
(function () {
  "use strict";
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;

  // Menú lateral en pantallas pequeñas
  document.querySelectorAll("[data-toggle-sidebar]").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelector(".rs-sidebar")?.classList.toggle("abierta");
      document.querySelector(".rs-velo")?.classList.toggle("visible");
    })
  );
  document.querySelector(".rs-velo")?.addEventListener("click", () => {
    document.querySelector(".rs-sidebar")?.classList.remove("abierta");
    document.querySelector(".rs-velo")?.classList.remove("visible");
  });

  // Estado de la conexión (el técnico trabaja con conectividad intermitente)
  const red = () => {
    document.body.classList.toggle("sin-red", !navigator.onLine);
    document.querySelectorAll("[data-estado-red]").forEach((el) => {
      el.textContent = navigator.onLine ? "En línea" : "Sin conexión";
    });
  };
  window.addEventListener("online", red);
  window.addEventListener("offline", red);
  red();

  // Mostrar / ocultar contraseña
  document.querySelectorAll("[data-ver-clave]").forEach((b) =>
    b.addEventListener("click", () => {
      const inp = document.getElementById(b.dataset.verClave);
      inp.type = inp.type === "password" ? "text" : "password";
      b.querySelector("i").className = inp.type === "password" ? "bi bi-eye" : "bi bi-eye-slash";
    })
  );

  // Confirmaciones
  document.querySelectorAll("form[data-confirmar]").forEach((f) =>
    f.addEventListener("submit", (e) => {
      if (!window.confirm(f.dataset.confirmar)) e.preventDefault();
    })
  );

  // Evita doble envío
  document.querySelectorAll("form").forEach((f) =>
    f.addEventListener("submit", () => {
      setTimeout(() => f.querySelectorAll("button[type=submit]").forEach((b) => {
        if (!b.dataset.noBloquear) b.disabled = true;
      }), 0);
    })
  );

  // Contador de caracteres
  document.querySelectorAll("[data-contador]").forEach((ta) => {
    const out = document.getElementById(ta.dataset.contador);
    const upd = () => (out.textContent = `${ta.value.length} / ${ta.maxLength}`);
    ta.addEventListener("input", upd);
    upd();
  });

  // Geolocalización automática
  document.querySelectorAll("[data-geo]").forEach((box) => {
    const lat = box.querySelector("[name=latitud]");
    const lon = box.querySelector("[name=longitud]");
    const pre = box.querySelector("[name=precision]");
    const txt = box.querySelector("[data-geo-texto]");
    const capturar = () => {
      if (!navigator.geolocation) { if (txt) txt.textContent = "El dispositivo no ofrece ubicación."; return; }
      if (txt) txt.textContent = "Obteniendo ubicación…";
      navigator.geolocation.getCurrentPosition(
        (p) => {
          lat.value = p.coords.latitude.toFixed(6);
          lon.value = p.coords.longitude.toFixed(6);
          if (pre) pre.value = Math.round(p.coords.accuracy);
          if (txt) txt.textContent = `${lat.value}, ${lon.value} · precisión ±${Math.round(p.coords.accuracy)} m · ${new Date().toLocaleTimeString()}`;
        },
        () => { if (txt) txt.textContent = "No se pudo obtener la ubicación (permiso denegado o sin señal)."; },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
      );
    };
    box.querySelector("[data-geo-capturar]")?.addEventListener("click", capturar);
    if (box.dataset.geo === "auto" && !lat.value) capturar();
  });

  // Conformidad de mediciones en vivo
  document.querySelectorAll("[data-medicion]").forEach((inp) => {
    const out = document.getElementById(inp.dataset.medicion);
    const min = inp.dataset.min === "" ? null : parseFloat(inp.dataset.min);
    const max = inp.dataset.max === "" ? null : parseFloat(inp.dataset.max);
    const upd = () => {
      if (!out) return;
      const v = parseFloat(String(inp.value).replace(",", "."));
      if (isNaN(v)) { out.innerHTML = '<span class="text-suave">—</span>'; return; }
      const ok = (min === null || v >= min) && (max === null || v <= max);
      out.innerHTML = ok ? '<span class="badge-estado badge-success">Conforme</span>'
                         : '<span class="badge-estado badge-danger">Fuera de rango</span>';
    };
    inp.addEventListener("input", upd);
    upd();
  });

  // Zona de arrastre para archivos
  document.querySelectorAll(".zona-archivo").forEach((z) => {
    const inp = z.querySelector("input[type=file]");
    const nom = z.querySelector("[data-nombre]");
    z.addEventListener("click", (e) => { if (e.target !== inp) inp.click(); });
    ["dragenter", "dragover"].forEach((ev) => z.addEventListener(ev, (e) => { e.preventDefault(); z.classList.add("sobre"); }));
    ["dragleave", "drop"].forEach((ev) => z.addEventListener(ev, (e) => { e.preventDefault(); z.classList.remove("sobre"); }));
    z.addEventListener("drop", (e) => { inp.files = e.dataTransfer.files; inp.dispatchEvent(new Event("change")); });
    inp.addEventListener("change", () => {
      if (nom) nom.textContent = inp.files.length ? Array.from(inp.files).map((f) => f.name).join(", ") : "";
    });
  });

  // Buscador del catálogo de materiales (RN-05: solo catálogo homologado)
  const buscador = document.getElementById("buscador-material");
  if (buscador) {
    const lista = document.getElementById("resultados-material");
    const form = document.getElementById("form-agregar-material");
    let t;
    const pintar = (items) => {
      lista.innerHTML = "";
      if (!items.length) {
        lista.innerHTML = '<div class="list-group-item text-suave small">Sin coincidencias en el catálogo homologado.</div>';
        return;
      }
      items.forEach((m) => {
        const el = document.createElement("div");
        el.className = "list-group-item d-flex align-items-center gap-2";
        el.innerHTML = `<div class="flex-grow-1"><div class="fw-semi"></div>
          <div class="small text-suave"><span class="mono"></span> · <span></span><span class="esp"></span></div></div>
          <input type="number" class="form-control form-control-sm text-end" style="width:84px" value="1" min="0.01" step="0.01" aria-label="Cantidad">
          <button type="button" class="btn btn-sm btn-primary"><i class="bi bi-plus-lg"></i> Agregar</button>`;
        el.querySelector(".fw-semi").textContent = m.denominacion;
        el.querySelector(".mono").textContent = m.codigo;
        el.querySelectorAll("span")[1].textContent = m.unidad;
        if (m.especificacion) el.querySelector(".esp").textContent = " · " + m.especificacion;
        el.querySelector("button").addEventListener("click", () => {
          const cant = el.querySelector("input").value;
          if (!(parseFloat(cant) > 0)) { el.querySelector("input").focus(); return; }
          form.querySelector("[name=id_material]").value = m.id;
          form.querySelector("[name=cantidad]").value = cant;
          form.submit();
        });
        lista.appendChild(el);
      });
    };
    const buscar = () => {
      fetch(`${buscador.dataset.url}?q=${encodeURIComponent(buscador.value)}`, { headers: { "X-CSRFToken": csrf } })
        .then((r) => r.json()).then(pintar).catch(() => {
          lista.innerHTML = '<div class="list-group-item text-danger small">No se pudo consultar el catálogo.</div>';
        });
    };
    buscador.addEventListener("input", () => { clearTimeout(t); t = setTimeout(buscar, 250); });
    buscar();
  }

  // Selección masiva
  document.querySelectorAll("[data-marcar-todos]").forEach((chk) =>
    chk.addEventListener("change", () =>
      document.querySelectorAll(chk.dataset.marcarTodos).forEach((c) => { if (!c.disabled) c.checked = chk.checked; })
    )
  );

  // Mostrar campo cuadrilla solo para técnicos
  const selRol = document.getElementById("id_rol");
  if (selRol) {
    const caja = document.getElementById("caja-cuadrilla");
    const upd = () => caja.classList.toggle("d-none", selRol.selectedOptions[0]?.dataset.nombre !== "TECNICO_CAMPO");
    selRol.addEventListener("change", upd);
    upd();
  }
})();
