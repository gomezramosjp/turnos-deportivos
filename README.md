# Jugá de Local: turnos para complejos deportivos

Plataforma web para reservar canchas de fútbol 5, fútbol 7 o pádel. Cada complejo tiene su propia página y sus datos separados. El cliente elige día y horario desde el celular y paga la seña con Mercado Pago. El dueño del complejo maneja la agenda, los cobros y las métricas desde un panel.

**[Ver la demo](https://turnos-deportivos.onrender.com/complejo-demo/)** (los pagos están en modo de prueba) · [Portada](https://turnos-deportivos.onrender.com)

| Reserva | Seña con Mercado Pago |
|---|---|
| ![Reserva](docs/capturas/reserva.png) | ![Turno apartado, con la cuenta regresiva para pagar la seña](docs/capturas/ticket.png) |
| **Agenda** | **Métricas** |
| ![Agenda](docs/capturas/agenda.png) | ![Métricas](docs/capturas/metricas.png) |

## Funcionalidades

**Para el cliente**
- Reserva sin registrarse: elige tipo de cancha, día y horario, y el sistema le asigna una cancha libre.
- Seña online con Mercado Pago. Si no paga dentro del plazo, el turno se libera.
- Código de reserva para consultar el turno, moverlo a otro horario sin perder la seña o cancelarlo mientras no esté señado.
- Dirección del complejo con link al mapa, y aviso por WhatsApp.
- Aviso de para qué se usan su nombre y su celular, antes de reservar.

**Para el administrador**
- Panel de inicio con los turnos del día, agrupado por módulos.
- Agenda diaria por tipo de cancha, con el estado de cada turno, buscador y carga manual.
- Registro de señas y pagos parciales.
- Plazo para pagar la seña, y cuántas veces y hasta cuándo se puede mover un turno, configurables desde el panel.
- Dirección y aviso del complejo, que el jugador ve en su turno.
- Turnos fijos semanales, que se cargan solos en la agenda.
- Tipos de cancha con precio diferenciado para las horas con luz.
- Precios especiales por día y horario.
- Canchas y horarios de atención configurables, con días especiales para feriados y cierres.
- Métricas del complejo, con informe mensual en PDF y planilla de Excel.
- Usuarios para los empleados, que ven solo la agenda y los turnos fijos.
- Código QR para compartir la página de reservas.

## Tecnologías

- **Backend:** Python, Flask, SQLAlchemy y Flask-Migrate (Alembic)
- **Base de datos:** PostgreSQL
- **Frontend:** Jinja2, Pico.css, CSS propio y JavaScript sin frameworks
- **Pagos:** Mercado Pago (Checkout Pro, con la cuenta de cada complejo conectada por OAuth)
- **Tests:** pytest
- **Deploy:** Render, con Gunicorn, y base de datos en Neon

## Decisiones técnicas

- **Varios complejos en una sola instalación.** Cada uno entra por su dirección (`/complejo-demo/`), y las consultas del panel se limitan al complejo del usuario. Un grupo de tests comprueba que un dueño no pueda ver ni tocar lo de otro.
- **Sin reservas dobles.** Un índice único parcial en PostgreSQL (cancha, fecha y hora, sin contar los cancelados) impide que dos personas ocupen el mismo turno, aunque confirmen a la vez. Si una cancha se ocupa en ese instante, la app prueba con la siguiente libre del mismo tipo.
- **Pagos verificados.** La app nunca confía en el aviso que llega: consulta el pago a la API de Mercado Pago antes de marcar un turno como señado. Si ya hay un link sin pagar, lo reutiliza para no cobrar dos veces.
- **Precio guardado en el turno.** Cambiar las tarifas no modifica las reservas ya hechas.
- **Rápida con mucho historial.** Tres índices en la tabla de turnos evitan recorrerla entera en cada carga. En una prueba local con 165.000 turnos, armar la agenda bajó de 290 ms a 20 ms.
- **Seguridad.** Contraseñas hasheadas, protección CSRF en los formularios y límite de intentos por IP en el login y en las reservas.

## Cómo correrlo en local

Necesitás Python 3.13 o superior y PostgreSQL. Los comandos son para PowerShell.

```powershell
git clone https://github.com/gomezramosjp/turnos-deportivos.git
cd turnos-deportivos

python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt

createdb -U postgres futbol5
copy .env.example .env
```

Completá el `.env` con tu clave de PostgreSQL y una `SECRET_KEY` (podés generarla con `python -c "import secrets; print(secrets.token_hex(32))"`). Después creá las tablas y un administrador, y levantá la app:

```powershell
flask --app app db upgrade
flask --app app crear-admin tu_usuario
flask --app app run --debug
```

La página de reservas queda en `http://localhost:5000/complejo-demo/` y el panel en `http://localhost:5000/admin`. Para que aparezcan horarios, cargá primero en el panel un tipo de cancha, una cancha y los horarios de atención.

Para probar la seña online, conectá una cuenta de prueba de Mercado Pago con `flask --app app conectar-mp complejo-demo`, que te pide su Access Token. El resto funciona sin ella.

Para sumar otro complejo:

```powershell
flask --app app crear-complejo "La Redonda" la-redonda
flask --app app crear-admin otro_usuario --complejo la-redonda
```

## Tests

Usan una base aparte, que se vacía en cada corrida. La dirección va en `TEST_DATABASE_URL`, dentro del `.env`.

```powershell
pip install -r requirements-dev.txt
createdb -U postgres futbol5_test
python -m pytest
```

Cubren la asignación de canchas sin turnos repetidos, el vencimiento de la seña, los pagos (con un Mercado Pago simulado), los turnos fijos, los cambios de horario, los precios y días especiales, los permisos de los empleados y la separación entre complejos.

## Autor

**Juan Pablo Gómez Ramos**, estudiante de la Licenciatura en Sistemas de Información (UNSJ, San Juan, Argentina). [LinkedIn](https://www.linkedin.com/in/jpgramos/)

## Licencia

© 2026 Juan Pablo Gómez Ramos. Todos los derechos reservados. El código se publica como muestra de portfolio y no se permite su uso comercial sin autorización.
