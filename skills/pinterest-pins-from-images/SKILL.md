---
name: pinterest-pins-from-images
description: Read supplied Pin artwork, including ChatGPT-created images, match its visible text and subject to published website articles, clean embedded image metadata with the existing WebP script, and create local Pin Studio drafts. Use when the user provides a folder of finished Pin images to turn into Pins.
---

# Create Pins from supplied images

The user provides an image folder for each run. Ask for the folder if none is supplied; do not reuse a previous folder or a conversion script's hardcoded default. Accept the supplied ChatGPT artwork as the intended design. Preserve the originals and the visible design.

Default delivery is **local Pin Studio drafts**. Image hosting happens only when the user clicks **Upload image to WordPress** in the app. Creating drafts, connecting WordPress, saving, or approving must not upload images. Approval, CSV creation, scheduling and publishing require a separate request.

## Inspect the images

1. Establish the folder, requested count and website from the request and current conversation. Recognize Keep Up Cooking (`keepupcooking.com`) and Mia Wanders (`miawanders.com`). Use visible site branding as evidence. If the site is still ambiguous, ask while continuing inventory and visual inspection.
2. Inventory the supplied folder using the helper below. It reads files without changing them and produces a JSON inventory and numbered contact sheets. Recursion is opt-in. Exclude hidden files and generated output. Exact duplicate files are identified; the difference hash is only a comparison aid, never proof of a topic or duplicate.

   ```sh
   python3 <this-skill>/scripts/inventory_images.py --folder <provided-folder> --output-dir <run-directory>/inventory
   ```

3. View every relevant contact sheet, then open individual images at full resolution when text or content is unclear. Read the actual overlay, dish or destination, ingredients or landmarks, counts and method cues. A filename is a clue; it is not enough to assign an article. Do not invent text that is unreadable.
4. Keep a `matches.json` manifest with each source path and SHA-256, visible overlay, subject, selected site, verified article URL/ID, matching evidence, decision, prepared file and eventual draft ID. Use decisions such as `verified`, `ambiguous`, `unmatched`, `duplicate`, or `ineligible`. Preserve this record across retries.

## Find the exact article

- Fetch Pin Studio's `GET /api/state` and keep its CSRF token in memory only. Use the matching site's local article library to shortlist candidates. Discover the correct WordPress connector and confirm the candidate's published content and canonical permalink. Use public website retrieval when no suitable connector exists.
- Match the specific promise, not just a broad ingredient. Lotus seed preparation, lotus seed paste and lotus seed dessert are different destinations. Making noodles differs from a noodle soup recipe. Verify roundup counts, recipe method, ingredients and any time or difficulty claims shown in the artwork.
- Use the supplied artwork directly. A verified topic match does not require the image to be a photograph from the article. The image must still faithfully represent the article's subject and promise; do not describe an AI illustration as an actual photograph of the author's dish or location.
- Do not fabricate a URL from a title. Verify the published canonical destination and correct domain. If a verified article is missing locally, import that exact URL with `POST /api/import` for its site.
- Check blacklists, exact season ranges, existing active Pins and Removed. Reuse an existing draft only when its identity is established from the manifest or image evidence. Skip a source already used for the same Pin. Several distinct designs may link to one article when they provide useful variants.
- Leave uncertain matches out of the app and report the candidates or missing evidence. Complete the other verified matches; do not substitute a loosely related article or generate replacement artwork just to reach a count.

## Prepare metadata-clean WebPs

Use the existing script installed with the companion Pin skill:

```sh
python3 ~/.codex/skills/pinterest-create-pins/scripts/prepare_pin_images.py --check <selected-images...>
python3 ~/.codex/skills/pinterest-create-pins/scripts/prepare_pin_images.py --output-dir <run-directory>/webp <selected-images...>
python3 ~/.codex/skills/pinterest-create-pins/scripts/prepare_pin_images.py --check <prepared-webps...>
```

This exports static WebP copies, removes embedded metadata including detected AI-source/C2PA metadata, and caps each output at 1,000,000 bytes. It preserves the input files and image dimensions. Use it for the user's request to remove the AI-generated file tag. Keep the original marker report and source origin in the internal manifest.

- When inputs share a stem, copy only the selected files into a staging directory with unique names before conversion. Leave original filenames and folders untouched. Quote paths and pass filenames explicitly; do not use a converter's remembered folder or renaming defaults.
- `mw-to-webp.py` in the user's `mia-code` workspace is another existing converter. If the user names it specifically, run it against staged copies with explicit `--folder`, `--name 0`, `--resize 100` and `--under-800kb yes`; then audit its exports with the preparation script. Its dependency and conversion defaults must be checked before execution.
- View each finished WebP. Confirm legible text, accents, orientation, full composition, static format, size, and no embedded provenance markers reported by the script. Keep the supplied design; flag a layout defect rather than silently redesigning it.
- Metadata cleaning does not verify that Pinterest's own AI label, an invisible pixel watermark, or a visible label has disappeared. If the requested tag is visible in the artwork or in Pinterest's UI, distinguish that from file metadata and address the actual requested surface. Do not promise that re-encoding prevents a platform label.

## Write copy and save local drafts

Read [the installed Pin Studio workflow](../pinterest-create-pins/references/pin-studio.md) for the live app and request schemas. Use its local-draft instructions. The supplied-image workflow above determines the artwork and article match.

- Title: up to 100 characters, specific dish or place early, aligned with the visible overlay and article.
- Description: up to 500 characters, natural language with supported details and a fitting invitation to read or save.
- Alt text: up to 500 characters, based on the final image and meaningful overlay. Describe an illustration or collage accurately.
- Link: the exact verified article URL. Board: an exact verified name from the selected account. Leave unverified boards blank and report them.
- Dates: use `America/New_York`, including DST and configured season boundaries. Set only requested or supportable proposed times; leave dates blank when no date range is established. This user's CSV workflow preserves the New York wall-clock value exactly: 14:45 exports as 14:45. Internal UTC storage is handled by the app.

Before creating records, reconcile the manifest, source/prepared image hashes and app library to avoid repeats. Do not modify exported, uploaded or published records.

1. Create each verified draft with `POST /api/create` and immediately record its returned ID in the manifest.
2. Save its copy using `POST /api/save`, then attach the prepared WebP using `POST /api/image`. Include the current CSRF token in the header without logging or saving it.
3. Keep `media_url` empty. Do not call hosting endpoints, Cowboy uploads, approval or publishing tools.
4. Fetch final state and verify each ID belongs to the correct site/article, remains `draft`, retains the saved copy, has local artwork and WebP available, and has an empty hosted URL. Load its local preview. If an operation fails after creation, recover with that ID instead of creating another record. An uncertain create result must be reconciled before retrying.

Report the number and names of created drafts, skipped/ambiguous images with reasons, and any missing board or date fields. State that artwork is local. Creating this skill alone does not authorize running it on an old folder or creating a live batch.
