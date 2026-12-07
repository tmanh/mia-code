# Pin Studio

A local Pinterest publishing workspace for your Mac. Python 3.9+ and Pillow are required. No Node or database server is needed.

## Editable template library

Open **Template library** in the sidebar to browse 17 travel and recipe starter
styles inspired by the supplied references. Choose a template and article, edit
the display wording, type, colors and article photos, then **Save draft**.
Photo focus and zoom are adjustable. **Save as template** adds your own style
to the website's reusable collection. Each new Pin keeps its own editable text
and original photos. Templates and drafts stay local until you approve/upload.

See [Template library guide and skill API](TEMPLATE_LIBRARY.md) for the controls
and the API used by the Pinterest creation skill. The reference starters use the example proportions. Choose the 2:3 photo-led
layouts when you need at least 70% actual photograph coverage.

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

## Importing finished Pin images

Click **Import pins** beside **Create a pin** and select one or several PNG, JPG or WebP images. Pin Studio reads visible artwork text locally, matches it to the selected website’s article library, fills in title, description, alt text and keywords, reuses saved Pinterest board names, and proposes available publish times. The schedule follows the 18:00–05:00 Europe/Brussels window (CET/CEST), up to 22 Pins per New York day, two-day/48-hour URL spacing, article seasons and annual limits. Pending imports reserve slots in the preview; dates are checked again against the live library when saving. It does not move unrelated Pins.

Review the filled details and click **Approve imports**. All local images are saved first, then the existing background approval queue uploads to WordPress and marks completed Pins approved for CSV. No image is hosted before that approval click. **Save drafts** keeps the artwork local. The footer accounts for every selected image: uploaded and approved, queued, ready, saved drafts, existing artwork, or a specific review reason. Partial approval is labelled **Approve N of M**. Images needing attention are listed by filename with a link to their row, and upload results update as background jobs finish. Uncertain article matches require confirmation; an unknown board can be chosen from your saved names or entered manually. A missing year on the artwork does not block a matching dated article; an explicitly conflicting year or count still requires review. It does not invent article URLs or board names, submit CSVs, or publish directly to Pinterest.

Your original files remain untouched. Imports produce metadata-clean WebP copies. Exact artwork already in that website’s library (including Removed) is skipped. When retrying an unapproved copy of the same article, autofill completes only missing details and an absent/expired date, preserving your existing copy. Failed images can be retried without creating duplicates. The local text reader is built by `build_mac_app.py` and uses macOS Vision; no AI API key or external image-analysis service is needed.

## Importing new articles

In **Articles**, click **Import new articles** to add published WordPress posts missing from the selected website’s library. Existing article copy, photos, Pins and season/limited rules are left unchanged. The first run may check a lightweight list of WordPress IDs and URLs to recognize articles imported previously; later runs exclude known posts and retrieve only missing articles. Large libraries use the lightweight index to avoid oversized requests. You can stop between pages and retry safely.

Use **Import options → Refresh existing articles → Import all & refresh existing** when you intentionally want to refresh titles, descriptions and featured photos across the library. Individual URL and single-page imports remain available under Import options.

## CSV bulk publishing (first version)

No Pinterest developer app or Pinterest token is needed for this workflow. In Pinterest, first check that your business account offers **Settings → Import content → Upload .csv**.

1. Select the website and import its articles.
2. In **Seasons**, create named exact start/end date ranges. Choose whether each repeats every year. Yearly ranges can cross New Year (for example November 15 to January 5); specific-year ranges use the complete dates. Both endpoints are included.
3. In **Articles → Season / limited**, assign season tags or mark a URL **Limited** (2 or 3 Pins per year). No tags means year-round. Multiple tags allow any matching range. Automatic approvals must satisfy both the URL’s annual cap and any assigned seasons. Manual approval can override these rules for a reviewed Pin. Rules persist through article re-imports.
4. Create a Pin, upload an image or generate a design, edit its title (100 characters), description (500 characters), article link and optional keywords. Enter the Pinterest **board name**, with `/section` if desired, rather than a board ID.
5. Host the finished image: either use an existing direct public image URL, or connect WordPress and click **Upload image to WordPress**. Using a URL downloads a local preview; merely typing a URL does not replace the image until you click **Use this URL**. Replacing or generating an image clears its hosted URL so an old design is never exported accidentally.
6. Choose a future publish time and **Approve**. Times are stored in UTC; seasonal eligibility uses America/New_York (Eastern Time), including automatic EST/EDT changes. Clicking **Approve** or **Approve selected** is a manual override of season and annual-limit conflicts, with no extra confirmation. The exception is saved only after the image upload and required-field checks succeed.
7. In **Bulk upload**, select approved Pins and create a batch of **1–200 Pins**. The app respects saved manual overrides when checking article rules and continues to block duplicate images. The batch is a snapshot: its Pins are locked so the file cannot drift from the queue.
8. Download the batch CSV and upload it in Pinterest before its earliest scheduled time. Pinterest reads the public images and handles the schedule. Pin Studio does not submit the CSV itself or publish these Pins via its old API scheduler.
9. After Pinterest accepts the file, click **I uploaded this**. This is your own confirmation, not a result read from Pinterest. Do not upload the same batch twice. Use **Discard (not uploaded)** only if the file was never uploaded; it returns its Pins to draft so you can edit them. A batch that has passed a scheduled time is blocked until discarded/rescheduled.

CSV columns: `Title`, `Media URL`, `Pinterest board`, `Thumbnail` (blank for images), `Description`, `Link`, `Publish date` (Europe/Brussels wall-clock time: CET/CEST), `Keywords`. Alt text remains in the local library because Pinterest does not document an alt-text CSV field. The old **Back up library as CSV** export is a backup, not a Pinterest upload file.

Changing an annual limit or season rechecks automatic ready/scheduled Pins and can block another download of their old batches. Manually approved Pins retain their exceptions through policy edits, app restarts, CSV creation/download and direct-API publishing. Editing a Pin, replacing its artwork, returning it to draft or discarding its unuploaded batch clears the exception; click Approve again to approve the revised version. It cannot change a CSV already on your computer or a schedule already uploaded to Pinterest. Cancel or edit those Pins in Pinterest yourself.

Images are not deleted automatically after 2–3 days. Keep their public URLs available through publication. Use the manual **Clean up WordPress** review after confirming the Pins have published.

## Removing Pins

Every Pin card in **Pin library** has a **Remove** button. Removal moves the local record into the **Removed** tab, where **Restore** brings it back. Articles, image files and WordPress media are kept. Unexported Pins return to draft and must be approved again after restoration. Removing a local API-scheduled Pin stops that local schedule. A Pin currently publishing cannot be removed until the request completes.

Exported, uploaded and published records retain their status and immutable CSV history when removed. Removal does not cancel an already exported CSV or delete anything on Pinterest, and archived publication records still prevent duplicate exports. Manage actual Pinterest posts and schedules on Pinterest.

You can ask the assistant in this Codex workspace to prepare batches directly in the running local app as drafts: identify the website/articles, image source, intended boards and date range. Review the drafts before approving/exporting. Pin Studio does not currently have an in-app Codex generation button; it would need a separate local Codex integration.

In **Bulk upload**, **Download latest CSV** sits beside **Create CSV batch** and downloads the newest batch for the selected website. It is unavailable when that batch is discarded or blocked. **Upload CSV to Pinterest** is available in both Bulk upload and CSV batches. It opens the bulk upload page in a new tab. On macOS, Pin Studio targets the active web browser explicitly so another default browser is not chosen; keep the Pin Studio browser active while clicking. This opens Pinterest only; choose and upload your CSV yourself. The **CSV batches** sidebar section lists 10 batches per page, newest first, with numbered pages and Previous/Next controls. Batch history is separate from the waiting Pins in Bulk upload; creating a batch opens this section on page 1. Its table has **Downloaded**, **Uploaded to Pinterest** and **Published** columns. All table dates use CET/CEST. Downloaded is recorded only after the browser confirms a successful file write, or the user clicks **Confirm saved** after a complete download in a browser without file-save support. Cancelling, failed writes and incomplete transfers do not mark a download complete. Older downloads without a recorded confirmation show **Not recorded**. Published is never automatic: the user checks **Confirm published** after all of the batch’s scheduled times have passed. That also confirms upload and allows cleanup to reuse the publication confirmation. Clearing publication confirmation keeps the upload history; active cleanup must finish or be cancelled first. These actions change local tracking only.

## Limited URLs

In **Articles → Season / limited**, enable **Limited** and choose 2 or 3 Pins per year. The cap resets at January 1 midnight in America/New_York. It applies to the canonical destination URL within the selected website/account, including URL variants with trailing slashes or tracking parameters. Season tags continue to apply separately.

Approved, API-scheduled, exported, uploaded, published, publishing and uncertain records reserve a place in their planned publication year. Removed publication history still counts. Drafts, failed and missed Pins do not reserve places; returning approval to draft or discarding a CSV confirmed never uploaded releases its reservations. Automatic approval checks the cap before uploading an image, and export and API publishing recheck it unless this Pin carries a saved manual approval. New drafts can still be prepared when the current year is full.

Lowering a cap keeps locked publication history, manual approvals and the earliest eligible automatic approvals, returning excess automatic approvals to draft. Uploaded CSV history is preserved. The app cannot retract posts already sent to Pinterest. Older Blacklist settings migrate to **Limited, 3 Pins per year**; the old permanent block is retired.

## Template colors and article photos

Open a Pin and use **Template colors & photos**. Choose Forest green, Berry pink, Midnight blue, Terracotta, Warm gold or Plum, or set custom text/accent and background colors. Choose **Photo above title** or **Two photos with title in the middle**. The gallery retrieves the featured photo and photos inside the linked blog article; **Refresh photos** reloads them. For two-photo layouts, select the top or bottom slot before choosing its photo.

The **Large photo · title below**, **Large photo · title above**, and **Two photos · title between** layouts devote 72.1% of the full canvas to photographs, excluding frames, margins and branding. They are the defaults for new requests under the user’s minimum 70% photo rule. The older **Editorial · photo first** and **Editorial · title first** use a large serif display headline, an italic small heading, a subtitle/caption and a framed article photo. These layouts keep the same color/photo controls and movable heading group.

Click **Create template** or **Apply changes** to rebuild the local design. The app remembers colors, layout and original source photos, so later color changes do not use the finished Pin as a source image. Copy, destination, board and publish time are preserved. Applying changes returns the Pin to draft. Existing finished artwork is kept until you explicitly apply a template. Remove an app-owned public upload before changing its design; exported, uploaded and published Pins remain locked.

### Move the template title

For a Pin made with the template tools, click **Move title** below its preview. Drag the outlined title, use arrow keys (Shift for larger steps), or enter horizontal/vertical percentages. **Center title** returns it to the center of the text area. The title stays inside the image. New templates center the title between the photos or inside the lower text area.

**Save draft**, **Apply changes** and **Approve** render the selected position into the finished JPEG/WebP and remember it when you reopen the Pin. The movable preview uses a clean background and transparent text layer; it does not change the Pin until you save or apply. Uploaded/exported Pins and app-owned hosted designs keep their existing editing protections.

## WordPress image hosting

Draft artwork stays on your Mac. Saving, creating templates and connecting WordPress keep images local. Clicking **Approve** uploads an unhosted design to WordPress, then marks the Pin **Approved** after the upload and validation succeed. Failed uploads leave the Pin unapproved. Existing public URLs are reused. You can keep clicking **Approve** on other cards while an upload runs, or check several cards and choose **Approve selected** (up to 200). The saved approval queue uploads one image at a time and shows **Queued**, **Uploading…**, then **Approved** per Pin. Refreshing the page preserves the queue. Cancel a waiting approval to edit that Pin; a running upload must finish first. One failure does not stop the remaining Pins, and errors appear on the affected cards under **Needs attention**. Failed requests require an explicit retry. If an upload result is unknown after a timeout or app restart, check the WordPress Media Library. If the image exists, use its public URL in the editor, then approve normally. If it is missing, choose **Retry upload & approve** on the card or in the editor and confirm that you checked. This queues one new attempt; repeated clicks while queued or uploading do not upload again. Another unknown result requires another review. The editor labels each design **Local only** or **Uploaded**, preserves the finished WebP, and offers **Download WebP**.

1. Click **Connect WordPress** in the Pin editor or Connections.
2. Click **Connect with WordPress**, sign in to your site if needed, and approve the application named Pin Studio. WordPress returns to a one-time loopback callback on this Mac; Pin Studio verifies the selected site and completes the connection automatically. You do not need to copy a password. If popups are blocked, click **Continue to WordPress**. Connection attempts expire after ten minutes and can be cancelled. The alternative **Connect manually with an application password** accepts a generated application password, not your usual WordPress login password.
3. Leave **Remember securely in macOS Keychain** checked to reconnect across restarts. Without it, the connection lasts for this server session. Credentials are never stored in SQLite or returned by `/api/state`. **Disconnect & forget connection** removes the saved Keychain item. WordPress lets you revoke the application password from your profile.
4. Review the design, then click **Upload image to WordPress**. Alternatively, click **Approve** on the card or in the editor to upload and approve in one step. Both actions send the WebP to the public Media Library when it is not already hosted. The upload includes the Pin title and alt text. Repeat clicks reuse the existing upload.
5. If you change your mind, **Remove public upload** deletes an image uploaded by Pin Studio and keeps the local artwork. Images referenced by exported, uploaded, scheduled or published Pins cannot be removed here. Removing a Pin from the library alone keeps its public media; manage that upload in the editor first.

You can also use an existing public image URL and click **Use this URL**. Images hosted outside Pin Studio do not have a removal button. Remove an app-owned public upload before replacing its artwork; the app blocks replacement until that upload is removed. Replacing artwork linked to an externally hosted URL clears the URL without deleting the external file. Keep public image URLs available through publication.

### Clean up published Pin uploads

The **Clean up WordPress** button in the header opens a review for the selected website. It lists only WordPress attachments recorded as Pin Studio uploads, with local artwork still available, after every referencing Pin’s publish time has passed. Direct-API Pins must have status Published. CSV Pins must belong to a batch marked uploaded; check their publication on Pinterest and tick the confirmation before removing their images. Drafts, future Pins, uncertain outcomes, unfinished CSVs and images with active approval jobs are excluded, including shared images and Removed history.

Select up to 200 images and click **Permanently remove … images from WordPress**. A saved background queue checks the attachment ID, original source URL, Pin Studio filename and unattached WordPress post field again before deleting it. A waiting cleanup can be cancelled; a running deletion must finish. Local JPEGs/WebPs, Pin statuses, publish times, manual approvals and CSV history stay saved. Cleaned Pins show a note in the library. Old batches whose images have been removed cannot be downloaded for reuse.

Errors leave local records and URLs intact and do not stop the remaining jobs. The app does not repeat an interrupted deletion automatically. On an explicit retry, it first checks WordPress; an attachment already confirmed missing is reconciled locally without issuing another DELETE. Only WordPress’s [explicit missing-post response](https://developer.wordpress.org/reference/classes/wp_rest_posts_controller/get_post/) is accepted for that recovery. No cleanup is started merely by opening the dialog or installing the update.

## Automatically reschedule overdue local Pins

In **Schedule** or **Connections**, use **Automatic rescheduling** for the selected website. The saved per-website switch enables a background check on startup and every minute while Pin Studio is running. **Move overdue Pins now** runs the same check immediately.

The planner moves overdue local drafts and approvals to a suitable later New York day within the Pin’s original calendar month. It uses 18:00–05:00 the following morning in Europe/Brussels (CET in winter, CEST in summer). Editor timestamps remain in New York time, with the equivalent European time shown alongside them. CSV publish dates use Europe/Brussels wall-clock time (CET/CEST), including the correct European calendar date. It allows up to 22 Pins per account/day under the approximate daily target, and keeps at least 48 elapsed hours and a two-day New York date difference between the same canonical URL. It counts existing dated drafts, future reservations and removed publication history. It chooses the earliest suitable day, keeps the old hour/minute when possible, and otherwise finds an unoccupied time. Other future Pins are kept in place.

Existing approval status, saved manual article-rule exceptions, artwork, hosted images and metadata are preserved. Unapproved drafts still follow season and Limited rules. A missed Pin returns to draft with a new date; rescheduling does not approve it or retry publishing. Direct-API scheduled Pins keep their existing 15-minute publishing grace window. Exported/prepared CSVs, uploaded and published Pins, uncertain outcomes, removed Pins, Pins locked to a batch, and active upload/cleanup work are excluded. This does not update a schedule already sent to Pinterest.

If no suitable later date remains in that month, the Pin keeps its date and appears under **Needs attention** with the reason. Cards show the original date after an automatic move, and the settings panel lists recent moves. The audit is saved in `reschedule_events`. Editor saves include `schedule_expected` so saving unrelated copy from an editor opened before the move keeps the automatic date; an explicitly changed date still wins.

Read-only `GET /api/reschedule-preview?site=KUC` previews the current plan. `POST /api/auto-reschedule` with `{site, enabled}` saves the setting and processes overdue Pins when enabled. `POST /api/reschedule-now` with `{site}` runs for an enabled website. These endpoints require the existing CSRF token for writes and perform no WordPress uploads or Pinterest publication.

## Existing direct-API Pins

Existing drafts remain in the legacy API workflow. The editor offers **Switch to CSV**, after which you supply a board name and a public image URL. Pins with uncertain publishing outcomes must be checked on Pinterest first. Direct-API publishing still requires a valid Pinterest token and permission. Its publishing switch does not send CSV Pins. Once a CSV is accepted by Pinterest, your Mac does not need to stay awake for that batch's schedule.

## HTML workspace

The GUI is served at **http://localhost:8765** by `server.py`. Start the app using the command above or double-click `Start Pin Studio.command`; opening `static/index.html` directly does not connect to the Python API.

- **Pin library:** browse image cards, search titles and descriptions, and filter drafts, scheduled pins, published pins, or pins needing attention.
- **Articles:** browse article photos and excerpts, search your imported content, and create a draft from an article.
- **Schedule:** use the monthly calendar or chronological list to review pins. The Today button returns to the current month. Publishing is paused until you explicitly enable it; this switch applies to all websites.
- **Pin editor:** upload an image or choose a template palette, edit metadata, see character counts and a scheduling checklist, and save or approve. Scheduled pins can be returned to draft. Exported, uploaded and published Pins are read-only.
- **Connections:** connect WordPress image hosting, add websites, and back up your library. The legacy direct Pinterest token form is under Advanced.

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

This version includes multi-site article import, local template rendering, public-image linking, optional WordPress media uploads, editable metadata, exact seasonal date ranges, per-article annual URL limits, approval, persistent queue, tracked Pinterest CSV batches of up to 200 Pins, and the earlier direct-API publishing integration. It does not yet include AI image/copy generation, folder auto-matching, OAuth sign-in/token refresh, analytics, or a macOS background service. It does not import or alter BlogToPin's queue.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests use an isolated temporary database and mock Pinterest. They never publish real pins.

## CSV and hosting references

- https://help.pinterest.com/en/business/article/bulk-upload-video-pins
- https://developer.wordpress.org/rest-api/reference/media/
- https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/

Tests use isolated databases, including an older-schema migration fixture, and mock outbound WordPress/Pinterest requests. They never upload real media or create real Pins.

## New York scheduling timezone

The editor, library, calendar and seasonal eligibility use **America/New_York** regardless of the Mac/browser timezone. Enter New York wall-clock time; the server converts it to UTC for internal storage. Pinterest CSV exports convert the scheduled instant to **Europe/Brussels**, using CET in winter and CEST in summer. For example, December 6 at 12:00 EST exports as `2026-12-06T18:00:00`; December 6 at 23:00 EST exports as `2026-12-07T05:00:00`. The European calendar date rolls over when needed. Downloaded files are named with `-CET-CEST.csv`. Existing saved batch snapshots remain unchanged; downloads convert only their publish-date cells, including older New York and UTC snapshots. EST/EDT changes are automatic. A nonexistent spring-forward time is rejected. A newly entered time in the repeated fall-back hour uses its first occurrence; saving an unchanged existing time preserves its original exact instant.

The timezone migration updates existing Pin timezone metadata and rechecks seasonal approvals. It preserves all existing `scheduled_at` instants and exported CSV snapshots. Existing times display in New York time; edit a future Pin if you want to move its actual publication time.
