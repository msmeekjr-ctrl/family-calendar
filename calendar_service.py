from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from icalendar import Calendar
import recurring_ical_events

DEFAULT_TITLE = "Family Calendar"
DEFAULT_TIMEZONE = "America/Chicago"
DEFAULT_WEEK_START = "sunday"
DEFAULT_REFRESH_SECONDS = 120
DEFAULT_CACHE_SECONDS = 60
MAX_ICS_BYTES = 10 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 10
PLACEHOLDER_MARKER = "REPLACE_WITH_YOUR_SECRET_URL"
DEFAULT_COLORS = (
    "#4f9cf9",
    "#34d399",
    "#f59e0b",
    "#f472b6",
    "#a78bfa",
    "#22d3ee",
)


@dataclass(frozen=True)
class CalendarFeed:
    id: str
    name: str
    color: str
    url: str


@dataclass(frozen=True)
class AppConfig:
    title: str
    timezone: str
    week_starts_on: str
    refresh_seconds: int
    cache_seconds: int
    calendars: tuple[CalendarFeed, ...]
    demo_mode: bool

    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def public_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "timezone": self.timezone,
            "week_starts_on": self.week_starts_on,
            "refresh_seconds": self.refresh_seconds,
            "demo_mode": self.demo_mode,
            "calendars": [
                {"id": cal.id, "name": cal.name, "color": cal.color}
                for cal in self.calendars
            ],
        }


@dataclass
class _CacheEntry:
    fetched_at: float
    calendar: Calendar


def _is_valid_feed_url(url: str) -> bool:
    if not url or PLACEHOLDER_MARKER in url:
        return False
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _feed_id(name: str, url: str) -> str:
    digest = hashlib.sha256(f"{name}:{url}".encode("utf-8")).hexdigest()
    return digest[:10]


def _normalize_week_start(value: Any) -> str:
    cleaned = str(value or DEFAULT_WEEK_START).strip().lower()
    return cleaned if cleaned in {"sunday", "monday"} else DEFAULT_WEEK_START


def _parse_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, num))


def _load_raw_config(config_path: Path) -> dict[str, Any]:
    env_json = os.getenv("CALENDAR_CONFIG_JSON", "").strip()
    if env_json:
        data = json.loads(env_json)
        if not isinstance(data, dict):
            raise ValueError("CALENDAR_CONFIG_JSON must be a JSON object")
        return data

    if config_path.exists():
        data = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{config_path.name} must contain a JSON object")
        return data

    return {}


def load_config(config_path: Path) -> AppConfig:
    raw = _load_raw_config(config_path)

    tz_name = str(raw.get("timezone") or DEFAULT_TIMEZONE).strip()
    try:
        ZoneInfo(tz_name)
    except Exception:
        tz_name = DEFAULT_TIMEZONE

    title = str(raw.get("title") or DEFAULT_TITLE).strip() or DEFAULT_TITLE
    week_starts_on = _normalize_week_start(raw.get("week_starts_on"))
    refresh_seconds = _parse_int(
        raw.get("refresh_seconds"), DEFAULT_REFRESH_SECONDS, 15, 3600
    )
    cache_seconds = _parse_int(
        raw.get("cache_seconds"), DEFAULT_CACHE_SECONDS, 15, 1800
    )

    feeds: list[CalendarFeed] = []
    raw_calendars = raw.get("calendars") or []
    if isinstance(raw_calendars, list):
        for idx, item in enumerate(raw_calendars):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not _is_valid_feed_url(url):
                continue
            name = str(item.get("name") or f"Calendar {idx + 1}").strip()
            color = str(item.get("color") or DEFAULT_COLORS[idx % len(DEFAULT_COLORS)]).strip()
            feeds.append(CalendarFeed(id=_feed_id(name, url), name=name, color=color, url=url))

    if feeds:
        return AppConfig(
            title=title,
            timezone=tz_name,
            week_starts_on=week_starts_on,
            refresh_seconds=refresh_seconds,
            cache_seconds=cache_seconds,
            calendars=tuple(feeds),
            demo_mode=False,
        )

    demo_feeds = (
        CalendarFeed(id="demo-family", name="Family", color="#4f9cf9", url=""),
        CalendarFeed(id="demo-kids", name="Kids", color="#34d399", url=""),
        CalendarFeed(id="demo-work", name="Work", color="#f59e0b", url=""),
    )
    return AppConfig(
        title=title,
        timezone=tz_name,
        week_starts_on=week_starts_on,
        refresh_seconds=refresh_seconds,
        cache_seconds=cache_seconds,
        calendars=demo_feeds,
        demo_mode=True,
    )


def week_start_for(target: date, week_starts_on: str) -> date:
    if week_starts_on == "monday":
        offset = target.weekday()
    else:
        offset = (target.weekday() + 1) % 7
    return target - timedelta(days=offset)


def _fetch_ics_bytes(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "family-calendar/0.1 (+https://localhost)"},
    )
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as resp:
        data = resp.read(MAX_ICS_BYTES + 1)
    if len(data) > MAX_ICS_BYTES:
        raise ValueError("Feed exceeds maximum allowed size")
    return data


def _to_local_datetime(value: date | datetime, tz: ZoneInfo) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=tz)
        return value.astimezone(tz)
    return datetime(value.year, value.month, value.day, tzinfo=tz)


def _serialize_component(
    component: Any,
    feed: CalendarFeed,
    tz: ZoneInfo,
    window_start: date,
    window_end: date,
) -> dict[str, Any] | None:
    status = str(component.get("STATUS") or "").upper()
    if status == "CANCELLED":
        return None

    dtstart_prop = component.get("DTSTART")
    if dtstart_prop is None:
        return None
    raw_start = dtstart_prop.dt

    dtend_prop = component.get("DTEND")
    duration_prop = component.get("DURATION")
    if dtend_prop is not None:
        raw_end = dtend_prop.dt
    elif duration_prop is not None:
        raw_end = raw_start + duration_prop.dt
    elif isinstance(raw_start, datetime):
        raw_end = raw_start + timedelta(hours=1)
    else:
        raw_end = raw_start + timedelta(days=1)

    all_day = not isinstance(raw_start, datetime)
    title = str(component.get("SUMMARY") or "(No title)").strip() or "(No title)"
    location = str(component.get("LOCATION") or "").strip()
    uid = str(component.get("UID") or "")

    if all_day:
        start_d = raw_start
        end_d = raw_end if raw_end > start_d else start_d + timedelta(days=1)
        if end_d <= window_start or start_d >= window_end:
            return None
        event_id = f"{feed.id}:{uid}:{start_d.isoformat()}"
        return {
            "id": event_id,
            "calendar_id": feed.id,
            "calendar_name": feed.name,
            "color": feed.color,
            "title": title,
            "location": location,
            "all_day": True,
            "start": start_d.isoformat(),
            "end": end_d.isoformat(),
            "start_date": start_d.isoformat(),
            "end_date": end_d.isoformat(),
        }

    start_dt = _to_local_datetime(raw_start, tz)
    end_dt = _to_local_datetime(raw_end, tz)
    if end_dt < start_dt:
        end_dt = start_dt

    win_start_dt = datetime(window_start.year, window_start.month, window_start.day, tzinfo=tz)
    win_end_dt = datetime(window_end.year, window_end.month, window_end.day, tzinfo=tz)
    if end_dt <= win_start_dt and start_dt < win_start_dt:
        return None
    if start_dt >= win_end_dt:
        return None

    # Compute exclusive end_date in local wall-clock time so events ending at
    # exact midnight don't spill visually into the next day.
    if end_dt > start_dt and end_dt.time() == datetime.min.time():
        end_date = end_dt.date()
    else:
        end_date = end_dt.date() + timedelta(days=1)

    event_id = f"{feed.id}:{uid}:{start_dt.isoformat()}"
    return {
        "id": event_id,
        "calendar_id": feed.id,
        "calendar_name": feed.name,
        "color": feed.color,
        "title": title,
        "location": location,
        "all_day": False,
        "start": start_dt.isoformat(),
        "end": end_dt.isoformat(),
        "start_date": start_dt.date().isoformat(),
        "end_date": end_date.isoformat(),
    }


def _build_demo_events(start: date, config: AppConfig) -> list[dict[str, Any]]:
    tz = config.tzinfo()
    fam, kids, work = config.calendars[0], config.calendars[1], config.calendars[2]

    def timed(
        feed: CalendarFeed,
        day_offset: int,
        sh: int,
        sm: int,
        eh: int,
        em: int,
        title: str,
        location: str = "",
    ) -> dict[str, Any]:
        d = start + timedelta(days=day_offset)
        s = datetime(d.year, d.month, d.day, sh, sm, tzinfo=tz)
        e = datetime(d.year, d.month, d.day, eh, em, tzinfo=tz)
        return {
            "id": f"demo-{day_offset}-{sh}-{sm}",
            "calendar_id": feed.id,
            "calendar_name": feed.name,
            "color": feed.color,
            "title": title,
            "location": location,
            "all_day": False,
            "start": s.isoformat(),
            "end": e.isoformat(),
            "start_date": d.isoformat(),
            "end_date": (d + timedelta(days=1)).isoformat(),
        }

    def all_day(
        feed: CalendarFeed,
        day_offset: int,
        days: int,
        title: str,
        location: str = "",
    ) -> dict[str, Any]:
        s = start + timedelta(days=day_offset)
        e = s + timedelta(days=days)
        return {
            "id": f"demo-allday-{day_offset}-{title}",
            "calendar_id": feed.id,
            "calendar_name": feed.name,
            "color": feed.color,
            "title": title,
            "location": location,
            "all_day": True,
            "start": s.isoformat(),
            "end": e.isoformat(),
            "start_date": s.isoformat(),
            "end_date": e.isoformat(),
        }

    return [
        all_day(fam, 0, 1, "Pancake Sunday"),
        timed(fam, 0, 17, 30, 19, 30, "Sunday Dinner w/ Grandma", "Home"),
        timed(work, 1, 9, 0, 10, 0, "Weekly Planning", "Zoom"),
        timed(kids, 1, 16, 0, 17, 30, "Soccer Practice", "Oak Park Field 2"),
        timed(fam, 1, 18, 30, 19, 30, "Grocery Run", "Trader Joe's"),
        timed(kids, 2, 15, 30, 16, 30, "Piano Lesson", "Music Studio"),
        timed(work, 2, 17, 0, 18, 0, "Dentist Appointment", "Downtown Dental"),
        all_day(fam, 3, 2, "Winter Break Prep"),
        timed(kids, 3, 18, 0, 19, 30, "Science Fair Night", "School Gym"),
        timed(work, 4, 12, 0, 13, 0, "Lunch w/ Sam", "Taco Corner"),
        timed(fam, 4, 19, 0, 21, 0, "Family Movie Night", "Living Room"),
        all_day(fam, 5, 1, "Trash & Recycling"),
        timed(kids, 5, 16, 30, 18, 0, "Swim Practice", "Rec Center"),
        timed(fam, 6, 10, 0, 12, 0, "Farmers Market", "Main Square"),
        timed(fam, 6, 15, 0, 17, 0, "Birthday Party", "Maya's House"),
    ]


class CalendarService:
    def __init__(self, config_path: Path) -> None:
        self._config_path = config_path
        self._lock = threading.Lock()
        self._cache: dict[str, _CacheEntry] = {}

    def get_config(self) -> AppConfig:
        return load_config(self._config_path)

    def _get_parsed_calendar(self, feed: CalendarFeed, cache_seconds: int) -> tuple[Calendar | None, str | None]:
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(feed.id)
            if cached and (now - cached.fetched_at) < cache_seconds:
                return cached.calendar, None

        try:
            raw = _fetch_ics_bytes(feed.url)
            parsed = Calendar.from_ical(raw)
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code}"
        except urllib.error.URLError:
            reason = "Network error"
        except Exception as exc:
            reason = f"Parse error ({type(exc).__name__})"
        else:
            with self._lock:
                self._cache[feed.id] = _CacheEntry(fetched_at=now, calendar=parsed)
            return parsed, None

        # Never leak the secret feed URL in warning messages; fall back to stale cache if available.
        with self._lock:
            cached = self._cache.get(feed.id)
        if cached:
            return cached.calendar, f"{feed.name}: {reason} (showing last cached copy)"
        return None, f"{feed.name}: {reason}"

    def get_week_events(self, start: date | None = None) -> dict[str, Any]:
        config = self.get_config()
        tz = config.tzinfo()
        today = datetime.now(tz).date()
        week_start = week_start_for(start or today, config.week_starts_on)
        week_end = week_start + timedelta(days=7)

        warnings: list[str] = []
        if config.demo_mode:
            events = _build_demo_events(week_start, config)
        else:
            events = []
            win_start_dt = datetime(week_start.year, week_start.month, week_start.day, tzinfo=tz)
            win_end_dt = datetime(week_end.year, week_end.month, week_end.day, tzinfo=tz)
            for feed in config.calendars:
                cal, warning = self._get_parsed_calendar(feed, config.cache_seconds)
                if warning:
                    warnings.append(warning)
                if cal is None:
                    continue
                try:
                    occurrences = recurring_ical_events.of(cal).between(win_start_dt, win_end_dt)
                except Exception as exc:
                    warnings.append(f"{feed.name}: Recurrence error ({type(exc).__name__})")
                    continue
                for component in occurrences:
                    serialized = _serialize_component(component, feed, tz, week_start, week_end)
                    if serialized is not None:
                        events.append(serialized)

        events.sort(
            key=lambda ev: (
                0 if ev["all_day"] else 1,
                ev["start"],
                ev["title"].lower(),
            )
        )

        return {
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "today": today.isoformat(),
            "timezone": config.timezone,
            "updated_at": datetime.now(tz).isoformat(),
            "demo_mode": config.demo_mode,
            "warnings": warnings,
            "events": events,
        }
