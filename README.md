# Fútbol Argentino para Home Assistant

Integración personalizada para Home Assistant (compatible con **Marketplace (ex HACS)**) orientada al seguimiento completo del Fútbol Argentino.

## Características principales

* **Sin API Key ni suscripciones:** Configuración guiada por UI (`ConfigFlow` + `OptionsFlow`).
* **Competencias incluidas:**
  * Liga Profesional de Fútbol (`arg.1`)
  * Copa Argentina (`arg.copa`)
  * Primera Nacional (`arg.2`)
  * Copa Libertadores (`conmebol.libertadores`) y Copa Sudamericana (`conmebol.sudamericana`), con filtro opcional de cruces con clubes argentinos.
* **Caché persistente configurable por endpoint:** Por defecto utiliza **24 horas (86.400 s)** para preservar requests y sobrevivir reinicios de Home Assistant. Cada endpoint (`live`, `week`, `standings`, `team_schedule`, `teams`) puede ajustarse luego en segundos desde **Configurar**.
* **Seguimiento multi-equipo:** Creá dispositivos independientes para uno o varios clubes con sensores de partido, timestamp de próximo encuentro, posición, día de partido, en vivo, detección de clásicos y calendario nativo.
* **Caché local de escudos:** Descarga los escudos una única vez en `frontend/crests/` y los sirve desde Home Assistant.
* **Tabla Anual y Promedios:** Calcula la Tabla Anual (Apertura + Clausura) y los Promedios AFA de las últimas 3 temporadas en Primera División con zonas coloreadas.
* **Eventos en vivo y Blueprints:** Emite `futbol_argentino_goal`, `futbol_argentino_kickoff`, `futbol_argentino_halftime`, `futbol_argentino_fulltime` y `futbol_argentino_red_card` en el Bus de Eventos de Home Assistant.
* **4 Custom Lovelace Cards incluidas y auto-registradas:**
  * `custom:futbol-argentino-week-card` (Encuentros de la semana)
  * `custom:futbol-argentino-team-card` (Card por equipo — completo y compacto)
  * `custom:futbol-argentino-league-card` (Card por campeonato — Posiciones, Tabla Anual, Promedios y Semana)
  * `custom:futbol-argentino-match-center-card` (Match Center en vivo)

## Instalación vía Marketplace (ex HACS)

1. En Home Assistant, abrir **Marketplace (ex HACS)** y buscar **Fútbol Argentino**.
2. Hacer clic en **Descargar** y reiniciar Home Assistant.
3. Ir a **Ajustes → Dispositivos y servicios → Añadir integración → Fútbol Argentino**.

<details>
<summary>Instalación manual como Repositorio Personalizado (si aún no aparece en la búsqueda)</summary>

1. Ir a **Marketplace (ex HACS) → ⋮ → Repositorios personalizados**.
2. Agregar `https://github.com/martinrevert/ha-futbol-argentino` con tipo **Integración**.
3. Buscar **Fútbol Argentino**, hacer clic en **Descargar** y reiniciar Home Assistant.
</details>

## Ejemplo de uso de Cards en Lovelace

Las tarjetas aparecen directamente en el selector visual (**Añadir tarjeta**) o pueden declararse en YAML:

```yaml
type: custom:futbol-argentino-week-card
title: Encuentros de la Semana
no_spoilers_entity: switch.futbol_argentino_modo_sin_spoilers
```

```yaml
type: custom:futbol-argentino-team-card
entity: sensor.equipo_boca_juniors_partido
compact: false
no_spoilers_entity: switch.futbol_argentino_modo_sin_spoilers
```

```yaml
type: custom:futbol-argentino-league-card
standings_entity: sensor.torneo_liga_profesional_de_futbol_tabla_de_posiciones
week_entity: sensor.torneo_liga_profesional_de_futbol_encuentros_de_la_semana
```

## Blueprints para Automatizaciones Personalizadas

El repositorio incluye dos **Blueprints** listos para usar en `blueprints/automation/`:

1. **`alerta_pre_partido.yaml` (Fútbol Argentino — Alerta Pre-Partido):** avisa con anticipación antes del inicio de un partido usando el calendario nativo del equipo o torneo.
2. **`celebracion_gol.yaml` (Fútbol Argentino — Celebración de Gol):** reacciona automáticamente al evento `futbol_argentino_goal` para parpadear luces, enviar notificaciones o anunciar el gol por parlantes (TTS).

### Paso 1 — Importar los Blueprints

1. En Home Assistant, ir a **Ajustes → Automatizaciones y escenas → Blueprints**.
2. Hacer clic en **Importar Blueprint**.
3. Pegar la URL del archivo `.yaml` correspondiente desde este repositorio en GitHub (`blueprints/automation/alerta_pre_partido.yaml` y `blueprints/automation/celebracion_gol.yaml`) y confirmar **Vista previa → Importar**.

### Paso 2 — Crear una automatización personalizada

1. Desde la pestaña **Blueprints**, hacé clic sobre el Blueprint que querés usar (se abrirá un formulario para crear una automatización nueva).
2. Completá los campos según el caso:
   * **En Alerta Pre-Partido:**
     * **Calendario del equipo o torneo:** elegí una entidad `calendar.*` creada por *Fútbol Argentino*.
     * **Minutos de anticipación:** entre `5` y `180` minutos antes del horario de inicio.
   * **En Celebración de Gol:**
     * **Solo equipos seguidos:** activado para reaccionar únicamente cuando juega alguno de tus clubes seguidos.
     * **Filtrar por equipo que anotó:** desplegable con los clubes argentinos (o *"Todos los equipos"* para cualquier gol del partido).
     * **Luces a parpadear y cantidad de destellos (opcional):** elegí una o varias entidades, áreas o dispositivos de luz; por defecto realiza **5 destellos** (restaurando el estado previo al terminar) en simultáneo con las notificaciones.
     * **Switch de Modo Sin Spoilers (opcional):** si seleccionás `switch.futbol_argentino_modo_sin_spoilers`, los avisos de gol se silencian automáticamente cuando ese interruptor está encendido.
3. **Elegir cómo recibir las notificaciones (sin escribir nombres técnicos):**
   Ambos Blueprints ofrecen 4 opciones combinables:
   * **Teléfonos / Tablets (App Home Assistant):** desplegable con tus dispositivos que tienen la Companion App (envía título y mensaje prearmados automáticamente).
   * **Entidades de notificación (`notify.*`):** desplegable con todas las entidades del dominio `notify` vigentes en tu Home Assistant.
   * **Notificación en el panel lateral:** interruptor para mostrar el aviso en la barra lateral de Home Assistant.
   * **Otros servicios de notificación vigentes (Telegram, WhatsApp, TTS, grupos `notify.*`, etc.):** tocá **"+ Añadir acción"** para elegir cualquier servicio o parlante instalado en tu instancia. En los campos de mensaje podés usar las variables automáticas:
     * En *Alerta Pre-Partido*: `{{ alert_title }}` y `{{ alert_message }}`.
     * En *Celebración de Gol*: `{{ goal_title }}` y `{{ goal_message }}`.
4. Presioná **Guardar** y asignale un nombre descriptivo a tu automatización (por ejemplo, *"Alerta Pre-Partido — Boca Juniors"*).

> **Importante:** En Home Assistant, un **Blueprint** es una plantilla reutilizable. Si volvés a abrirlo desde la pestaña **Blueprints**, siempre aparecerá vacío para crear una automatización *nueva*. Para ver, modificar o borrar tus automatizaciones ya guardadas, entrá a **Ajustes → Automatizaciones y escenas → Automatizaciones**.

> **Sondeo inteligente en vivo:** Aunque el caché en reposo es de 24 horas (`86400 s`), la integración despierta automáticamente 5 minutos antes de cada partido y consulta el marcador cada **60 segundos** (o menos si configuraste un TTL menor) mientras hay encuentros en curso, sin que tengas que cambiar nada. Al finalizar el partido vuelve automáticamente a modo ahorro de requests.

## Acciones (Servicios) disponibles

| Acción | Descripción |
| --- | --- |
| `futbol_argentino.refresh` | Fuerza una actualización inmediata de torneos y equipos (con opción `invalidate_cache`). |
| `futbol_argentino.clear_cache` | Elimina entradas del caché persistente en disco (todas o filtradas por `prefix`). |
| `futbol_argentino.set_endpoint_ttl` | Modifica en caliente el TTL (en segundos) de un tipo de endpoint (`scoreboard_live`, `scoreboard_week`, `standings`, `team_schedule`, `teams`). |
| `futbol_argentino.get_weekly_digest` | Devuelve una respuesta estructurada (`response_variable`) con el resumen semanal de partidos de equipos y torneos seguidos. |

## Solución de problemas

* **Las tarjetas personalizadas no aparecen en el selector visual:** Verificá que Home Assistant haya sido reiniciado luego de instalar o actualizar la integración y recargá la caché del navegador (`Ctrl + F5`).
* **Los horarios de los partidos no coinciden con tu país:** Todos los horarios se adaptan automáticamente a la zona horaria configurada en **Ajustes → Sistema → General → Zona horaria** de tu Home Assistant, sin configuración adicional.
* **No llegan notificaciones de goles en tiempo real:** Verificá que la opción **Emitir eventos al Bus de HA** esté activada en **Configurar**, que el **Modo sin spoilers** no esté encendido en tu automatización y, si querés mayor frecuencia que el sondeo automático de `60 s` durante partidos, podés bajar el TTL de *marcador en vivo* hasta `30 s`.
* **Quiero cambiar torneos o equipos sin perder historial:** Usá **Ajustes → Dispositivos y servicios → Fútbol Argentino → Configurar** (o **⋮ → Reconfigurar**). Los dispositivos de equipos o torneos desmarcados se limpian automáticamente.

## Limitaciones conocidas

* La integración utiliza sondeo en la nube (`cloud_polling`), con actualización automática cada `60 s` durante partidos en vivo (ajustable hasta un mínimo de `30 s` en *marcador en vivo*).
* Las competencias de eliminación directa sin fase de grupos (como Copa Argentina) no disponen de tabla de posiciones; su entidad de posiciones permanece en estado desconocido.
* Requiere Home Assistant `2026.8.0` o superior.

## Desinstalación

1. Ir a **Ajustes → Dispositivos y servicios → Fútbol Argentino → ⋮ → Eliminar** (esto borra automáticamente las entidades, dispositivos y el archivo de caché persistente en `.storage`).
2. Opcionalmente, eliminar las automatizaciones creadas a partir de los Blueprints y quitar el repositorio desde **Marketplace (ex HACS)**.

---

## Aviso Legal y Marcas Registradas

Este proyecto es una integración comunitaria no oficial para Home Assistant y no posee afiliación, patrocinio ni respaldo de ninguna entidad deportiva. **AFA**, **CONMEBOL** y sus respectivos nombres, escudos y logos son propiedad de la **Asociación del Fútbol Argentino** y de la **Confederación Sudamericana de Fútbol**.
