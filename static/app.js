(() => {
  "use strict";

  const state = {
    config: null,
    selectedStart: null, // YYYY-MM-DD when browsing another week, null = follow current week
    lastToday: null,
    refreshTimer: null,
    eventsData: null,
  };

  const els = {
    title: document.getElementById("calendar-title"),
    weekRange: document.getElementById("week-range"),
    legend: document.getElementById("calendar-legend"),
    clock: document.getElementById("live-clock"),
    clockDate: document.getElementById("live-date"),
    notice: document.getElementById("notice-banner"),
    grid: document.getElementById("week-grid"),
    statusDot: document.getElementById("status-dot"),
    statusText: document.getElementById("status-text"),
    prevBtn: document.getElementById("prev-week"),
    todayBtn: document.getElementById("this-week"),
    nextBtn: document.getElementById("next-week"),
    refreshBtn: document.getElementById("refresh-btn"),
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function parseISODate(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d, 12, 0, 0);
  }

  function formatISODate(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function addDaysISO(iso, days) {
    const d = parseISODate(iso);
    d.setDate(d.getDate() + days);
    return formatISODate(d);
  }

  function formatClock(tz) {
    const now = new Date();
    const timeFmt = new Intl.DateTimeFormat(undefined, {
      hour: "numeric",
      minute: "2-digit",
      timeZone: tz,
    });
    const dateFmt = new Intl.DateTimeFormat(undefined, {
      weekday: "long",
      month: "short",
      day: "numeric",
      timeZone: tz,
    });
    els.clock.textContent = timeFmt.format(now);
    els.clockDate.textContent = dateFmt.format(now);

    // If midnight passed while pinned to "this week", auto-refresh so Today highlights cleanly.
    const isoToday = new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: tz,
    }).format(now);
    if (state.lastToday && state.lastToday !== isoToday && state.selectedStart === null) {
      state.lastToday = isoToday;
      loadEvents();
    }
  }

  function formatTimeRange(startIso, endIso, tz) {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const fmt = new Intl.DateTimeFormat(undefined, {
      hour: "numeric",
      minute: "2-digit",
      timeZone: tz,
    });
    if (end.getTime() <= start.getTime()) {
      return fmt.format(start);
    }
    return `${fmt.format(start)} – ${fmt.format(end)}`;
  }

  function formatWeekRange(startIso) {
    const start = parseISODate(startIso);
    const end = parseISODate(addDaysISO(startIso, 6));
    const sameMonth = start.getMonth() === end.getMonth();
    const sameYear = start.getFullYear() === end.getFullYear();

    const startMonth = start.toLocaleString(undefined, { month: "short" });
    const endMonth = end.toLocaleString(undefined, { month: "short" });

    if (sameMonth && sameYear) {
      return `${startMonth} ${start.getDate()} – ${end.getDate()}, ${end.getFullYear()}`;
    }
    if (sameYear) {
      return `${startMonth} ${start.getDate()} – ${endMonth} ${end.getDate()}, ${end.getFullYear()}`;
    }
    return `${startMonth} ${start.getDate()}, ${start.getFullYear()} – ${endMonth} ${end.getDate()}, ${end.getFullYear()}`;
  }

  function renderLegend(calendars) {
    els.legend.replaceChildren();
    for (const cal of calendars || []) {
      const item = el("span", "legend-item");
      const dot = el("span", "legend-dot");
      dot.style.background = cal.color || "#4f9cf9";
      item.append(dot, el("span", "", cal.name));
      els.legend.append(item);
    }
  }

  function setStatus(level, text) {
    els.statusDot.className = "status-dot";
    if (level === "ok") els.statusDot.classList.add("is-ok");
    if (level === "warn") els.statusDot.classList.add("is-warn");
    if (level === "err") els.statusDot.classList.add("is-err");
    els.statusText.textContent = text;
  }

  function renderNotice(data) {
    if (data.warnings && data.warnings.length > 0) {
      els.notice.hidden = false;
      els.notice.className = "notice";
      els.notice.textContent = `Heads up: ${data.warnings.join(" • ")}`;
      return;
    }
    if (data.demo_mode) {
      els.notice.hidden = false;
      els.notice.className = "notice is-demo";
      els.notice.textContent =
        "Demo mode — showing sample events. Copy config.example.json to config.json and paste your Google Calendar secret iCal (.ics) URL to go live.";
      return;
    }
    els.notice.hidden = true;
  }

  function renderWeek(data) {
    const tz = data.timezone || (state.config && state.config.timezone) || undefined;
    const weekStart = data.week_start;
    const today = data.today;
    const nowMs = Date.now();

    state.lastToday = today;
    els.weekRange.textContent = formatWeekRange(weekStart);
    renderNotice(data);

    const days = [];
    for (let i = 0; i < 7; i++) {
      days.push(addDaysISO(weekStart, i));
    }

    const fragment = document.createDocumentFragment();

    for (const dayIso of days) {
      const d = parseISODate(dayIso);
      const isToday = dayIso === today;
      const isPast = dayIso < today;

      const col = el("section", "day-col");
      if (isToday) col.classList.add("is-today");
      if (isPast) col.classList.add("is-past");

      const header = el("div", "day-header");
      const dayName = d.toLocaleString(undefined, { weekday: "short" });
      header.append(el("span", "day-name", dayName), el("span", "day-num", String(d.getDate())));
      col.append(header);

      const dayEvents = (data.events || []).filter(
        (ev) => ev.start_date <= dayIso && ev.end_date > dayIso
      );
      const allDay = dayEvents.filter((ev) => ev.all_day);
      const timed = dayEvents.filter((ev) => !ev.all_day);

      if (allDay.length > 0) {
        const allDayWrap = el("div", "allday-list");
        for (const ev of allDay) {
          const pill = el("div", "allday-pill", ev.title);
          pill.style.setProperty("--event-color", ev.color || "#4f9cf9");
          allDayWrap.append(pill);
        }
        col.append(allDayWrap);
      }

      const list = el("div", "event-list");
      if (timed.length === 0 && allDay.length === 0) {
        list.append(el("div", "empty-day", "—"));
      } else {
        for (const ev of timed) {
          const startMs = Date.parse(ev.start);
          const endMs = Date.parse(ev.end);
          const isNow = isToday && startMs <= nowMs && nowMs < endMs;
          const isEvPast = isToday && endMs <= nowMs;

          const card = el("article", "event-card");
          card.style.setProperty("--event-color", ev.color || "#4f9cf9");
          if (isNow) card.classList.add("is-now");
          if (isEvPast) card.classList.add("is-past");

          const top = el("div", "event-top");
          top.append(el("span", "event-time", formatTimeRange(ev.start, ev.end, tz)));
          if (isNow) {
            top.append(el("span", "now-badge", "NOW"));
          }
          card.append(top);
          card.append(el("div", "event-title", ev.title));
          if (ev.location) {
            card.append(el("div", "event-location", ev.location));
          }
          list.append(card);
        }
      }

      col.append(list);
      fragment.append(col);
    }

    els.grid.replaceChildren(fragment);

    const updatedTime = new Intl.DateTimeFormat(undefined, {
      hour: "numeric",
      minute: "2-digit",
      timeZone: tz,
    }).format(new Date(data.updated_at));
    const hasWarn = data.warnings && data.warnings.length > 0;
    const modeLabel = data.demo_mode ? "Demo" : "Live";
    setStatus(hasWarn ? "warn" : "ok", `${modeLabel} • Updated ${updatedTime}`);
  }

  async function loadConfig() {
    const res = await fetch("/api/config", { cache: "no-store" });
    if (!res.ok) throw new Error(`Config error (${res.status})`);
    const cfg = await res.json();
    state.config = cfg;
    els.title.textContent = cfg.title || "Family Calendar";
    document.title = cfg.title || "Family Calendar";
    renderLegend(cfg.calendars);
    formatClock(cfg.timezone);
    return cfg;
  }

  async function loadEvents() {
    const query = state.selectedStart ? `?start=${encodeURIComponent(state.selectedStart)}` : "";
    try {
      const res = await fetch(`/api/events${query}`, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.eventsData = data;
      renderWeek(data);
    } catch (err) {
      setStatus("err", `Refresh failed (${err.message}) — retrying automatically`);
      if (!state.eventsData) {
        els.grid.replaceChildren(el("div", "loading-state", "Unable to reach calendar server."));
      }
    }
  }

  function shiftWeek(days) {
    const base =
      state.selectedStart ||
      (state.eventsData && state.eventsData.week_start) ||
      formatISODate(new Date());
    state.selectedStart = addDaysISO(base, days);
    loadEvents();
  }

  function goToday() {
    state.selectedStart = null;
    loadEvents();
  }

  function wireControls() {
    els.prevBtn.addEventListener("click", () => shiftWeek(-7));
    els.nextBtn.addEventListener("click", () => shiftWeek(7));
    els.todayBtn.addEventListener("click", goToday);
    els.refreshBtn.addEventListener("click", loadEvents);

    window.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") shiftWeek(-7);
      else if (event.key === "ArrowRight") shiftWeek(7);
      else if (event.key === "t" || event.key === "T") goToday();
      else if (event.key === "r" || event.key === "R") loadEvents();
    });
  }

  async function init() {
    wireControls();
    try {
      const cfg = await loadConfig();
      await loadEvents();
      setInterval(() => formatClock(cfg.timezone), 1000);
      // Re-render once a minute so the "NOW" badge stays fresh even between feed fetches.
      setInterval(() => {
        if (state.eventsData) renderWeek(state.eventsData);
      }, 60 * 1000);
      const refreshMs = Math.max(15, Number(cfg.refresh_seconds) || 120) * 1000;
      state.refreshTimer = setInterval(loadEvents, refreshMs);
    } catch (err) {
      setStatus("err", `Startup error: ${err.message}`);
      els.grid.replaceChildren(el("div", "loading-state", "Failed to load calendar configuration."));
    }
  }

  init();
})();
