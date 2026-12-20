# Family Calendar (Week View)

A lightweight, TV-friendly live **week view** dashboard for Google Calendar using secret iCal (`.ics`) feeds—no Google Cloud OAuth setup required.

## 1. Connect your Google Calendar

1. On a computer, open [Google Calendar](https://calendar.google.com).
2. Click the gear icon → **Settings**.
3. On the left under **Settings for my calendars**, select your family calendar.
4. Scroll to **Integrate calendar** and copy **Secret address in iCal format** (ends in `/basic.ics`).
   - Treat this URL like a password—don't commit it to Git or share it publicly. The server keeps it strictly backend-side and never sends it to the browser.
5. Copy `config.example.json` to `config.json` and paste your URL(s):

```bash
cp config.example.json config.json
```

You can add multiple calendars (Family, Kids, Work, etc.), each with its own color.

## 2. Run it

```bash
cd ~/family-calendar
uv run python server.py
```

Open **http://localhost:8080** in your browser. Until `config.json` has a real `.ics` URL, it runs in **demo mode** with sample events for the current week.

## 3. Show it on your Google TV

While `server.py` is running on your Mac (same Wi-Fi):

- **TV Browser (standalone):** Install a TV browser from the Google TV Play Store (like *TV Bro* or *BrowseHere*) and open `http://<your-mac-ip>:8080`.
- **Cast from Chrome:** Open `http://localhost:8080` in Chrome → menu → **Cast…** → pick your TV.

### Put it online later

Deploy the folder to any Python host (Render, Railway, Fly.io, etc.) with start command:

```bash
uv run python server.py
```

Instead of uploading `config.json`, set the `CALENDAR_CONFIG_JSON` environment variable to the JSON contents of your config (and `PORT` is read automatically).

## Controls

- `←` / `→` (or arrow buttons): Previous / Next week
- `T` (or **Today**): Return to current week
- `R` (or `↻`): Refresh right now

## Config options

| Field | Default | Notes |
| --- | --- | --- |
| `title` | `"Family Calendar"` | Shown at the top left |
| `timezone` | `"America/Chicago"` | IANA timezone name |
| `week_starts_on` | `"sunday"` | `"sunday"` or `"monday"` |
| `refresh_seconds` | `120` | How often the TV reloads events |
| `cache_seconds` | `60` | Server-side cache for Google `.ics` feeds |
| `calendars` | demo feeds | Array of `{ "name", "color", "url" }` |
