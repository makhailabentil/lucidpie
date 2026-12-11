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
  "lines": [
    "_Merge Sort_: why O(n log n)?",
    "T(n) = 2T(n/2) + *n*",
    "total = ==O(n log n)=="
  ],
  "diagram": {
    "type": "tree",
    "levels": [["n"], ["n/2", "n/2"], ["n/4", "n/4", "n/4", "n/4"]]
  },
  "arrows": null,
  "new_page": false,
  "index": 0
}
```

### Fields

- **`say`** (string): Spoken tutor caption for the UI caption bar / TTS.
- **`lines`** (string[]): Handwritten board lines. Keep short. Markup:
  - `*circle*` — circle a term
  - `_underline_` — underline a phrase
  - `~strike~` — cross out
  - `==highlight==` — highlighter swipe
  - Math tokens: `x^2`, `log_{2}(n)`, `->`, `<-`, `<=`, `>=`, `!=`, `pi`, `sqrt`
- **`diagram`** (object \| null):
  - `{ "type": "tree", "levels": [["root"], ["a","b"]] }`
  - `{ "type": "flow", "boxes": ["A","B","C"] }`
  - `{ "type": "axes_curve", "label_x": "x", "label_y": "y", "annotate": "tangent" }`
- **`arrows`** (optional): Absolute sketch arrows — prefer `diagram` for mobile portability.
- **`new_page`** (boolean): Clear the board before drawing this step.

## Schema discovery

```
GET /api/live-tutor/schema
```

Returns a machine-readable summary of this contract (`version`, events, step fields).

## Client guidance

1. Open the SSE stream as soon as the student asks a question.
2. On each `step`, append to the board script and keep the pen playing — do **not** wait for `done`.
3. Preserve `conversation_history` across follow-ups; optionally set `new_page` / clear locally for a fresh page.
4. Auth uses the same Lucid Pie JWT as other `/api/*` routes.

## Environment

Uses existing Lucid Pie keys:

- `OPENAI_API_KEY` / `OPENAI_MODEL` (preferred for streaming)
- `ANTHROPIC_API_KEY` is used elsewhere in the app; live tutor streaming currently uses the OpenAI client when available and falls back to deterministic offline steps if no client is configured.
