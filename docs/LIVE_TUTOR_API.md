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
  "narration": "Think of merge sort like sorting two already-sorted piles of homework: each level does about n work, and there are log n levels — that's why the total is n log n.",
  "say": "Why merge sort is O(n log n)",
  "color": "blue",
  "draw": "draw_vector",
  "lines": [
    "_Merge Sort_",
    { "text": "T(n)=2T(n/2)+*n*", "color": "blue" },
    { "text": "==O(n log n)==", "color": "red" }
  ],
  "diagram": {
    "type": "tree",
    "color": "blue",
    "levels": [["n"], ["n/2", "n/2"], ["n/4", "n/4", "n/4", "n/4"]]
  },
  "arrows": null,
  "new_page": false,
  "check_in": {
    "prompt": "What do you think the first move should be?",
    "choices": ["Name what we know", "Jump to the final formula", "Skip the diagram"],
    "answer": "Name what we know",
    "hint": "Start from the given information, then reason forward."
  },
  "index": 0
}
```

### Hybrid draw modes

Each beat chooses a whiteboard mode:

| `draw` | Use for |
|--------|---------|
| `draw_vector` (default) | Precision math/logic: equations, graphs, free-body diagrams, circuits, molecules, CS trees/flows/tables, callout arrows/labels |
| `draw_notebook_sketch` | Scenes / organisms / story beats (cells, heart, volcano, historical stick-figure scenes, literary scenes). Set `sketch_subject`. |

Supported combinations:

1. **Vector-only** — `draw_vector` + `diagram` / `lines` / `arrows`
2. **Sketch-only** — `draw_notebook_sketch` + `sketch_subject` (server attaches `notebook_sketch` stroke JSON)
3. **Layered** — notebook sketch base first, then vector arrows/labels/equations on top (`diagram` items / `arrows` / `lines`)
4. **Sequenced** — later beats may switch modes freely

Notebook sketches are rendered with a strict single-pen-tip `<canvas>` 2D path (ink strokes sequentially, then colored-pencil hatch sweeps). Clients must not use `getImageData()`, `new Image()` with `data:` URLs, `source-in`, `multiply`, or `shadowBlur` for this path.

### Notebook sketch endpoint

```
POST /api/live-tutor/sketch
Alias: POST /api/sketch
Authorization: Bearer <JWT>
```

```json
{ "subject": "human heart blood flow", "allow_generate": true }
```

Cache-first (persistent `data/sketch_cache`, keyed by normalized subject + `notebook_v1`). Without an image-gen key (`OPENAI_API_KEY` / `GEMINI_API_KEY` / `XAI_API_KEY`), returns procedural seed strokes so tutoring never crashes.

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

- **`narration`** (string): Spoken lecture beat — warm, conversational teacher talk (why, intuition, analogies, pitfalls). This is what TTS speaks. **Never** just read board bullets aloud.
- **`say`** (string): Short UI caption under the board (one tight sentence). Not a second speech script.
- **`color`** (optional): Default marker for this step.
- **`lines`** (`string | {text, color?}[]`): Concise board shorthand ONLY (equations, short phrases, boxed takeaways). **Never** dump the full narration onto the board. Markup:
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
- **`new_page`** (boolean): Clear the board before drawing this step (use after Page 1 notes to open a blank Page 2 sketch board).
- **`check_in`** (object \| null): Natural mid-lesson participation beat. Clients MUST pause playback and show the prompt with a one-tap **Skip — just keep teaching** control (answering OR skipping resumes the lesson). Never label this UI with jargon like “Socratic” or “stochastic”.
  - `prompt` (string, required when present)
  - `choices` (optional string[]): quick-tap answers
  - `answer` / `hint` (optional): gentle feedback after a choice

## Board contract (structured outputs, `board-v1`)

Real AI answers no longer draw freehand. `/api/live-tutor/stream` asks the model for strict JSON
(OpenAI Structured Outputs, `response_format = board_contract.response_format()`), validates every
step on the server and only then streams it as a normal `step` event (`step.contract == "board-v1"`).
Set `LUCIDPIE_BOARD_CONTRACT=0` to fall back to the legacy NDJSON prompt (also used automatically if
the model rejects `json_schema`).

Model output (`board_contract.BOARD_LESSON_SCHEMA`):

```json
{"steps": [{
  "narration": "spoken script", "say": "short caption", "new_page": false,
  "lines": [{"kind": "heading|text|equation", "text": "y = x^2", "color": "ink|blue|red|green|purple|orange"}],
  "visual": null | {"type": "fraction_bars", ...} | {"type": "graph", ...} | ...,
  "check_in": null | {"prompt": "", "choices": [], "answer": "", "hint": ""}
}]}
```

| visual type | required fields | board template (engine `type`) |
| --- | --- | --- |
| `fraction_bars` | `caption`, `bars[{whole, shaded, label}]` | `fraction_bars` |
| `area_model` | `rows, cols, shaded, label` | `area` |
| `number_line` | `min, max, step, marks[{at, label}], label` | `number_line` |
| `graph` | `equation, x_min, x_max, label_x, label_y` | `graph` (points sampled on the server) |
| `cycle` | `stages[]` | `cycle` |
| `steps` | `items[]` | `flow` |
| `table` | `headers[], rows[[]]` | `table` |
| `timeline` | `events[{when, label}]` | `timeline` |
| `labeled_diagram` | `center, parts[{label, note}]` | `labeled_diagram` |
| `molecule` | `formula, atoms[{el,x,y}], bonds[{a,b,order}]` | `molecule` |

Server rules (`board_contract.py`):

- **Text**: unicode super/subscripts become `^`/`_` (`x²` → `x^2`, `H₂O` → `H_2O`), LaTeX is
  stripped, `½` → `1/2`; equations keep the exact-arithmetic check (`3/4 ÷ 1/2 = 3/4` → `= 3/2`).
- **Repair** each visual (labels sized to fit, fraction labels must equal `shaded/whole`, tables made
  rectangular, timelines sorted, graph domain covers both sides of 0 unless the function is undefined
  there, known molecules such as H2O use real geometry). If a visual cannot be trusted it is **rebuilt
  from the question** (fractions, `y = ...`, molecules, the water cycle) or **regenerated** with one small
  structured call; otherwise it is dropped and the text is kept.
- **Lesson guard**: the first step of every answer has `new_page: true`; if the question asks for a
  specific picture (`expected_visual_types`) and it is not on the board by step 2, it is injected.
- **Cancel**: when the client aborts (new question), the upstream model stream is closed.

Board engine rules (`static/js/handwriting-engine.js`): one template per type; continuous ruling
(pitch divides the 720-unit page, no seams); baselines on the rules; every block is measured and
the page flips instead of running past the bottom; a fresh page always starts below all ink; text is
fitted / wrapped to its box; `script.blocks` records every block so tests can prove nothing overlaps.

Tests: `tests/test_board_contract.py` (schema, repair, streaming, cancel, golden prompts; real model
with `OPENAI_API_KEY`), `tests/test_board_golden_js.mjs` (layout of the golden lessons on desktop and
iPhone settings). Local browser check: `python scripts/live_tutor_dev_server.py` then
`python scripts/live_tutor_shots.py --finish`.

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
6. On `check_in`, pause the pen, show the prompt + choices, and always offer **Skip — just keep teaching**. Resume via the engine’s check-in dismiss path after either answer or skip.
7. Speak `narration` (not `lines`) in sync with each board beat. Prefer `POST /api/live-tutor/tts` when neural TTS is available; otherwise fall back to `window.speechSynthesis`. Prefetch the next beat while the current one plays. Honor Voice on/off, Play/Pause/Replay/Speed, cancel on skip/scrub, and unlock audio on the first user gesture (iOS Safari).
8. Auth uses the same Lucid Pie JWT as other `/api/*` routes.

## Environment

Uses existing Lucid Pie keys:

- `OPENAI_API_KEY` / `OPENAI_MODEL` (preferred for streaming)
- `OPENAI_API_KEY` also powers `POST /api/live-tutor/tts` (neural lecture voice). Without it, clients fall back to browser `speechSynthesis`.
- `ANTHROPIC_API_KEY` is used elsewhere in the app; live tutor streaming currently uses the OpenAI client when available and falls back to deterministic offline steps if no client is configured.
- Notebook sketches (`draw_notebook_sketch`): optional image generation via `OPENAI_API_KEY` (preferred), `GEMINI_API_KEY` / `GOOGLE_API_KEY`, or `XAI_API_KEY`. Without any image key, the server serves cached / procedural fineliner stroke JSON (still `$0` for cache hits). Override cache dir with `LUCIDPIE_SKETCH_CACHE_DIR` (default `data/sketch_cache` on the persistent disk).

### Optional Kokoro-82M voice (Graham & Ginger)

Local Apache-2.0 TTS for the talking pie tutors. **Disabled by default** so Render small instances never load weights at boot.

| Env | Purpose |
|-----|---------|
| `LUCIDPIE_TTS_BACKEND=kokoro` | Opt in to Kokoro (lazy-loaded only on TTS requests) |
| `KOKORO_MODEL_PATH` | Path to `kokoro-v1.0.onnx` (kokoro-onnx) |
| `KOKORO_VOICES_PATH` | Path to `voices-v1.0.bin` |
| `KOKORO_TTS_ENABLED=1` | Alternate enable flag |

Voice mapping: **Graham → `am_puck`**, **Ginger → `af_heart`**. When Kokoro is off/unavailable, the API maps those tutors to OpenAI `onyx` / `nova`, then the client falls back to `speechSynthesis`.

Teacher pacing on the client: **Slow `0.78×`**, **Natural `0.90×` (default)**, **Fast `1.08×`**, with HTML5 `<audio playsInline>` playback (iOS silent-switch safe).
