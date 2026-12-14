/**
 * Fútbol Argentino - Custom Lovelace Cards (ES Module sin dependencias externas)
 * Incluye:
 *  - custom:futbol-argentino-week-card
 *  - custom:futbol-argentino-team-card
 *  - custom:futbol-argentino-league-card
 *  - custom:futbol-argentino-match-center-card
 */

const CARD_VERSION = "1.0.3"; // x-release-please-version

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const HEX_COLOR_RE = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

function sanitizeHexColor(value, fallback = null) {
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (HEX_COLOR_RE.test(trimmed)) {
      if (trimmed.length === 4) {
        return `#${trimmed[1]}${trimmed[1]}${trimmed[2]}${trimmed[2]}${trimmed[3]}${trimmed[3]}`;
      }
      return trimmed;
    }
  }
  return fallback;
}

function safeNum(value, fallback = 0) {
  const num = Number(value);
  return Number.isFinite(num) ? num : fallback;
}

function sanitizeImageUrl(value) {
  if (typeof value !== "string") return "";
  const trimmed = value.trim();
  if (
    trimmed.startsWith("/") ||
    trimmed.startsWith("https://") ||
    trimmed.startsWith("http://")
  ) {
    return escapeHtml(trimmed);
  }
  return "";
}

function resolveTimeZone(hass) {
  return (
    hass?.config?.time_zone ||
    Intl.DateTimeFormat().resolvedOptions().timeZone ||
    "UTC"
  );
}

function resolveLocale(hass) {
  return hass?.locale?.language || "es-AR";
}

function formatDayHeader(isoStr, hass) {
  if (!isoStr) return "Sin fecha";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return "Sin fecha";
  const tz = resolveTimeZone(hass);
  const locale = resolveLocale(hass);
  const fmt = new Intl.DateTimeFormat(locale, {
    timeZone: tz,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const now = new Date();
  const tomorrow = new Date(now.getTime() + 86400000);
  const targetKey = fmt.format(dt);
  if (targetKey === fmt.format(now)) return `Hoy • ${targetKey}`;
  if (targetKey === fmt.format(tomorrow)) return `Mañana • ${targetKey}`;
  const label = new Intl.DateTimeFormat(locale, {
    timeZone: tz,
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
  }).format(dt);
  return label.charAt(0).toUpperCase() + label.slice(1);
}

function formatLocalTime(isoStr, hass) {
  if (!isoStr) return "--:--";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return "--:--";
  const tz = resolveTimeZone(hass);
  const locale = resolveLocale(hass);
  return new Intl.DateTimeFormat(locale, {
    timeZone: tz,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(dt);
}

function formatCountdown(isoStr) {
  if (!isoStr) return "";
  const dt = new Date(isoStr);
  const diff = dt.getTime() - Date.now();
  if (Number.isNaN(diff) || diff <= 0) return "";
  const mins = Math.floor(diff / 60000);
  const days = Math.floor(mins / 1440);
  const hrs = Math.floor((mins % 1440) / 60);
  const remMins = mins % 60;
  if (days > 0) return `En ${days}d ${hrs}h`;
  if (hrs > 0) return `En ${hrs}h ${remMins}m`;
  return `En ${remMins}m`;
}

function isSpoilerProtected(hass, config) {
  const sw =
    config?.no_spoilers_entity || "switch.futbol_argentino_modo_sin_spoilers";
  return hass?.states?.[sw]?.state === "on";
}

function discoverTeamSensors(hass) {
  if (!hass?.states) return [];
  return Object.values(hass.states).filter(
    (st) =>
      st.entity_id.startsWith("sensor.") &&
      st.attributes?.team_id !== undefined &&
      "match" in (st.attributes || {})
  );
}

function discoverWeekSensors(hass) {
  if (!hass?.states) return [];
  return Object.values(hass.states).filter(
    (st) =>
      st.entity_id.startsWith("sensor.") &&
      Array.isArray(st.attributes?.week_matches)
  );
}

function discoverStandingsSensors(hass) {
  if (!hass?.states) return [];
  return Object.values(hass.states).filter(
    (st) =>
      st.entity_id.startsWith("sensor.") &&
      Array.isArray(st.attributes?.groups)
  );
}

const BASE_STYLES = `
  :host { display: block; }
  ha-card {
    overflow: hidden;
    border-radius: var(--ha-card-border-radius, 14px);
    color: var(--primary-text-color);
  }
  .fa-wrap { padding: 14px 16px; font-family: var(--paper-font-body1_-_font-family, inherit); }
  .fa-header {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; margin-bottom: 12px;
  }
  .fa-title { font-size: 1.05rem; font-weight: 700; letter-spacing: -0.01em; }
  .fa-sub { font-size: 0.78rem; color: var(--secondary-text-color); }
  .fa-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
  .fa-pill {
    border: 1px solid var(--divider-color, rgba(128,128,128,0.25));
    background: transparent;
    color: var(--primary-text-color);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 0.76rem;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  .fa-pill.active {
    background: var(--primary-color, #03a9f4);
    border-color: var(--primary-color, #03a9f4);
    color: #fff;
    font-weight: 600;
  }
  .fa-day-hdr {
    font-size: 0.76rem; font-weight: 700; text-transform: uppercase;
    color: var(--secondary-text-color); letter-spacing: 0.04em;
    margin: 12px 0 6px; padding-bottom: 4px;
    border-bottom: 1px solid var(--divider-color, rgba(128,128,128,0.18));
  }
  .fa-match-row {
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    gap: 8px;
    padding: 8px 6px;
    border-radius: 10px;
    transition: background 0.15s ease;
  }
  .fa-match-row:hover { background: rgba(128,128,128,0.08); }
  .fa-match-row.followed {
    background: rgba(3, 169, 244, 0.09);
    border-left: 3px solid var(--primary-color, #03a9f4);
  }
  .fa-side { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .fa-side.home { justify-content: flex-end; text-align: right; }
  .fa-side.away { justify-content: flex-start; text-align: left; }
  .fa-tname {
    font-size: 0.86rem; font-weight: 600;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .fa-crest { width: 22px; height: 22px; object-fit: contain; flex-shrink: 0; }
  .fa-crest-lg { width: 42px; height: 42px; object-fit: contain; }
  .fa-center {
    display: flex; flex-direction: column; align-items: center;
    min-width: 72px; text-align: center;
  }
  .fa-score { font-size: 0.96rem; font-weight: 800; font-variant-numeric: tabular-nums; }
  .fa-time { font-size: 0.82rem; font-weight: 700; color: var(--primary-text-color); }
  .fa-meta { font-size: 0.68rem; color: var(--secondary-text-color); margin-top: 2px; }
  .fa-badge {
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 0.65rem; font-weight: 700; padding: 2px 6px;
    border-radius: 999px; text-transform: uppercase;
  }
  .fa-badge.live { background: #d32f2f; color: #fff; }
  .fa-badge.derby { background: #ff9800; color: #111; margin-top: 3px; }
  .fa-dot {
    width: 6px; height: 6px; border-radius: 50%; background: #fff;
    animation: faPulse 1.2s infinite;
  }
  @keyframes faPulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }
  .fa-spoiler {
    cursor: pointer; filter: blur(5px); user-select: none; transition: filter 0.2s;
  }
  .fa-spoiler.revealed { filter: none; }
  .fa-empty { text-align: center; padding: 20px 8px; color: var(--secondary-text-color); font-size: 0.88rem; }
  .fa-form { display: inline-flex; gap: 4px; }
  .fa-f {
    width: 20px; height: 20px; border-radius: 6px; font-size: 0.7rem; font-weight: 800;
    display: inline-flex; align-items: center; justify-content: center; color: #fff;
  }
  .fa-f.G { background: #2e7d32; }
  .fa-f.E { background: #ed6c02; }
  .fa-f.P { background: #c62828; }
`;

/* ============================================================================
 * 1. CARD: ENCUENTROS DE LA SEMANA
 * ==========================================================================*/
class FutbolArgentinoWeekCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._filter = "all";
    this._leagueFilter = "all";
    this._revealed = new Set();
  }

  static getConfigElement() {
    return document.createElement("futbol-argentino-week-editor");
  }

  static getStubConfig() {
    return {
      title: "Encuentros de la Semana",
      default_filter: "all",
    };
  }

  setConfig(config) {
    this._config = { ...config };
    this._filter = config.default_filter || "all";
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 5;
  }

  _collectMatches() {
    if (!this._hass) return { matches: [], leagues: [] };
    const entityIds = Array.isArray(this._config.entities) && this._config.entities.length
      ? this._config.entities
      : discoverWeekSensors(this._hass).map((s) => s.entity_id);

    const byId = new Map();
    const leaguesMap = new Map();

    for (const eid of entityIds) {
      const st = this._hass.states[eid];
      const matches = st?.attributes?.week_matches;
      if (!Array.isArray(matches)) continue;
      const slug = st.attributes.league_slug || eid;
      const shortName = st.attributes.short_name || st.attributes.league_name || slug;
      leaguesMap.set(slug, shortName);

      for (const m of matches) {
        if (m && m.match_id && !byId.has(m.match_id)) {
          byId.set(m.match_id, m);
        }
      }
    }
    const sorted = Array.from(byId.values()).sort((a, b) =>
      String(a.date_utc).localeCompare(String(b.date_utc))
    );
    return { matches: sorted, leagues: Array.from(leaguesMap.entries()) };
  }

  _followedTeamIds() {
    const ids = new Set();
    for (const st of discoverTeamSensors(this._hass)) {
      if (st.attributes?.team_id) ids.add(String(st.attributes.team_id));
    }
    return ids;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const { matches, leagues } = this._collectMatches();
    const followed = this._followedTeamIds();
    const spoilersOn = isSpoilerProtected(this._hass, this._config);

    const filtered = matches.filter((m) => {
      if (this._leagueFilter !== "all" && m.league_slug !== this._leagueFilter) {
        return false;
      }
      if (this._filter === "live") return m.state === "in";
      if (this._filter === "followed") {
        return followed.has(String(m.home_team_id)) || followed.has(String(m.away_team_id));
      }
      return true;
    });

    const grouped = new Map();
    for (const m of filtered) {
      const dayKey = formatDayHeader(m.date_utc, this._hass);
      if (!grouped.has(dayKey)) grouped.set(dayKey, []);
      grouped.get(dayKey).push(m);
    }

    const filterBtns = [
      { id: "all", label: `Todos (${matches.length})` },
      { id: "followed", label: "Mis equipos" },
      { id: "live", label: "En vivo" },
    ];

    let bodyHtml = "";
    if (!filtered.length) {
      bodyHtml = `<div class="fa-empty">No hay encuentros para el filtro seleccionado.</div>`;
    } else {
      for (const [dayLabel, items] of grouped.entries()) {
        bodyHtml += `<div class="fa-day-hdr">${escapeHtml(dayLabel)}</div>`;
        for (const m of items) {
          const isFollowed =
            followed.has(String(m.home_team_id)) ||
            followed.has(String(m.away_team_id));
          const isLive = m.state === "in";
          const isPost = m.state === "post";
          const hideScore =
            spoilersOn && (isLive || isPost) && !this._revealed.has(m.match_id);

          let centerTop = "";
          if (isLive || isPost) {
            const scoreStr = `${safeNum(m.home_score)} - ${safeNum(m.away_score)}`;
            centerTop = `<span class="fa-score ${
              hideScore ? "fa-spoiler" : ""
            }" data-mid="${escapeHtml(m.match_id)}" title="${
              hideScore ? "Tocar para revelar marcador" : ""
            }">${escapeHtml(scoreStr)}</span>`;
          } else {
            centerTop = `<span class="fa-time">${escapeHtml(
              formatLocalTime(m.date_utc, this._hass)
            )}</span>`;
          }

          let statusBadge = "";
          if (isLive) {
            statusBadge = `<span class="fa-badge live"><span class="fa-dot"></span>${escapeHtml(
              m.clock_display || "VIVO"
            )}</span>`;
          } else if (isPost) {
            statusBadge = `<span class="fa-meta">Final</span>`;
          } else {
            statusBadge = `<span class="fa-meta">${escapeHtml(
              m.league_name
            )}</span>`;
          }

          const derbyBadge = m.is_derby
            ? `<span class="fa-badge derby">${escapeHtml(m.derby_name)}</span>`
            : "";

          const homeLogo = sanitizeImageUrl(m.home_logo);
          const awayLogo = sanitizeImageUrl(m.away_logo);
          bodyHtml += `
            <div class="fa-match-row ${isFollowed ? "followed" : ""}">
              <div class="fa-side home">
                <span class="fa-tname">${escapeHtml(m.home_team_short)}</span>
                ${
                  homeLogo
                    ? `<img class="fa-crest" src="${homeLogo}" alt="" loading="lazy"/>`
                    : ""
                }
              </div>
              <div class="fa-center">
                ${centerTop}
                ${statusBadge}
                ${derbyBadge}
              </div>
              <div class="fa-side away">
                ${
                  awayLogo
                    ? `<img class="fa-crest" src="${awayLogo}" alt="" loading="lazy"/>`
                    : ""
                }
                <span class="fa-tname">${escapeHtml(m.away_team_short)}</span>
              </div>
            </div>
          `;
        }
      }
    }

    this.shadowRoot.innerHTML = `
      <style>${BASE_STYLES}</style>
      <ha-card>
        <div class="fa-wrap">
          <div class="fa-header">
            <div>
              <div class="fa-title">${escapeHtml(
                this._config.title || "Encuentros de la Semana"
              )}</div>
              <div class="fa-sub">${
                spoilersOn
                  ? "Modo sin spoilers activo (tocá el resultado para ver)"
                  : `Horario local (${escapeHtml(resolveTimeZone(this._hass))})`
              }</div>
            </div>
          </div>
          <div class="fa-pills">
            ${filterBtns
              .map(
                (b) =>
                  `<button class="fa-pill ${
                    this._filter === b.id ? "active" : ""
                  }" data-filter="${b.id}">${escapeHtml(b.label)}</button>`
              )
              .join("")}
            ${
              leagues.length > 1
                ? `<button class="fa-pill ${
                    this._leagueFilter === "all" ? "active" : ""
                  }" data-league="all">Todas las copas</button>` +
                  leagues
                    .map(
                      ([slug, sname]) =>
                        `<button class="fa-pill ${
                          this._leagueFilter === slug ? "active" : ""
                        }" data-league="${escapeHtml(slug)}">${escapeHtml(
                          sname
                        )}</button>`
                    )
                    .join("")
                : ""
            }
          </div>
          ${bodyHtml}
        </div>
      </ha-card>
    `;

    this.shadowRoot.querySelectorAll("[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._filter = btn.getAttribute("data-filter");
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-league]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._leagueFilter = btn.getAttribute("data-league");
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll(".fa-spoiler").forEach((el) => {
      el.addEventListener("click", () => {
        const mid = el.getAttribute("data-mid");
        if (mid) {
          this._revealed.add(mid);
          this._render();
        }
      });
    });
  }
}

/* ============================================================================
 * 2. CARD: POR EQUIPO (COMPLETA Y COMPACTA)
 * ==========================================================================*/
class FutbolArgentinoTeamCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._revealed = false;
  }

  static getConfigElement() {
    return document.createElement("futbol-argentino-team-editor");
  }

  static getStubConfig(hass) {
    const first = discoverTeamSensors(hass)[0];
    return {
      entity: first ? first.entity_id : "",
      compact: false,
      show_events: true,
      show_form: true,
      show_standings: true,
    };
  }

  setConfig(config) {
    this._config = {
      compact: false,
      show_events: true,
      show_form: true,
      show_standings: true,
      ...config,
    };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return this._config.compact ? 2 : 4;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const entityId = this._config.entity;
    const st = entityId ? this._hass.states[entityId] : discoverTeamSensors(this._hass)[0];
    if (!st) {
      this.shadowRoot.innerHTML = `<style>${BASE_STYLES}</style><ha-card><div class="fa-empty">Seleccioná un sensor de equipo (ej. sensor.equipo_..._partido).</div></ha-card>`;
      return;
    }

    const attr = st.attributes || {};
    const m = attr.match;
    const hexAccent = sanitizeHexColor(attr.team_color, null);
    const borderAccent = hexAccent || "var(--primary-color, #03a9f4)";
    const bannerTint = hexAccent ? `${hexAccent}26` : "rgba(3, 169, 244, 0.15)";
    const teamLogo = sanitizeImageUrl(attr.team_logo);
    const spoilersOn = isSpoilerProtected(this._hass, this._config);
    const phase = st.state;
    const hideScore =
      spoilersOn && (phase === "LIVE" || phase === "HT" || phase === "FT") && !this._revealed;

    const form = Array.isArray(attr.recent_form) ? attr.recent_form : [];
    const formHtml = form
      .map((r) => {
        const cls = r === "G" || r === "E" || r === "P" ? r : "";
        return `<span class="fa-f ${cls}">${escapeHtml(r)}</span>`;
      })
      .join("");

    if (this._config.compact) {
      let rightTxt = "Sin fixture";
      if (m) {
        const opp =
          String(m.home_team_id) === String(attr.team_id)
            ? `vs ${m.away_team_short}`
            : `@ ${m.home_team_short}`;
        if (m.state === "pre") {
          rightTxt = `${opp} • ${formatLocalTime(m.date_utc, this._hass)}`;
        } else {
          const sc = `${safeNum(m.home_score)}-${safeNum(m.away_score)}`;
          rightTxt = `${opp} • ${hideScore ? "•••" : sc}`;
        }
      }
      this.shadowRoot.innerHTML = `
        <style>${BASE_STYLES}
          .cmp { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 14px; border-left:4px solid ${borderAccent}; }
          .cmp-left { display:flex; align-items:center; gap:10px; min-width:0; }
        </style>
        <ha-card>
          <div class="cmp">
            <div class="cmp-left">
              ${teamLogo ? `<img class="fa-crest" src="${teamLogo}" alt=""/>` : ""}
              <div>
                <div class="fa-tname">${escapeHtml(attr.team_name || st.entity_id)}</div>
                <div class="fa-sub">${escapeHtml(m ? m.league_name : "Sin torneo activo")}</div>
              </div>
            </div>
            <div class="fa-center" style="align-items:flex-end;">
              <span class="fa-score ${hideScore ? "fa-spoiler" : ""}" id="rev">${escapeHtml(rightTxt)}</span>
              ${phase === "LIVE" ? `<span class="fa-badge live"><span class="fa-dot"></span>${escapeHtml(m?.clock_display || "VIVO")}</span>` : ""}
            </div>
          </div>
        </ha-card>
      `;
      this.shadowRoot.getElementById("rev")?.addEventListener("click", () => {
        this._revealed = true;
        this._render();
      });
      return;
    }

    let matchBlock = `<div class="fa-empty">No hay partidos próximos registrados.</div>`;
    if (m) {
      const countdown = m.state === "pre" ? formatCountdown(m.date_utc) : "";
      const scoreOrTime =
        m.state === "pre"
          ? `<div class="fa-time" style="font-size:1.35rem;">${escapeHtml(formatLocalTime(m.date_utc, this._hass))}</div>
             <div class="fa-sub">${escapeHtml(formatDayHeader(m.date_utc, this._hass))} ${countdown ? "• " + escapeHtml(countdown) : ""}</div>`
          : `<div class="fa-score ${hideScore ? "fa-spoiler" : ""}" id="rev" style="font-size:1.85rem;">${escapeHtml(safeNum(m.home_score))} - ${escapeHtml(safeNum(m.away_score))}</div>
             <div class="fa-sub">${m.state === "in" ? `<span class="fa-badge live"><span class="fa-dot"></span>${escapeHtml(m.clock_display || "VIVO")}</span>` : escapeHtml(m.status_detail || "Finalizado")}</div>`;

      const events = Array.isArray(m.events) ? m.events : [];
      const keyEvents = events.filter((e) => e.is_scoring || e.is_red_card);
      const eventsHtml =
        this._config.show_events && keyEvents.length && !hideScore
          ? `<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--divider-color, rgba(128,128,128,0.2));display:flex;flex-wrap:wrap;gap:6px;">
               ${keyEvents
                 .map(
                   (e) =>
                     `<span class="fa-pill" style="cursor:default;font-size:0.72rem;">${
                       e.is_red_card ? "🟥" : "⚽"
                     } ${escapeHtml(e.minute)} ${escapeHtml(
                       e.player_name || e.text
                     )}</span>`
                 )
                 .join("")}
             </div>`
          : "";

      const homeLogo = sanitizeImageUrl(m.home_logo);
      const awayLogo = sanitizeImageUrl(m.away_logo);
      matchBlock = `
        <div style="display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:10px;padding:10px 0;">
          <div style="display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px;">
            ${homeLogo ? `<img class="fa-crest-lg" src="${homeLogo}" alt=""/>` : ""}
            <span style="font-weight:700;font-size:0.88rem;">${escapeHtml(m.home_team_short)}</span>
          </div>
          <div style="text-align:center;">
            ${scoreOrTime}
            ${m.is_derby ? `<div style="margin-top:4px;"><span class="fa-badge derby">${escapeHtml(m.derby_name)}</span></div>` : ""}
          </div>
          <div style="display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px;">
            ${awayLogo ? `<img class="fa-crest-lg" src="${awayLogo}" alt=""/>` : ""}
            <span style="font-weight:700;font-size:0.88rem;">${escapeHtml(m.away_team_short)}</span>
          </div>
        </div>
        ${m.venue_name ? `<div class="fa-sub" style="text-align:center;">🏟️ ${escapeHtml(m.venue_name)}</div>` : ""}
        ${eventsHtml}
      `;
    }

    const pos = attr.standing;
    const annual = attr.annual_standing;
    const prom = attr.promedio_standing;
    const statsFooter =
      this._config.show_standings && (pos || annual || prom)
        ? `<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;margin-top:10px;padding-top:10px;border-top:1px solid var(--divider-color, rgba(128,128,128,0.2));font-size:0.78rem;">
             ${pos ? `<span>Torneo: <strong>#${escapeHtml(safeNum(pos.rank))}</strong> (${escapeHtml(safeNum(pos.points))} pts)</span>` : ""}
             ${annual ? `<span>Anual: <strong>#${escapeHtml(safeNum(annual.rank))}</strong> (${escapeHtml(safeNum(annual.points))} pts)</span>` : ""}
             ${prom ? `<span>Prom: <strong>${escapeHtml(safeNum(prom.ppg).toFixed(3))}</strong> (#${escapeHtml(safeNum(prom.rank))})</span>` : ""}
           </div>`
        : "";

    this.shadowRoot.innerHTML = `
      <style>${BASE_STYLES}
        .fa-banner {
          background: linear-gradient(135deg, ${bannerTint}, transparent);
          border-bottom: 1px solid var(--divider-color, rgba(128,128,128,0.18));
          padding: 12px 16px;
          display: flex; align-items: center; justify-content: space-between; gap: 8px;
        }
      </style>
      <ha-card>
        <div class="fa-banner">
          <div style="display:flex;align-items:center;gap:10px;">
            ${teamLogo ? `<img class="fa-crest" src="${teamLogo}" alt=""/>` : ""}
            <div>
              <div class="fa-title">${escapeHtml(attr.team_name || st.entity_id)}</div>
              <div class="fa-sub">${escapeHtml(m ? m.league_name : "Fútbol Argentino")}</div>
            </div>
          </div>
          ${this._config.show_form && form.length ? `<div class="fa-form">${formHtml}</div>` : ""}
        </div>
        <div class="fa-wrap">
          ${matchBlock}
          ${statsFooter}
        </div>
      </ha-card>
    `;

    this.shadowRoot.getElementById("rev")?.addEventListener("click", () => {
      this._revealed = true;
      this._render();
    });
  }
}

/* ============================================================================
 * 3. CARD: POR CAMPEONATO (POSICIONES, ANUAL, PROMEDIOS Y SEMANA)
 * ==========================================================================*/
class FutbolArgentinoLeagueCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._tab = "standings";
  }

  static getConfigElement() {
    return document.createElement("futbol-argentino-league-editor");
  }

  static getStubConfig(hass) {
    const st = discoverStandingsSensors(hass)[0];
    const wk = discoverWeekSensors(hass)[0];
    return {
      standings_entity: st ? st.entity_id : "",
      week_entity: wk ? wk.entity_id : "",
      default_tab: "standings",
    };
  }

  setConfig(config) {
    this._config = { ...config };
    this._tab = config.default_tab || "standings";
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 6;
  }

  _followedTeamIds() {
    const ids = new Set();
    for (const st of discoverTeamSensors(this._hass)) {
      if (st.attributes?.team_id) ids.add(String(st.attributes.team_id));
    }
    return ids;
  }

  _renderTable(entries, isPromedios = false, followed = new Set()) {
    if (!Array.isArray(entries) || !entries.length) {
      return `<div class="fa-empty">Sin datos disponibles para esta tabla.</div>`;
    }
    const rows = entries
      .map((e) => {
        const isMe = followed.has(String(e.team_id));
        const zColor = sanitizeHexColor(e.zone_color, "transparent");
        const logo = sanitizeImageUrl(e.logo_url);
        const rank = escapeHtml(safeNum(e.rank));
        const played = escapeHtml(safeNum(e.played));
        const won = escapeHtml(safeNum(e.won));
        const drawn = escapeHtml(safeNum(e.drawn));
        const lost = escapeHtml(safeNum(e.lost));
        const points = escapeHtml(safeNum(e.points));
        const gd = safeNum(e.goal_diff);
        const gdDisplay = escapeHtml(gd > 0 ? `+${gd}` : `${gd}`);
        const lastCol = isPromedios
          ? `<strong>${escapeHtml(safeNum(e.ppg).toFixed(3))}</strong>`
          : `<strong>${points}</strong>`;
        return `
          <tr class="${isMe ? "me" : ""}" title="${escapeHtml(e.zone || "")}">
            <td style="border-left:3px solid ${zColor};padding-left:6px;">${rank}</td>
            <td class="club-cell">
              ${logo ? `<img class="fa-crest" style="width:18px;height:18px;" src="${logo}" alt="" loading="lazy"/>` : ""}
              <span>${escapeHtml(e.team_name)}</span>
            </td>
            <td>${played}</td>
            ${isPromedios ? `<td>${points}</td>` : `<td>${won}</td><td>${drawn}</td><td>${lost}</td><td>${gdDisplay}</td>`}
            <td>${lastCol}</td>
          </tr>
        `;
      })
      .join("");

    return `
      <div class="tbl-scroll">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th style="text-align:left;">Equipo</th>
              <th>PJ</th>
              ${isPromedios ? `<th>Pts</th><th>Prom</th>` : `<th>G</th><th>E</th><th>P</th><th>DG</th><th>Pts</th>`}
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const stEntity = this._config.standings_entity
      ? this._hass.states[this._config.standings_entity]
      : discoverStandingsSensors(this._hass)[0];
    const wkEntity = this._config.week_entity
      ? this._hass.states[this._config.week_entity]
      : discoverWeekSensors(this._hass)[0];

    const attr = stEntity?.attributes || {};
    const wkAttr = wkEntity?.attributes || {};
    const followed = this._followedTeamIds();

    const groups = Array.isArray(attr.groups) ? attr.groups : [];
    const annual = Array.isArray(attr.annual_table) ? attr.annual_table : [];
    const promedios = Array.isArray(attr.promedios_table) ? attr.promedios_table : [];
    const weekMatches = Array.isArray(wkAttr.week_matches) ? wkAttr.week_matches : [];

    const tabs = [{ id: "standings", label: "Posiciones" }];
    if (annual.length) tabs.push({ id: "annual", label: "Tabla Anual" });
    if (promedios.length) tabs.push({ id: "promedios", label: "Promedios" });
    if (weekMatches.length) tabs.push({ id: "week", label: "Semana" });

    if (!tabs.some((t) => t.id === this._tab)) {
      this._tab = tabs[0].id;
    }

    let contentHtml = "";
    if (this._tab === "standings") {
      contentHtml = groups.length
        ? groups
            .map(
              (g) =>
                `<div class="fa-day-hdr">${escapeHtml(g.name)}</div>` +
                this._renderTable(g.entries, false, followed)
            )
            .join("")
        : `<div class="fa-empty">Esta competencia no posee tabla de posiciones.</div>`;
    } else if (this._tab === "annual") {
      contentHtml =
        this._renderTable(annual, false, followed) +
        `<div class="legend">
           <span><i style="background:#2e7d32;"></i>Libertadores</span>
           <span><i style="background:#1565c0;"></i>Sudamericana</span>
           <span><i style="background:#c62828;"></i>Descenso</span>
         </div>`;
    } else if (this._tab === "promedios") {
      contentHtml = this._renderTable(promedios, true, followed);
    } else if (this._tab === "week") {
      contentHtml = weekMatches
        .map((m) => {
          const homeLogo = sanitizeImageUrl(m.home_logo);
          const awayLogo = sanitizeImageUrl(m.away_logo);
          const centerScore =
            m.state === "pre"
              ? formatLocalTime(m.date_utc, this._hass)
              : `${safeNum(m.home_score)} - ${safeNum(m.away_score)}`;
          return `
          <div class="fa-match-row">
            <div class="fa-side home">
              <span class="fa-tname">${escapeHtml(m.home_team_short)}</span>
              ${homeLogo ? `<img class="fa-crest" src="${homeLogo}" alt=""/>` : ""}
            </div>
            <div class="fa-center">
              <span class="fa-score">${escapeHtml(centerScore)}</span>
              <span class="fa-meta">${escapeHtml(formatDayHeader(m.date_utc, this._hass))}</span>
            </div>
            <div class="fa-side away">
              ${awayLogo ? `<img class="fa-crest" src="${awayLogo}" alt=""/>` : ""}
              <span class="fa-tname">${escapeHtml(m.away_team_short)}</span>
            </div>
          </div>`;
        })
        .join("");
    }

    this.shadowRoot.innerHTML = `
      <style>${BASE_STYLES}
        .tbl-scroll { overflow-x: auto; }
        table { width: 100%; border-collapse: collapse; font-size: 0.78rem; }
        th, td { padding: 6px 4px; text-align: center; border-bottom: 1px solid var(--divider-color, rgba(128,128,128,0.14)); }
        th { color: var(--secondary-text-color); font-weight: 600; font-size: 0.72rem; }
        .club-cell { display: flex; align-items: center; gap: 6px; text-align: left; white-space: nowrap; }
        tr.me { background: rgba(3, 169, 244, 0.12); font-weight: 700; }
        .legend { display: flex; gap: 12px; flex-wrap: wrap; margin-top: 10px; font-size: 0.72rem; color: var(--secondary-text-color); }
        .legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 4px; vertical-align: middle; }
      </style>
      <ha-card>
        <div class="fa-wrap">
          <div class="fa-header">
            <div>
              <div class="fa-title">${escapeHtml(attr.league_name || wkAttr.league_name || "Campeonato")}</div>
              <div class="fa-sub">${escapeHtml(attr.season_display || wkAttr.season_display || "")}</div>
            </div>
          </div>
          <div class="fa-pills">
            ${tabs
              .map(
                (t) =>
                  `<button class="fa-pill ${
                    this._tab === t.id ? "active" : ""
                  }" data-tab="${t.id}">${escapeHtml(t.label)}</button>`
              )
              .join("")}
          </div>
          ${contentHtml}
        </div>
      </ha-card>
    `;

    this.shadowRoot.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._tab = btn.getAttribute("data-tab");
        this._render();
      });
    });
  }
}

/* ============================================================================
 * 4. CARD: MATCH CENTER EN VIVO
 * ==========================================================================*/
class FutbolArgentinoMatchCenterCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }

  static getStubConfig() {
    return { title: "Match Center" };
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const teamSensors = Array.isArray(this._config.entities) && this._config.entities.length
      ? this._config.entities.map((e) => this._hass.states[e]).filter(Boolean)
      : discoverTeamSensors(this._hass);

    const live = teamSensors.find((s) => s.state === "LIVE" || s.state === "HT");
    const pre = teamSensors
      .filter((s) => s.attributes?.match?.state === "pre")
      .sort((a, b) =>
        String(a.attributes.match.date_utc).localeCompare(
          String(b.attributes.match.date_utc)
        )
      )[0];
    const target = live || pre || teamSensors[0];

    if (!target) {
      this.shadowRoot.innerHTML = `<style>${BASE_STYLES}</style><ha-card><div class="fa-empty">No hay equipos seguidos configurados aún.</div></ha-card>`;
      return;
    }

    const card = document.createElement("futbol-argentino-team-card");
    card.setConfig({
      entity: target.entity_id,
      compact: false,
      show_events: true,
      show_form: true,
      show_standings: true,
      no_spoilers_entity: this._config.no_spoilers_entity,
    });
    card.hass = this._hass;

    this.shadowRoot.innerHTML = "";
    this.shadowRoot.appendChild(card);
  }
}

/* ============================================================================
 * EDITORES VISUALES SIMPLES PARA LOVELACE UI
 * ==========================================================================*/
class BaseSimpleEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    this._render();
  }
  _emit(newConfig) {
    this._config = newConfig;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: newConfig },
        bubbles: true,
        composed: true,
      })
    );
  }
}

class WeekCardEditor extends BaseSimpleEditor {
  _render() {
    if (!this.shadowRoot) return;
    this.shadowRoot.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;padding:8px;">
        <label>Título
          <input id="title" style="width:100%;padding:6px;" value="${escapeHtml(this._config.title || "Encuentros de la Semana")}"/>
        </label>
        <label>Filtro inicial
          <select id="filter" style="width:100%;padding:6px;">
            <option value="all" ${this._config.default_filter === "all" ? "selected" : ""}>Todos</option>
            <option value="followed" ${this._config.default_filter === "followed" ? "selected" : ""}>Mis equipos</option>
            <option value="live" ${this._config.default_filter === "live" ? "selected" : ""}>En vivo</option>
          </select>
        </label>
      </div>
    `;
    this.shadowRoot.getElementById("title").addEventListener("change", (e) => {
      this._emit({ ...this._config, title: e.target.value });
    });
    this.shadowRoot.getElementById("filter").addEventListener("change", (e) => {
      this._emit({ ...this._config, default_filter: e.target.value });
    });
  }
}

class TeamCardEditor extends BaseSimpleEditor {
  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const teams = discoverTeamSensors(this._hass);
    this.shadowRoot.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;padding:8px;">
        <label>Entidad del equipo
          <select id="entity" style="width:100%;padding:6px;">
            ${teams
              .map(
                (t) =>
                  `<option value="${escapeHtml(t.entity_id)}" ${
                    this._config.entity === t.entity_id ? "selected" : ""
                  }>${escapeHtml(t.attributes.team_name || t.entity_id)}</option>`
              )
              .join("")}
          </select>
        </label>
        <label style="display:flex;align-items:center;gap:8px;">
          <input type="checkbox" id="compact" ${this._config.compact ? "checked" : ""}/> Modo compacto
        </label>
      </div>
    `;
    this.shadowRoot.getElementById("entity").addEventListener("change", (e) => {
      this._emit({ ...this._config, entity: e.target.value });
    });
    this.shadowRoot.getElementById("compact").addEventListener("change", (e) => {
      this._emit({ ...this._config, compact: e.target.checked });
    });
  }
}

class LeagueCardEditor extends BaseSimpleEditor {
  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const standings = discoverStandingsSensors(this._hass);
    const weeks = discoverWeekSensors(this._hass);
    this.shadowRoot.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;padding:8px;">
        <label>Sensor de tabla
          <select id="st" style="width:100%;padding:6px;">
            ${standings
              .map(
                (s) =>
                  `<option value="${escapeHtml(s.entity_id)}" ${
                    this._config.standings_entity === s.entity_id ? "selected" : ""
                  }>${escapeHtml(s.attributes.league_name || s.entity_id)}</option>`
              )
              .join("")}
          </select>
        </label>
        <label>Sensor de encuentros de la semana
          <select id="wk" style="width:100%;padding:6px;">
            ${weeks
              .map(
                (w) =>
                  `<option value="${escapeHtml(w.entity_id)}" ${
                    this._config.week_entity === w.entity_id ? "selected" : ""
                  }>${escapeHtml(w.attributes.league_name || w.entity_id)}</option>`
              )
              .join("")}
          </select>
        </label>
      </div>
    `;
    this.shadowRoot.getElementById("st").addEventListener("change", (e) => {
      this._emit({ ...this._config, standings_entity: e.target.value });
    });
    this.shadowRoot.getElementById("wk").addEventListener("change", (e) => {
      this._emit({ ...this._config, week_entity: e.target.value });
    });
  }
}

function safeDefine(tag, cls) {
  if (!customElements.get(tag)) {
    customElements.define(tag, cls);
  }
}

safeDefine("futbol-argentino-week-card", FutbolArgentinoWeekCard);
safeDefine("futbol-argentino-team-card", FutbolArgentinoTeamCard);
safeDefine("futbol-argentino-league-card", FutbolArgentinoLeagueCard);
safeDefine("futbol-argentino-match-center-card", FutbolArgentinoMatchCenterCard);
safeDefine("futbol-argentino-week-editor", WeekCardEditor);
safeDefine("futbol-argentino-team-editor", TeamCardEditor);
safeDefine("futbol-argentino-league-editor", LeagueCardEditor);

window.customCards = window.customCards || [];
const CARD_METAS = [
  {
    type: "futbol-argentino-week-card",
    name: "Fútbol Argentino: Encuentros de la Semana",
    description: "Fixture semanal agrupado por día con filtros, clásicos y modo sin spoilers.",
    preview: true,
  },
  {
    type: "futbol-argentino-team-card",
    name: "Fútbol Argentino: Tarjeta de Equipo",
    description: "Seguimiento completo o compacto de un club (marcador, eventos, racha, promedio).",
    preview: true,
  },
  {
    type: "futbol-argentino-league-card",
    name: "Fútbol Argentino: Campeonato y Tablas",
    description: "Tabla de posiciones, Tabla Anual, Promedios y partidos de la semana.",
    preview: true,
  },
  {
    type: "futbol-argentino-match-center-card",
    name: "Fútbol Argentino: Match Center",
    description: "Foco automático en el partido en vivo o próximo encuentro de tus equipos.",
    preview: true,
  },
];

for (const meta of CARD_METAS) {
  if (!window.customCards.some((c) => c.type === meta.type)) {
    window.customCards.push(meta);
  }
}

console.info(
  `%c FÚTBOL ARGENTINO CARDS %c v${CARD_VERSION} `,
  "background:#0070b0;color:#fff;font-weight:700;padding:2px 6px;border-radius:4px 0 0 4px;",
  "background:#222;color:#fff;padding:2px 6px;border-radius:0 4px 4px 0;"
);
