# Pin Studio

A local Pinterest publishing workspace for your Mac. Python 3.9+ and Pillow are required. No Node or database server is needed.

## Start

**Double-click `Pin Studio.app`** in your user Applications folder (`~/Applications`). It opens the workspace in your browser and starts the app quietly in the background. No Terminal commands are needed. Reopening it brings you back to the same workspace.

For convenient access, drag the installed `Pin Studio.app` to the Dock, or make a Finder alias on the Desktop. The installed app contains its own runtime and does not need access to the project on an external drive. It automatically uses native Apple Silicon execution on Apple Silicon Macs.

To refresh the bundled runtime after changing source files, run `python3 build_mac_app.py`, then copy `Pin Studio.app` to `~/Applications` again.

Closing the browser tab leaves the scheduler running. Your Mac still needs to stay awake for scheduled publishing. Use Schedule → Pause publishing whenever you want publishing to stop. After restarting your Mac, double-click the app again.

Python 3.9+ and Pillow need to be installed once on this Mac. The launcher checks installed Python environments. App data and server logs are stored in `~/Library/Application Support/Pin Studio/`; early startup diagnostics are in `$TMPDIR/pin-studio-startup.log`. The initial installation copies the existing project workspace if no app workspace exists.

For development, you can still double-click **Start Pin Studio.command**, or run:

```sh
cd pin-studio
python3 server.py
```

Open http://localhost:8765. Install Pillow if needed with `python3 -m pip install --user -r requirements.txt`.

## Workflow

1. Choose Keep Up Cooking, Mia Wanders, or add another website in Connections.
2. Import an individual article URL, or click **Import all WordPress articles** to bring in every published post. The app fetches pages automatically and shows progress. Keep the browser tab open. You can stop after the current page; saved articles are kept, and running again refreshes existing articles without duplicates. Importing one page at a time is also available under the expandable option.
3. Create a draft from an article. The initial text uses the article title and excerpt; review and edit it.
4. Upload an existing design, or create a portrait template using the article featured image. Three color palettes are available. An uploaded photo can also be used as the template source.
5. Edit title, description, destination URL, alt text, board ID, and publish time. Times use your Mac browser's timezone and are stored as UTC.
6. Approve and schedule. In Schedule, enable publishing when ready. Approval alone does not turn publishing on.
7. Export the entire library as CSV at any time. Images are in `data/images`.

## HTML workspace

The GUI is served at **http://localhost:8765** by `server.py`. Start the app using the command above or double-click `Start Pin Studio.command`; opening `static/index.html` directly does not connect to the Python API.

- **Pin library:** browse image cards, search titles and descriptions, and filter drafts, scheduled pins, published pins, or pins needing attention.
- **Articles:** browse article photos and excerpts, search your imported content, and create a draft from an article.
- **Schedule:** use the monthly calendar or chronological list to review pins. The Today button returns to the current month. Publishing is paused until you explicitly enable it; this switch applies to all websites.
- **Pin editor:** upload an image or choose a template palette, edit metadata, see character counts and a scheduling checklist, and save or approve. Scheduled pins can be returned to draft. Published pins are read-only.
- **Connections:** connect each website’s Pinterest account, add websites, and export your library.

The responsive layout supports narrow screens, keyboard navigation, and reduced motion. The interface uses system fonts and does not need a font service. Article photos, imports, and Pinterest operations still require an internet connection.

## Pinterest connection

Create a Pinterest developer app and obtain a user access token with **boards:read** and **pins:write** permissions. Your Pinterest app's access tier must permit publishing for the intended account. Paste the token in Connections for each website. This is a working access-token connection, not a finished OAuth sign-in flow. The UI never returns the token or stores it on disk.

For unattended restarts, provide a token through the process environment:

```sh
read -s PINTEREST_TOKEN_KUC
export PINTEREST_TOKEN_KUC
python3 server.py
```

Use `PINTEREST_TOKEN_MW` for Mia Wanders. Additional websites show their internal identifier in the `/api/state` response; the environment variable suffix is that identifier. Token refresh is manual in this version. Never commit tokens.

The app calls Pinterest v5 `GET /boards` and `POST /pins`, uploading images as JPEG base64. This requires live Pinterest access; no Pinterest pins are created during development or tests.

## Reliability and storage

- The installed Mac app saves SQLite and images in `~/Library/Application Support/Pin Studio/`. Running `server.py` directly saves them in the project’s `data/` folder. Back up the workspace you use. `PIN_STUDIO_DATA` can point at a different location.
- The scheduler works only while the app runs and your Mac is awake. It checks every 20 seconds.
- Pins more than 15 minutes overdue become **Missed**, instead of publishing an unexpected backlog.
- A pin in flight during a restart, or a request with an uncertain result, becomes **Check Pinterest**. It is never automatically retried. Check the account before rescheduling to avoid duplicates.
- Editing an approved pin returns it to draft for review. Published pins are locked.
- Identical image content cannot be approved twice for the same website while scheduled or already published.
- The server binds to 127.0.0.1 and validates host and write tokens. This is a personal local app; do not expose it on a network.

## Current scope

This first version includes multi-site article import, local template rendering, image upload/replacement, editable metadata, approval, persistent queue, scheduling, Pinterest publishing integration, and CSV export. It does not yet include AI image/copy generation, folder auto-matching, OAuth sign-in/token refresh, analytics, or a macOS background service. It does not import or alter BlogToPin's queue.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests use an isolated temporary database and mock Pinterest. They never publish real pins.
