# Fretbook

A small static React app for writing guitar tab the way you would in a notebook:
six string lines, and you type fret numbers onto them to record a chord shape or
a run of fingerings.

## Run it

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # static output in dist/
npm run preview  # serve dist/ the way the server does
npm run lint
npm test

npm run stack       # the whole thing in Docker, as the VPS runs it
npm run stack:logs  # follow both containers
npm run stack:down  # stop them

npm run deploy:local  # the full deploy: verify, start, smoke-test, then watch
```

`deploy:local` runs the phases [the CI workflow](.github/workflows/deploy.yml)
runs against the VPS — lint and build, then the images, then a smoke test of
`/api/health`, `/api/sheets`, the editor and one sheet — and then stays, tailing
both containers: errors highlighted and counted, healthcheck probes hidden, and
a banner whenever a container restarts or a healthcheck turns. Ctrl-C leaves
the stack running. `--no-verify` skips the first phase, `--all` keeps the
probes, `--down-on-exit` tears it down when you stop watching.

Saved sheets live in a private R2 bucket and are read by the backend over the
S3 API. The saved-sheet list needs a signed-in user and a backend serving `/api`. `npm run stack` brings that up
in Docker on :8080 and the dev server proxies to it; the script checks the
credentials first and tells you how many notes came back, since a stack without
them comes up perfectly well and simply shows nothing. Those credentials live
in `docker/app/.env` — copied from
[`docker/app/.env.example`](docker/app/.env.example), which says what each
value is for, and git-ignored once it holds real ones. Everything else — which
is most of the app — works without any of it.

## Writing tab

- Click any position on a string and type a fret number (`0`–`24`), or `x` for
  a muted string. Typing a third digit pushes the first one out.
- Arrow keys move between strings and positions, skipping group markers.
- Strings run high **e** (top) to low **E** (bottom), in standard tuning.
- A row starts with 32 positions. The **+** and **−** at its end add or remove
  8 at a time; **−** stops at the last column that belongs to a group. The bin
  below them deletes the row. A sheet always keeps at least one row.
- **+ New row** at the foot of the sheet adds another. Each row scrolls on its
  own, and can be given a label in the box at its left.
- **Notes**, above the staves, is a folding text box for anything the tab
  cannot say: a tuning, a capo, what to listen for.
- **Undo** takes back up to the last five actions. A run of typing in one place
  counts as one.

### The buttons over a position

Selecting a position brings up a bar of buttons above its column:

- **Copy previous position** fills it with the last written position before it,
  symbols included, looking back into earlier rows if it has to.
- **Start a new group** and **Play a group here**: see *Groups*.
- **Copy a section**: press where the section ends, then press any highlighted
  position, on any row, to paste it starting there. A paste writes over notes
  and can lengthen the row, but never covers a group marker. Symbols come
  along, and so do arcs with both ends inside the section. <kbd>esc</kbd>
  cancels.
- **Delete this position**, and **add a position** after it (or before it, on
  the first one). Arcs and symbols move with their notes.

A written note also gets an arc button and a zigzag button:

- **Arc**: press it, then a highlighted position on the same string, to join
  the two. It reaches as far as the nearest group edge. An empty position takes
  the note's fret; one that holds a note keeps its own. A note has at most one
  arc on each side, and drawing the same arc again removes it.
- **Zigzag** puts that symbol over the note, or takes it off.

Erasing a note removes its arcs and its symbol.

### Groups

A group is a passage written once and played as often as you like.

- Press **Start a new group** on its first position, then press its last.
  Pressing anywhere else cancels. Groups cannot overlap or nest.
- The closing marker carries the count: press `x1` and type how many times the
  group is played.
- Press either end of a group to open it. This shows its one-letter name, edited in
  place, and a button to delete it. Renaming a group renames it everywhere.
- **Play a group here** turns a position into a reference to a group written
  elsewhere, with its own count. The arrow on a reference unfolds the group's
  notes in place.
- Deleting a group keeps the notes inside it, and turns its references back
  into empty positions.

### Reordering rows

The **pencil** in the bottom-left panel turns on row editing. Press a row to
pick it up, then press another row to swap the two, or a line between rows to
move it there. Pressing the held row again or <kbd>esc</kbd> puts it down.
Pressing the pencil again, or the empty page, leaves the mode.

### Hearing what you wrote

The **speaker** in the toolbar sounds each note as you write or press it. Notes
are synthesised (a Karplus-Strong plucked string), so there are no audio files.
The setting is off on every visit, since a page should not make noise unasked.

### Playing it live

The **screen** button asks for a tempo and plays the sheet full screen, with the
tab sliding under a fixed playhead.

- Rows play top to bottom. A group repeats as many times as its count, and a
  reference plays the group it names.
- One position is one beat, after a silent four-beat lead-in. With sound on,
  each position is sounded as it is reached.
- <kbd>space</kbd> pauses, <kbd>←</kbd> / <kbd>→</kbd> move four beats at a
  time, <kbd>↑</kbd> / <kbd>↓</kbd> change the tempo by 5, <kbd>home</kbd>
  returns to the start and <kbd>esc</kbd> leaves.
- **Simple mode** hides everything but the tab and an **Exit** button.
- The tempo is not saved with the sheet.

## Importing and exporting

**Export** downloads the sheet as a `.json` file, and **Import** opens one. The
file holds everything: title, notes, rows, groups, arcs and symbols. Only the
current format, version 14, is accepted.

## Saving sheets

Sign in with Clerk to save and open your own sheets. The sheet's title sits
centred in the toolbar; the pencil beside it makes it editable. Titles are
lowercase letters, digits and spaces, up to 40 characters, and the spaces
become underscores whenever the sheet is written out (export, save, browser
draft) and turn back into spaces when it is read in. **Save** (the disk icon)
asks to confirm saving under that name, and needs a title; **Sheets** (the
list icon) lists the signed-in user's library. Open a sheet to update or delete
it. Free accounts can save up to three sheets; a one-time $5 purchase lifts the
limit for good. Sheet URLs
are private to their owner, even when bookmarked or shared.
Signed-out users can use the editor and export JSON, but have no saved-sheet
list or persistent browser draft. Signed-in drafts are kept separately per user
in the browser; saved sheets live in R2 and can be opened on other devices.

The browser sends a Clerk session token to Flask for every sheet request. Flask
verifies the token and uses its stable user ID (`sub`) to access only
`sheets/<user_id>/<name>.json` in the private R2 bucket. It lists objects by
prefix and sends sheet JSON to the browser. The R2 token needs Object Read &
Write access, including list access. Responses are private and not cached.
Concurrent saves are serialized between the workers in the single backend
container. Multiple backend replicas would need a shared lock.

### One-time purchase

Saving past the limit offers a $5 purchase. `POST /api/purchase` creates a
Stripe Checkout page, which opens in a new tab so the sheet stays open. Once
paid, Stripe calls `POST /api/stripe/webhook`, which sets `plan: "lifetime"` in
the buyer's Clerk public metadata. Flask asks Clerk for it only when an account
at the limit saves a new sheet. The price is `PRICE_CENTS` in
`docker/app/backend/app/purchases.py`; the popup's text states it too.

Each environment needs its own setup, a Stripe sandbox for dev and live mode for prod:

1. Stripe: create a restricted key (`rk_…`) with write access to Checkout
   Sessions only.
2. Stripe: add a webhook endpoint at `https://<domain>/api/stripe/webhook` for
   `checkout.session.completed` and `checkout.session.async_payment_succeeded`,
   and copy its signing secret (`whsec_…`).
3. Clerk: copy the secret key (`sk_…`) of the same instance as the publishable key.
4. GitHub: save them as the repository secrets `DEV_STRIPE_SECRET_KEY`,
   `DEV_STRIPE_WEBHOOK_SECRET` and `DEV_CLERK_SECRET_KEY`, and the same three
   with `PROD_`. A deploy stops early if its three are missing.

Locally, put them in `docker/app/.env` without the prefix and run
`stripe listen --forward-to localhost:8080/api/stripe/webhook`.

Refunds are made in Stripe and do not remove access; delete `plan` from the
user's public metadata in Clerk for that. Setting it by hand grants access.

### Public sheets

`/sheets/public/<name>` opens a sheet anyone can read, signed in or not. Flask
serves it from `sheets/public/<name>.json` in the same bucket, through
`GET /api/sheets/public/<name>`, with no session token. Names follow the same
rule as saved sheets (lowercase letters, digits, single underscores). There is
no API for writing them: put the JSON into the bucket directly, for example

    aws s3 cp song.json s3://fretbook-notes-prod/sheets/public/song.json \
      --endpoint-url "$FRETBOOK_R2_ENDPOINT" --profile r2

A public sheet opens without Update or Delete; signed-in readers can **Save** a
copy into their own library. Clerk user IDs always start with `user_`, so no
user's private prefix can be `sheets/public/`.

Local Docker setup requires `VITE_CLERK_PUBLISHABLE_KEY` and
`CLERK_AUTHORIZED_PARTIES` in `docker/app/.env`; the latter is a comma-separated
list of the browser origins allowed to authenticate, such as
`http://localhost:5173,http://localhost:8080`. The deployment workflow uses
the selected site's HTTPS domain. The publishable key must belong to the same
Clerk instance as the frontend.

Existing shared objects under `notes/` and `notes.json` are left untouched but
are not shown in private libraries. The legacy `notes:*` CLI commands operate
on those old shared objects; they do not manage private sheets. Import an
exported JSON sheet and save it while signed in to add it to a private library.

R2 has no object versioning here, so updating or deleting a saved sheet is
final. Export JSON if you need a separate copy.

## Layout

```
src/
  main.jsx                   sign-in provider, and which page a path opens
  App.jsx                    the sheet's state, undo, toolbar, autosave
  components/
    TabEditorV2.jsx          the staves, and what is being worked on in them
    Cell.jsx                 one position on one string
    CellMenu.jsx             the buttons over a selected position
    ActionBar.jsx            the floating bar those buttons stand in
    DeleteBar.jsx            the same bar, for deleting a group or reference
    GroupCover.jsx           the name laid over an open group
    StaffOverlay.jsx         the SVG arcs and symbols over a staff
    LiveMode.jsx             the full-screen player
    MemoSection.jsx          the sheet's notes
    SheetTitle.jsx           the title and its edit box
    NoteIndex.jsx            the list of saved sheets
    PublishMenu.jsx          the confirmation for Save, Update and Delete
    PricingPopup.jsx         the one-time purchase
    PurchaseReturn.jsx       the page Stripe returns to
    AuthControls.jsx         login and the account menu
    Popover.jsx              the anchored panel the menus share
    icons.jsx                the drawn button symbols
  tutorial/                  the walkthrough behind the ? button
  utils/
    cell.js column.js row.js the model: cells in columns in rows
    tabV2.js                 edits to a sheet's rows
    sheet.js                 arcs, symbols, and reading and writing JSON
    staffDisplay.js          a row as drawn, with references unfolded
    history.js               the undo stack
    live.js                  the sheet as a flat run of beats
    audio.js                 fret to pitch, and the plucked string
    layout.js popover.js     drawing geometry, and where a panel sits
    files.js route.js        sheet names, downloads and URLs
    notes.js purchase.js     the /api calls
docker/                      the backend and proxies; see docker/README.md
```

A sheet is `{ rows, ties, marks }`. Each `Row` owns a run of `Column`s, and each
column holds one `Cell` per string. Groups are not kept separately: a column
can be marked as a group's start, its end, or a reference to one, and a group's
name is what links it to its references.

Rows, columns and cells are immutable. An edit returns a new sheet, or the very
same one when nothing changed, which is how callers tell. Ties
(`{ row, string, from, to }`) and marks (`{ row, col, string, symbol }`) point
at positions by number, so any edit that moves positions must also pass them
through `remapRow` in `utils/sheet.js`.

TODO:
- Mb create new arrangement section, that arranges certain groups, and groups section exist purely for grouping rows. 
- Once undo button is added, disable remove section confirmation 
- Add guitar fretboard popup where you can play notes on the fretboard and it plays out loud.
- Add option to copy whole rows
- This note displays always when clicking 'open my sheet': "Your saved sheet uses an unsupported format. It has been kept in browser storage; changes on this page will not be autosaved." 
- play with idea of no arrangement section, make main view arrangement as well. 