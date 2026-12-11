# Live Handwritten AI Tutor API

Platform-agnostic streaming contract for Lucid Pie web and the future mobile app.

## Endpoint

```
POST /api/live-tutor/stream
Authorization: Bearer <JWT>
Content-Type: application/json
Accept: text/event-stream
```

### Request body

```json
{
  "question": "Why is merge sort O(n log n)?",
  "conversation_history": [
    { "role": "user", "content": "..." },
    { "role": "assistant", "content": "..." }
  ],
  "context": "Optional study notes / cheatsheet excerpt (plain text or markdown)",
  "session_id": "Optional LucidNotes session id — server loads notes if context is empty"
}
```

Aliases accepted: `message` for `question`, `history` for `conversation_history`, `notes` for `context`.

### Response: Server-Sent Events

Each event is one `data: <json>\n\n` frame.

| `type`   | Fields | When |
|----------|--------|------|
| `status` | `message` | Progress / “picking up the pen…” |
| `step`   | `index`, `step` | One handwriting + caption unit (streamed ASAP) |
| `done`   | — | Stream finished successfully |
| `error`  | `message` | Failure (may still emit fallback steps) |

## Step schema (`LiveTutorStep`)

```json
{
  "say": "Merge sort does n work on every level, and there are log n levels.",
  "color": "blue",
  "lines": [
    "_Merge Sort_: why O(n log n)?",
    { "text": "T(n) = 2T(n/2) + *n*", "color": "blue" },
    { "text": "total = ==O(n log n)==", "color": "red" }
  ],
  "diagram": {
    "type": "tree",
    "color": "blue",
    "levels": [["n"], ["n/2", "n/2"], ["n/4", "n/4", "n/4", "n/4"]]
  },
  "arrows": null,
  "new_page": false,
  "index": 0
}
```

### Marker colors

Optional `color` on a **step**, **line object**, **diagram**, or **arrow**:

| Value | Meaning |
|-------|---------|
| omitted / `"ink"` | Student's chosen main ink (Black / Blue / Wine on the floating left dock) |
| `"blue"` | Worked steps / intermediate reasoning |
| `"red"` | Key formulas, finals, watch-outs |
| `"green"` | Checks, tips, side notes |
| `"purple"` | Labels / rare callouts |
| `"orange"` | Accent labels / rare callouts |
| `"teal"` | Secondary diagram accents (e.g. chemistry shells) |

Lines may be either a plain string (inherits step `color`) or `{ "text": "...", "color": "red" }`.

Use color sparingly — most writing should stay on the main ink.

### Fields

- **`say`** (string): Spoken tutor caption for the UI caption bar / TTS.
- **`color`** (optional): Default marker for this step.
- **`lines`** (`string | {text, color?}[]`): Handwritten board lines. Markup:
  - `*circle*` — circle a term
  - `_underline_` — underline a phrase
  - `~strike~` — cross out
  - `==highlight==` — highlighter swipe
  - Math tokens: `x^2`, `log_{2}(n)`, `->`, `<-`, `<=`, `>=`, `!=`, `pi`, `sqrt`
- **`diagram`** (object \| null):
  - `{ "type": "tree", "color": "blue", "levels": [["root"], ["a","b"]] }`
  - `{ "type": "flow", "color": "purple", "boxes": ["A","B","C"] }`
  - `{ "type": "axes_curve", "label_x": "x", "label_y": "y", "annotate": "tangent" }`
  - `{ "type": "sketch", "box": [80, 0, 1000, 480], "items": [ ... ] }` — composable science / anatomy / chemistry / physics / chart drawings on a normalized **0–100** coordinate box. Item `t` values: `ellipse`, `circle`, `curve`, `polygon`, `rect`, `line`, `dashed`, `arrow`, `axes`, `bar`, `dot`, `label`. Optional `tint` (pastel scribble fill: `pink|blue|green|yellow|purple|orange|teal`), `color` (marker), or short `c` (`ink|accent|teal`). Labels may include a `pointer` leader ending in a small dot.
- **`arrows`** (optional): Absolute sketch arrows — prefer `diagram` for mobile portability. May include `color`.
- **`new_page`** (boolean): Clear the board before drawing this step.

## Schema discovery

```
GET /api/live-tutor/schema
```

Returns a machine-readable summary of this contract (`version`, events, step fields, marker colors).

## Client guidance

1. Open the SSE stream as soon as the student asks a question.
2. On each `step`, append to the board script and keep the pen playing — do **not** wait for `done`.
3. Resolve stroke color: named marker → palette; else student's main ink (annotations may use the ink's accent when no marker is set).
4. Update the floating left Promethean dock “writing” highlight (active ink-dot caret/ring) from the active stroke’s marker (or main ink when unset).
5. Preserve `conversation_history` across follow-ups; optionally set `new_page` / clear locally for a fresh page.
6. Auth uses the same Lucid Pie JWT as other `/api/*` routes.

## Environment

Uses existing Lucid Pie keys:

- `OPENAI_API_KEY` / `OPENAI_MODEL` (preferred for streaming)
- `ANTHROPIC_API_KEY` is used elsewhere in the app; live tutor streaming currently uses the OpenAI client when available and falls back to deterministic offline steps if no client is configured.
