## Lesson content format

Lesson bodies use one Markdown dialect that the backend validates and the app renders, so generated content never breaks the lesson view. It is CommonMark plus GitHub tables, KaTeX math, mhchem, and a small set of fenced blocks with YAML inside.

| Element | Syntax | Rendered as |
| --- | --- | --- |
| Inline and display math | `$E = mc^2$`, `$$ ... $$` | KaTeX |
| Chemistry | `$\ce{2H2 + O2 -> 2H2O}$` | KaTeX with mhchem |
| Citation | `[[cite:SOURCE_ID @ ch. 3, pp. 45–52]]` | Superscript chip that opens the Library item at that locator |
| Check yourself | ```` ```check ```` block: `type`, `prompt`, `options`, `answer`, `explanation`, `objective` | Inline question card; result feeds objective mastery |
| Video | ```` ```video ```` block: `youtubeId`, `start`, `end`, `caption` | Embedded player limited to that range |
| Callout | ```` ```callout ```` block: `kind` (note, tip, warning, safety), `text` | Tinted box; `safety` is always expanded and cannot be dismissed |
| Exercise | ```` ```exercise ```` block: `prompt`, `hints[]`, `solution` | Task with hints revealed one at a time and a hidden solution |
| Figure | ```` ```figure ```` block: `url`, `alt`, `caption`, `credit`, `license` | Image with credit line; only openly licensed images |
| Interlinear gloss | ```` ```gloss ```` block: `text`, `gloss`, `translation` | Aligned word-by-word lines for language courses |
| Cloze (cards only) | `{{c1::answer}}` | Anki-compatible cloze |

### Rules

- Every lesson opens with a one-line objective statement and uses `##` for its sections. Target length is 600–2,500 words; longer material is split into two lessons.
- The backend validator parses every fenced block’s YAML, checks that each `cite` points at a `Source` in the package and that each `objective` exists, and fails stage 6 with the exact errors so the writer can repair them.
- The app renders an unknown block type as a plain code block rather than failing.
- Alt text is required on every figure.

Example:

````markdown
Objective: balance a combustion reaction by counting atoms.

## Counting atoms

Hydrogen burns in oxygen: $\ce{H2 + O2 -> H2O}$ is unbalanced [[cite:openstax-chem2e @ ch. 4.1]].

```check
type: mcq
prompt: Which coefficients balance H2 + O2 -> H2O?
options: ["1, 1, 1", "2, 1, 2", "1, 2, 2"]
answer: "2, 1, 2"
explanation: Two water molecules need four H atoms and two O atoms.
objective: obj-balance-equations
```
````
