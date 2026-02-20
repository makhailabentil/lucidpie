# Lucidnotes output preview

These files let you **see how your notes will look** in the Lucidnotes output pane (same layout, math rendering, and spacing).

## Files

- **`sample_lucidnotes_output.md`** — Sample note in the correct format (single `$` for math, one equation per line). You can upload this to Lucidnotes to see it rendered in the app.
- **`lucidnotes_output_preview.html`** — Standalone HTML that uses the same CSS and KaTeX as Lucidnotes. Open it in a browser (double‑click or `file:///...`) to see the output **without running the app**.

## How to use

1. **Preview in browser**  
   Open `lucidnotes_output_preview.html` in Chrome/Edge/Firefox. You’ll see the same dense, LaTeX-style layout and inline/display math as in Lucidnotes.

2. **Preview in the app**  
   In Lucidnotes, upload or paste the content of `sample_lucidnotes_output.md` (or upload the file). The output pane will render it with the same styling and no vertical stacking of equations.

## Tips

- **Literal dollar signs** in prose (e.g. “use single $ for math”) must be written as `\$` in the markdown so they are not treated as math delimiters. The sample shows this in the Takeaways.

## What this proves

- Equations stay on **one line** (newlines inside `$...$` are collapsed by the pipeline).
- **Spacing** matches the research-paper style (tight headings, paragraphs, lists; compact display math).
- **Math** is rendered with KaTeX (fractions, subscripts, `\log`, etc.) in line with the text.
