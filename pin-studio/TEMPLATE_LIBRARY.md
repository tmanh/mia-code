# Reusable editable Pin templates

Open **Template library** in the sidebar. There are 27 starter styles inspired
by the supplied travel and recipe references: 20 travel and 7 food styles.
Each reference has its own composition on a roughly 9:16 canvas. The photo
shapes, text panels and type proportions follow the examples. The earlier 2:3
photo-led layouts remain available for work that needs at least 70% photography.

Choose **Preview with article** to see layouts with photos from a particular
article. The default reference previews use the original Bruges and recipe
photos when available on this Mac. Preview wording and example photos are not
carried into a new Pin.

Choose **Use template** and select an article. The Pin editor has a zoomable
canvas and tabs for **Design**, **Text**, **Photos**, and **Pin details**.
The text on the artwork is separate from the Pinterest title and description.
Click text on the canvas or choose its location in the **Text** tab, including
small notes and callouts. Press Enter to add a line break. Select the characters
you want to format, then choose a font, size, color, bold or italic. Use the
text box controls to style or align the entire location. Drag it on the canvas,
use the arrow keys to nudge it, or enter its offset.

If a template has a website footer, it uses the domain of the Pin's selected
website. You can format and position the footer just like the other text boxes.

In **Photos**, choose a slot and an article photo. Drag the canvas to adjust
the selected slot, or use the focus and zoom controls. You can also reset its
crop or swap it with the next slot. Click **Save draft** to save the design.
The recipe frames and decorations are drawn from vector paths. Finished Pins
are exported as WebP images.

**Save as template** stores the current layout, colors, typography and heading
position in the selected website's library. It does not carry the old Pin's
wording, article, photos, destination or schedule into a new Pin. A thumbnail
of the example design is kept for recognition. Templates are reusable recipes;
each generated Pin stores its own editable settings and original photo files.
Archiving a saved template hides it from future selection and keeps existing
Pins editable. Starter templates remain available.

Every reference template has designated areas for its editable text. Use
line breaks for stacked headlines and the font and alignment controls to
adjust the composition. The circular and arched masks use the selected article
photos; changing their photos does not require rebuilding a flattened image.

Template selection, previews, saves and draft generation do not upload images
or approve Pins. Existing approval, hosted-image and exported-Pin protections
continue to apply.

## Prague editorial collection

Ten additional presets adapt the supplied Prague posters into photo-led layouts.
Default visible photography covers 70.3–76.3% of the full 1000 × 1778 canvas,
including the arch masks and excluding text, borders, panels and branding.
The headline panels are more compact than in the references to satisfy the
regular 70% photo rule. Moving or enlarging text over a photograph can lower
coverage; each render reports the actual `photo_coverage`.

| Preset ID | Template |
|---|---|
| `travel-prague-after-dark` | After dark · navy & gold |
| `travel-prague-christmas` | Christmas · gold masthead |
| `travel-prague-sunrise` | Sunrise to sunset · framed duo |
| `travel-prague-beyond` | Castle & beyond · asymmetric |
| `travel-prague-views` | Beautiful views · forest & gold |
| `travel-prague-explore` | Eat, drink & explore · three photos |
| `travel-prague-bucket` | Bucket list · navy ribbon |
| `travel-prague-first` | First time · framed question |
| `travel-prague-fairytale` | Fairytale · burgundy double arches |
| `travel-prague-guide` | Travel guide · number & banner |

Gallery examples use original photos from the imported Prague article. Their
wording, claims and sample photos are never copied into new Pins. All presets
are available for both websites, and the footer uses the selected website’s
domain. Each layout supports individual editable text locations, colors, rich
text, original article photos, per-slot focus/zoom and saving a custom template.
Existing Pins and saved templates keep their own settings.

## Use from the Pinterest creation skill

Use the running app's API. Get the CSRF token from `/api/state` and send it as
`X-CSRF-Token` on JSON POST requests; keep it in memory.

1. `GET /api/templates?site=KUC` (or `MW`) returns `{templates: [...]}`. Each
   item has `id`, `name`, `category`, `description`, `builtin`, `photo_count`,
   and `settings`. Prefer a suitable saved template or the user's chosen style.
   Starter IDs and supported options are discoverable; do not hardcode a stale
   catalog. Builtin categories are suggestions, not restrictions by website.
2. Verify the article and use `/api/article-photos?article=...` to select original
   photos from that exact article. Create a CSV draft using `/api/create` and
   save its metadata through `/api/save` as usual.
3. Call `POST /api/template` with the draft's `id`, selected `template_id`,
   verified `photos` (up to three for library compositions), and short display
   copy in `editorial_text`. New Pins use their own article title by default;
   example wording shown in the gallery is never copied into a new Pin.

```json
{
  "id": "the-existing-draft-id",
  "template_id": "food-editorial",
  "photos": ["https://the-exact-article-photo-url"],
  "editorial_text": {
    "eyebrow": "A short supported hook",
    "headline": "Actual dish or place",
    "subhead": "A verified supporting detail",
    "caption": ""
  }
}
```

Library text limits are 80, 100, 100 and 100 characters respectively. Legacy
editorial layouts retain their earlier limits. Library compositions repeat a
selected photo when fewer photos than slots are available; prefer distinct
verified views when useful.

Optional overrides are `ink`, `paper`, `accent` (six-digit hex colors),
`typography: {family, scale, align, uppercase}`, `motif`, and `photo_focus`.
Families are `reference`, `editorial`, `classic`, `modern`. Scale is 0.7–1.3.
Alignment is `reference`, `left`, `center`, or `right`. For older layouts, motifs are `rules`, `brush`, `leaves`, `label`.
`photo_focus` maps a selected URL to `{x, y, zoom}`: x/y range 0–1, zoom 1–2.5.
`photo_slot_focus` accepts the same values by slot as an array, so two slots
can crop the same source differently. `GET /api/state` lists the text roles
for each layout under `template_text_roles`. Key `text_layers` by these roles
to override `font`, `scale` (0.5–1.8), `color`, `align`, and `x`/`y` offsets
in canvas pixels. `text_runs` maps each role to an ordered array
of non-overlapping selections, using Unicode character offsets `start` (inclusive)
and `end` (exclusive) in that role's text. Each selection can specify `font`,
`scale`, `color`, `bold`, and `italic`. The Pin keeps these settings when reopened.
Existing `photo_crops` still support isolating the photograph from an article's
finished graphic. Preserve those verified crops. Never include old overlay
text as part of the photograph.

After the first render, `/api/template` without `template_id` updates the Pin's
own saved design. `/api/template-preview` accepts the same options and returns
the clean background, transparent text layer, positioning bounds and coverage
without changing the Pin record. The original source photos, crops, focus,
display text, type settings and layout are saved in `template_settings`.
Do not edit that field directly or attach a flattened replacement afterward.
Download and audit the finished local WebP. The reference designs preserve the
example proportions, including larger title areas. For regular generation with
a 70% minimum, use a photo-led layout and verify `photo_coverage >= 0.7`.
Leave newly generated Pins as drafts with an empty public image URL.

`POST /api/template-save` accepts `{pin_id, name, category, description}` and
creates a saved recipe from an already editable Pin. `name` is 1–80 characters,
description up to 200, and category is `food`, `travel` or `general`.
`POST /api/template-archive` accepts `{id, site}` for a saved template.

The catalog and saved templates live in the app's existing data directory and
SQLite database. The source preset list lives in `template_library.py`; it is
included by the Mac app builder.
