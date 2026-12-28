// Portada: las escenas que arrancan al llegar a ellas y las pestañas del panel.
// Lo que da vueltas solo es CSS. Todo el contenido está en el HTML.
(() => {
  const conMovimiento = document.documentElement.classList.contains("anima");

  // Pestañas: se eligen con click o flechas; si nadie toca, avanzan solas
  const panel = document.querySelector(".panel-grilla");
  const pestanas = [...panel.querySelectorAll("[role=tab]")];
  const lista = panel.querySelector(".pestanas");
  let actual = 0;

  function mostrar(i) {
    actual = (i + pestanas.length) % pestanas.length;
    pestanas.forEach((pestana, n) => {
      const activa = n === actual;
      pestana.setAttribute("aria-selected", activa);
      pestana.tabIndex = activa ? 0 : -1;
      document.getElementById(pestana.getAttribute("aria-controls")).classList.toggle("activa", activa);
    });
  }

  pestanas.forEach((pestana, i) => pestana.addEventListener("click", () => {
    lista.classList.remove("solas");
    mostrar(i);
  }));
  lista.addEventListener("keydown", (e) => {
    const salto = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!salto) return;
    e.preventDefault();
    lista.classList.remove("solas");
    mostrar(actual + salto);
    pestanas[actual].focus();
  });
  panel.classList.add("con-pestanas");
  mostrar(0);

  if (!conMovimiento) return;

  // La barrita de la pestaña marca el tiempo: cuando se llena, pasa a la siguiente
  lista.addEventListener("animationend", (e) => {
    if (e.animationName === "llenar") mostrar(actual + 1);
  });
  const alPanel = new IntersectionObserver((entradas) => {
    if (!entradas.some((e) => e.isIntersecting)) return;
    alPanel.disconnect();
    mostrar(0);
    lista.classList.add("solas");
  }, { threshold: 0.3 });
  alPanel.observe(panel);

  // Cada escena se muestra una sola vez, con el tiempo de cada elemento en data-ms
  const escenas = new IntersectionObserver((entradas) => {
    for (const { isIntersecting, target } of entradas) {
      if (!isIntersecting) continue;
      escenas.unobserve(target);
      for (const el of target.querySelectorAll("[data-ms]")) {
        setTimeout(() => el.classList.add("listo"), Number(el.dataset.ms));
      }
    }
  }, { threshold: 0.35 });
  document.querySelectorAll(".escena").forEach((escena) => escenas.observe(escena));

  // En cada vuelta de la reserva en vivo, otro cliente
  const clientes = ["Agustín Quiroga", "Camila Torres", "Tomás Aguirre"];
  let vuelta = 0;
  const turno = document.querySelector(".turno-nuevo");
  turno.addEventListener("animationiteration", () => {
    turno.querySelector("b").textContent = clientes[++vuelta % clientes.length];
  });
})();
