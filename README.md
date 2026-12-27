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

## 4. Put it online for free (Render)

So the TV doesn't depend on a home computer staying on, deploy to
[Render](https://render.com)'s free tier using the included `render.yaml`
Blueprint:

1. Create a free Render account (sign in with GitHub).
2. **New → Blueprint**, and pick this repository.
3. Render prompts for two secrets, which are stored only in Render:
   - `CALENDAR_CONFIG_JSON` — the JSON contents of your config (same shape
     as `config.example.json`, with your real secret iCal URLs).
   - `ACCESS_KEY` — a long passphrase of your choosing. **Required online:**
     without it anyone who finds the URL could see your calendar. Browsers
     get a login form; the TV app sends the key automatically.
4. Apply, wait for the deploy, and open your
   `https://family-calendar.onrender.com` URL (Render may add a suffix if
   the name is taken). Enter your access key once; a cookie keeps you
   signed in for a year.

Free-tier notes: the service spins down after 15 minutes without traffic
and takes about a minute to wake. The dashboard refreshes every 2 minutes,
so it stays awake while a TV/browser is showing it. Pushes to `main`
redeploy automatically.

To run with an access key locally too:
`ACCESS_KEY=your-passphrase uv run python server.py`

## 5. Android TV / phone app (APK)

The `android-tv/` app is a fullscreen wrapper around the dashboard. Every
push to `main` builds a debug APK via GitHub Actions
(**Actions → Build Android TV APK → `family-calendar-tv-apk` artifact**),
which you can sideload onto a Google TV or Android phone.

On first launch it asks for the server address (your Render URL, or
`http://<home-server-ip>:8080`) and the access key. Both are stored only
on that device. Press **MENU** on the remote while the calendar is showing
to change them. Remote: `←`/`→` change week, center/OK jumps to today.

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
