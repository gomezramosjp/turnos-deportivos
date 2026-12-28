// Módulos del panel: se abren al tocarlos, y al abrir uno se cierra el otro
var botonesModulo = document.querySelectorAll("button.abrir");
botonesModulo.forEach(function (boton) {
  boton.addEventListener("click", function () {
    var abrir = boton.getAttribute("aria-expanded") === "false";
    botonesModulo.forEach(function (otro) {
      var abierto = otro === boton && abrir;
      otro.setAttribute("aria-expanded", abierto);
      otro.closest(".modulo").classList.toggle("abierto", abierto);
    });
  });
});
