// En la agenda, parte de la página se reemplaza con fetch.
// Por eso los clics se escuchan en document (delegación):
// así funcionan también con los elementos nuevos.
 
document.addEventListener("click", function (evento) {
  var input = evento.target.closest('input[type="date"]');
  if (input && input.showPicker) input.showPicker();
});
// Al enviar, el botón muestra el indicador de carga y se deshabilita
document.querySelectorAll("form.con-envio").forEach(function (form) {
  form.addEventListener("submit", function () {
    var boton = form.querySelector("button[type=submit], button:not([type])");
    boton.setAttribute("aria-busy", "true");
    boton.disabled = true;
  });
});
// Con mouse, el cursor ya espera en Nombre. En el celular no, porque abriría el teclado
var campoNombre = document.querySelector(".datos [name=nombre]");
if (campoNombre && matchMedia("(hover: hover) and (pointer: fine)").matches) campoNombre.focus();
// Después de reservar, "atrás" lleva a los horarios (con el turno a la vista) y no a este formulario ya usado
var formReserva = document.querySelector("form[data-volver]");
if (formReserva) {
  formReserva.addEventListener("submit", function () {
    formReserva.action = location.href;   // se envía a la dirección de siempre, aunque cambie la barra
    history.replaceState(null, "", formReserva.dataset.volver);
  });
}
// Al volver con "atrás", se restablece el botón
window.addEventListener("pageshow", function (evento) {
  if (!evento.persisted) return;
  document.querySelectorAll("form.con-envio button[aria-busy]").forEach(function (boton) {
    boton.removeAttribute("aria-busy");
    boton.disabled = false;
  });
});
 
var botonMenu = document.querySelector(".boton-menu");
if (botonMenu) {
  botonMenu.addEventListener("click", function () {
    var abierto = botonMenu.closest("nav").classList.toggle("abierto");
    botonMenu.setAttribute("aria-expanded", abierto);
  });
}
// Submenús del encabezado: abren con el botón; cierran con otro clic, un clic afuera o Escape
document.querySelectorAll(".menu-config").forEach(function (menu) {
  var boton = menu.querySelector(".boton-config");
  var abrir = function (abierto) {
    menu.classList.toggle("abierto", abierto);
    boton.setAttribute("aria-expanded", abierto);
  };
  document.addEventListener("click", function (evento) {
    abrir(boton.contains(evento.target) && !menu.classList.contains("abierto"));
  });
  document.addEventListener("keydown", function (evento) {
    if (evento.key !== "Escape" || !menu.classList.contains("abierto")) return;
    abrir(false);
    boton.focus();
  });
});
document.addEventListener("click", function (evento) {
  var pestana = evento.target.closest(".pestana");
  if (!pestana) return;
  var id = pestana.dataset.cancha;
  document.querySelectorAll(".pestana").forEach(function (p) {
    p.classList.toggle("activa", p === pestana);
  });
  document.querySelectorAll(".lista-cancha").forEach(function (lista) {
    lista.hidden = lista.dataset.cancha !== id;
  });
});
function moverIndicador(fila, animar) {
  var activa = fila.querySelector(".pildora.activa");
  var indicador = fila.querySelector(".indicador");
  if (!activa || !indicador) return;
  indicador.classList.toggle("animado", animar);
  indicador.style.left = activa.offsetLeft + "px";
  indicador.style.top = activa.offsetTop + "px";
  indicador.style.width = activa.offsetWidth + "px";
  indicador.style.height = activa.offsetHeight + "px";
  // En el celular la fila se desliza: la opción elegida queda a la vista, en el centro
  fila.scrollTo({
    left: activa.offsetLeft - (fila.clientWidth - activa.offsetWidth) / 2,
    behavior: animar ? "smooth" : "auto"
  });
}
 
// "Otra fecha": va a la misma página con el día elegido en el calendario
document.addEventListener("change", function (evento) {
  if (!evento.target.matches("[data-otra-fecha]") || !evento.target.value) return;
  var url = new URL(location.href);
  url.searchParams.set("fecha", evento.target.value);
  location.href = url;
});
function soltarCalendario() {
  var otra = document.querySelector(".otra-fecha.activa");
  if (!otra) return;
  otra.classList.remove("activa");
  otra.querySelector("span").textContent = "Otra fecha";
}

var filasPildoras = document.querySelectorAll(".pildoras");
var ultimoPedido = 0;
 
filasPildoras.forEach(function (fila) {
  moverIndicador(fila, false);
 
  fila.addEventListener("click", async function (evento) {
    var link = evento.target.closest(".pildora");
    if (!link || link.classList.contains("activa")) return;
    evento.preventDefault();
 
    // Marca la opción elegida y desliza el indicador
    var anterior = fila.querySelector(".pildora.activa");
    if (anterior) anterior.classList.remove("activa");   // no hay si la fecha salió del calendario
    if (fila.dataset.param === "fecha") soltarCalendario();
    link.classList.add("activa");
    moverIndicador(fila, true);
 
    // Actualiza los links de las otras filas con el valor elegido
    var param = fila.dataset.param;
    var valor = new URL(link.href).searchParams.get(param);
    filasPildoras.forEach(function (otra) {
      if (otra === fila) return;
      otra.querySelectorAll(".pildora").forEach(function (a) {
        var url = new URL(a.href);
        url.searchParams.set(param, valor);
        a.href = url;
      });
    });
 
    // Refleja la elección en la URL sin recargar
    history.replaceState(null, "", link.href);
 
    // Pide la página y reemplaza solo la zona indicada en data-zona
    // (por defecto, #zona-horarios)
    var selector = fila.dataset.zona || "#zona-horarios";
    var zona = document.querySelector(selector);
    var pedido = ++ultimoPedido;
    var aviso = setTimeout(function () { zona.classList.add("cargando"); }, 200);
    try {
      var respuesta = await fetch(link.href);
      var html = await respuesta.text();
      if (pedido !== ultimoPedido) return;  // hubo otra selección más reciente
      var nuevo = new DOMParser().parseFromString(html, "text/html");
      zona.replaceWith(nuevo.querySelector(selector));
      separarCelulares();   // por si la zona nueva trae un campo de celular
    } catch (error) {
      window.location.href = link.href;     // si falla, recarga normal
    } finally {
      clearTimeout(aviso);
    }
  });
});
 
window.addEventListener("resize", function () {
  filasPildoras.forEach(function (fila) { moverIndicador(fila, false); });
});
 
document.querySelectorAll(".cuenta-regresiva").forEach(function (caja) {
  var vence = new Date(caja.dataset.vence);
  var reloj;
  function actualizar() {
    var resto = Math.floor((vence - new Date()) / 1000);
    if (resto <= 0) {
      clearInterval(reloj);
      caja.textContent = "Se venció el plazo";
      if (resto > -5) setTimeout(function () { location.reload(); }, 2000);
      return;
    }
    var horas = Math.floor(resto / 3600);
    var min = Math.floor(resto % 3600 / 60);
    var seg = String(resto % 60).padStart(2, "0");
    // Con más de una hora: 2:05:09. Con menos: 5:09
    if (horas) min = horas + ":" + String(min).padStart(2, "0");
    caja.textContent = "⏱ " + min + ":" + seg;
  }
  reloj = setInterval(actualizar, 1000);
  actualizar();
});
var ticketPendiente = document.querySelector('.ticket[data-estado="PENDIENTE_SENA"]');
if (ticketPendiente) {
  setInterval(async function () {
    var respuesta = await fetch(ticketPendiente.dataset.urlEstado);
    var datos = await respuesta.json();
    if (datos.estado !== ticketPendiente.dataset.estado) {
      // ?ok=1 activa la animación de confirmación
      location.replace(location.pathname + (datos.estado === "CANCELADO" ? "" : "?ok=1"));
    }
  }, 15000);
}
document.addEventListener("click", function (evento) {
  var boton = evento.target.closest("[data-dialogo]");
  if (boton) document.getElementById(boton.dataset.dialogo).showModal();
 
  var cerrar = evento.target.closest("[data-cerrar]");
  if (cerrar) cerrar.closest("dialog").close();
 
  // Un clic en el fondo tiene como target al propio <dialog>
  if (evento.target.tagName === "DIALOG") evento.target.close();
});
var aAbrir = document.querySelector("[data-abrir]");
if (aAbrir) {
  var ventana = document.getElementById(aAbrir.dataset.abrir);
  if (ventana) ventana.showModal();
}
 
document.addEventListener("click", function (evento) {
  var celda = evento.target.closest("[data-nuevo]");
  if (!celda) return;
  // Se busca en cada clic porque el diálogo cambia al reemplazar la zona
  var dialogoNuevo = document.getElementById("nuevo-turno");
  var formNuevo = dialogoNuevo.querySelector("form");
  formNuevo.reset();
  formNuevo.cancha_id.value = celda.dataset.cancha;
  formNuevo.hora.value = celda.dataset.hora;
  document.getElementById("nuevo-titulo").textContent =
    celda.dataset.canchaNombre + " · " + celda.dataset.hora + " hs";
  dialogoNuevo.showModal();
  formNuevo.nombre.focus();
});
// Al volver con "atrás", el navegador puede mostrar una copia desactualizada
window.addEventListener("pageshow", function (evento) {
  if (evento.persisted && document.querySelector(".cesped, .ticket")) location.reload();
});

// Celulares: 10 números separados mientras se escriben, 264 418 2527 (o 11 2345 6789).
// Si la persona pone 54, 9 o 0 adelante se ve en pantalla, pero no cuenta para el tope;
// el servidor lo descarta en limpiar_telefono.
function partirCelular(texto) {
  var d = texto.replace(/\D/g, "");
  var pais = d.startsWith("54") ? "54" : "";
  var resto = d.slice(pais.length);
  var extra = /^[09]/.test(resto) ? resto[0] : "";
  return { pais: pais, extra: extra, numero: resto.slice(extra.length) };
}
function separarCelular(c) {
  var corte = c.numero.startsWith("11") ? 2 : 3;
  return [c.pais, c.extra, c.numero.slice(0, corte), c.numero.slice(corte, 6), c.numero.slice(6)]
    .filter(Boolean).join(" ");
}
// Pegado o autocompletado: deja solo los 10 números
function limpiarCelular(texto) {
  var d = partirCelular(texto).numero;
  return d.length === 12 ? d.replace(/^(\d{2,4}?)15/, "$1") : d;
}
var relojAviso;
function avisarCelularLargo(campo) {
  var aviso = campo.parentElement.querySelector(".aviso-celular");
  if (!aviso) {
    aviso = document.createElement("small");
    aviso.className = "aviso-celular";
    aviso.textContent = "Son 10 números, sin 0 ni 15.";
    campo.insertAdjacentElement("afterend", aviso);
  }
  campo.classList.remove("celular-largo");
  void campo.offsetWidth;   // obliga a redibujar, para que la animación se repita
  campo.classList.add("celular-largo");
  clearTimeout(relojAviso);
  relojAviso = setTimeout(function () { quitarAvisoCelular(campo); }, 3000);
}
function quitarAvisoCelular(campo) {
  campo.classList.remove("celular-largo");
  var aviso = campo.parentElement.querySelector(".aviso-celular");
  if (aviso) aviso.remove();
}
document.addEventListener("input", function (evento) {
  var campo = evento.target;
  if (campo.type !== "tel") return;
  // Cuenta los dígitos después del cursor para dejarlo en el mismo lugar
  var despues = campo.value.slice(campo.selectionStart).replace(/\D/g, "").length;
  var tipo = evento.inputType || "";
  var tecleado = tipo.startsWith("delete") || tipo === "insertCompositionText"
    || (tipo === "insertText" && (evento.data || "").length <= 1);
  var c = partirCelular(tecleado ? campo.value : limpiarCelular(campo.value));
  if (c.numero.length > 10) {
    campo.value = campo.dataset.previo || "";   // vuelve a lo que había
    avisarCelularLargo(campo);
  } else {
    campo.value = separarCelular(c);
    quitarAvisoCelular(campo);
    // Al completar un grupo ya deja el espacio, así el número siguiente no salta
    var largo = c.numero.length;
    var completo = largo ? largo === 6 || largo === (c.numero.startsWith("11") ? 2 : 3)
                         : c.pais || c.extra;
    if (tipo.startsWith("insert") && !despues && completo) {
      campo.value += " ";
      campo.dataset.previo = campo.value;
      return;
    }
  }
  campo.dataset.previo = campo.value;
  var pos = campo.value.length;
  while (despues > 0 && pos > 0) if (/\d/.test(campo.value[--pos])) despues--;
  if (campo.value[pos - 1] === " ") pos--;   // antes del espacio, para poder borrar
  campo.setSelectionRange(pos, pos);
});
function separarCelulares() {
  document.querySelectorAll('input[type="tel"]').forEach(function (campo) {
    campo.value = separarCelular(partirCelular(limpiarCelular(campo.value)));
    campo.dataset.previo = campo.value;
  });
}
separarCelulares();
