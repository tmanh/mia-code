# Open Pin Studio from any PC

The hosted app gives you one HTTPS link and one shared library. Open that link
in a browser on any PC and enter the workspace login. No Python installation or
GitHub account is needed for visitors.

GitHub stores the source code. A Python-capable host runs the app. GitHub Pages
cannot run this Python server; see [GitHub's Pages documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages).

## Deploy from GitHub with Render

This repository includes `render.yaml` and a Dockerfile for Render. The
configuration uses **paid compute and a 1 GB persistent disk**. Review the
charges in Render before creating the service. A persistent disk is required
to keep Pins and images across restarts and deployments; Render's free service
does not support it. See [Render persistent disks](https://render.com/docs/disks).

1. Make sure the web hosting changes are in your GitHub repository's selected
   deployment branch, including the root `render.yaml` file.
2. Sign in to [Render](https://dashboard.render.com/), choose **New → Blueprint**,
   connect GitHub, and select `tmanh/mia-code` and that branch. Keep a private
   repository private; Render can connect to it with your authorization.
3. Review the proposed service and disk costs, then deploy the Blueprint.
4. Open the service's **Environment** settings. The login username is `studio`.
   Reveal the automatically generated `PIN_STUDIO_PASSWORD` and store it in
   your password manager. It is not stored in GitHub or returned by the API.
5. Once the service is live, open the HTTPS URL displayed by Render. Your
   browser will ask for the username and password before showing Pin Studio.
6. Bookmark that URL on each PC. Give the URL and workspace login only to people
   you want to manage this library.

Everyone using the login has full access to the same library, including Pin
approvals, WordPress connections, and cleanup tools. This is a shared trusted
workspace, without separate users or read-only roles. Change the password in
Render and redeploy to revoke the old login. Close all private browser windows
when finished on a shared PC; browsers may remember HTTP authentication for
the session.

The disk stores the database and images under `/var/data/pin-studio`. Run one
instance of the app: its scheduler and approval queues are designed for a
single server process. Automatic deployments are disabled in the Blueprint;
deploy a reviewed GitHub update using Render's **Manual Deploy** action.

## Library and WordPress connections

A fresh deployment starts a new workspace with the two default websites. Your
Mac's existing library is not automatically uploaded or synchronized. Migrating
it requires transferring the complete existing data directory (database and
images) privately to the hosted disk during a maintenance window, with both
copies stopped. Do not put that directory in GitHub. After migrating, use the
hosted workspace for ongoing work; independent local and hosted copies do not
synchronize. Avoid running two copies of the legacy API scheduler on the same
library.

Connect WordPress from the hosted GUI. The authorization flow returns to the
hosted HTTPS address, so it works from another PC. The connection is shared
across the workspace and lasts until the server restarts. Reconnect after a
restart or deployment. Keychain credentials on your Mac do not transfer to the
server. Draft artwork stays on the server until an upload or approval publishes
it to WordPress.

## Other Python or Docker hosts

The container can also run behind another HTTPS reverse proxy. Configure these
environment variables through the hosting platform's secret settings:

| Variable | Value |
| --- | --- |
| `PIN_STUDIO_PUBLIC_URL` | Full external HTTPS address, without a path |
| `PIN_STUDIO_USERNAME` | Workspace username; defaults to `studio` |
| `PIN_STUDIO_PASSWORD` | Strong random password, at least 16 characters |
| `PIN_STUDIO_BIND` | `0.0.0.0` inside the hosted container |
| `PIN_STUDIO_DATA` | Path on a persistent disk |
| `PORT` | Port provided by your host; defaults to `8765` |

Render supplies `RENDER_EXTERNAL_URL` automatically, so the Blueprint does not
need a manually entered address. For a custom domain, set
`PIN_STUDIO_PUBLIC_URL` to that HTTPS address. Forward the original Host and
Authorization headers through your reverse proxy. Terminate HTTPS at the
proxy; the Python process listens for internal HTTP traffic. Do not expose its
internal port directly to the internet.

The app refuses to start in remote mode without an HTTPS address and a password
of at least 16 characters. The GUI, API, CSV downloads, images and WordPress
callbacks all require authentication. `/healthz` is the only public endpoint
and returns just `{"ok": true}` for the host's health checks.

Starting `python3 server.py` without these hosting variables keeps the existing
local behavior at `http://localhost:8765`.
