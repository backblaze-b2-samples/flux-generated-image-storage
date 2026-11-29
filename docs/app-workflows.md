<!-- last_verified: 2026-11-29 -->
# App Workflows

User journeys inside the application.

## Generate Images

- User opens `/generate`; the user field starts from the Settings default (`demo-user`), and "Use these settings" on an image pre-fills prompt, seed, steps and resolution from its manifest entry
- Enters a prompt (placeholder: "A ceramic teapot on a wooden table in morning light, product photo"), picks resolution (768 locally, 1024 for the reference run), steps (1 to 4, default 4) and images (1 to 4, default 2); seed blank means random, still recorded
- Submit queues one job (202); the Current job card shows queued, model load (the first run downloads the pinned weights from huggingface.co), each step, then saving to B2
- On success the card shows the new images through short-lived links, each linking to its detail page; the job also appears in Recent jobs, and the card re-attaches to a running job after a reload
- A failure (model stack missing, terms not accepted, out of memory) shows the error and leaves nothing in B2
- See: [Image Generation](features/image-generation.md)

## Find an Image

- User opens `/` (Library): every image from the manifests, newest first, with tier, AI-generated badge, user, seed, size and a thumbnail loaded through a short-lived link
- Filters by user and tier, or searches prompt and image id (debounced); the grid stays on screen while a new filter loads
- Clicks an image to open `/image?user=&id=`: the image, its full manifest entry (current key in either tier, sidecar key, SHA-256, seed, model revision, quantization, device, versions) and actions
- **Get link**: picks 5 min, 15 min or 1 h and creates a presigned link to copy
- **Delete**: a confirm dialog, then the manifest line and every stored version of the PNG and sidecar are removed
- See: [Image Library](features/image-library.md)

## Archive Older Outputs

- User opens `/archive` (or "Preview archiving" on a recent image, which pre-fills the user and its age in days)
- Chooses all users or one, optionally sets Older than (empty means 30 days) and As of (empty means now; a future date previews aging); dry run is on by default
- "Preview moves" lists each image that would move and its archive key; turning dry run off and running "Archive now" copies, verifies, rewrites the manifest and deletes the recent copies
- The result card shows the cutoff, how many recent outputs stay and how many orphans were removed; the Library shows the moved images with tier `archive` and they still open and get links
- See: [Archive Age Job](features/archive-age-job.md)

## Erase a User

- User opens `/users`: a table of users with image counts per tier, bytes stored and last generation time
- In "Erase a user", chooses a user; with dry run on, "Plan erase" lists every stored version and delete marker that would be deleted, and nothing changes
- Turns dry run off and clicks "Erase user"; a dialog asks to type the user id, then every version is deleted, the scope is listed again, and an audit record is written
- The result shows `completed` with the audit key; the user disappears from the table and the Library, and the audit log below lists the erase (ids, counts, remaining versions, status, never prompts)
- If a generation job for the user is queued or running, the erase is refused with a message to retry after it finishes
- See: [User Erase](features/user-erase.md)

## Browse the Bucket

- User opens `/files` (Bucket Explorer): the 100 most recent objects in the whole bucket in a tree, with a visible, escalating loading message and a notice when the list is capped
- Clicking a file opens its preview with metadata; "Detailed metadata" shows checksums, image dimensions and, for generated PNGs, the `ai_generated`, model, revision, quantization, seed and image id text chunks
- Download works for every object; Delete works too, except under `flux/outputs/`, `flux/manifests/` and `flux/audit/`, where the API answers 409 and the message points to the Library (images), the Users page (erase) or says audit records are append-only
- See: [Bucket Explorer](features/file-browser.md)

## Change Preferences

- User opens `/settings`; the form opens pre-filled with the current theme, default user and default link lifetime
- Default user must match the API's user rule; the link lifetime is 5 min, 15 min or 1 h
- Saving applies the theme immediately and stores the other two in this browser; Generate and the Get link dialog use them the next time they open. A blocked browser storage shows a warning instead of a false success
- See: [Settings](features/settings.md)
