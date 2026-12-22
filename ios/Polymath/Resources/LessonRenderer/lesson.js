/* Polymath lesson renderer: CommonMark + tables (markdown-it), KaTeX + mhchem, citations and the lesson
 * blocks (check, video, callout, exercise, figure, gloss). Runs offline from the app bundle. Raw HTML in
 * lesson Markdown is disabled, and every value from a block's YAML is escaped before it reaches the page.
 *
 * Swift calls Polymath.render(payload) and listens on the "polymath" message handler for:
 *   {type: "ready", height}            first layout done (position restored)
 *   {type: "scroll", fraction}         reading position, 0...1, throttled
 *   {type: "cite", sourceId, locator}  a citation chip was tapped
 *   {type: "video", youtubeId, start, end, caption}
 *   {type: "check", objective, correct}
 *   {type: "error", message}
 */
(function () {
  "use strict";

  const post = (message) => {
    try { window.webkit.messageHandlers.polymath.postMessage(message); } catch (_) { /* previews, tests */ }
  };

  const md = window.markdownit({ html: false, linkify: true, typographer: true, breaks: false });
  const esc = md.utils.escapeHtml;
  const inline = (text) => md.renderInline(String(text == null ? "" : text));
  let labels = {};
  let sources = {};
  const L = (key, fallback) => labels[key] || fallback;

  // ---- math -----------------------------------------------------------------------------------------------
  function renderMath(tex, display) {
    try {
      return window.katex.renderToString(tex, { displayMode: display, throwOnError: false, output: "htmlAndMathml" });
    } catch (e) {
      return `<code class="math-error">${esc(tex)}</code>`;
    }
  }

  function mathInline(state, silent) {
    const src = state.src, start = state.pos;
    if (src.charCodeAt(start) !== 0x24 /* $ */) return false;
    if (src.charCodeAt(start + 1) === 0x24) {
      const end = src.indexOf("$$", start + 2);
      if (end < 0) return false;
      if (!silent) { const t = state.push("math_inline", "math", 0); t.content = src.slice(start + 2, end); t.meta = { display: true }; }
      state.pos = end + 2;
      return true;
    }
    const next = src[start + 1];
    if (!next || /\s/.test(next)) return false;
    let end = start + 1;
    for (;;) {
      end = src.indexOf("$", end);
      if (end < 0) return false;
      if (src[end - 1] === "\\") { end += 1; continue; }
      break;
    }
    if (/\s/.test(src[end - 1]) || /\d/.test(src[end + 1] || "")) return false; // "$5 and $10" stays text
    if (!silent) { const t = state.push("math_inline", "math", 0); t.content = src.slice(start + 1, end); t.meta = { display: false }; }
    state.pos = end + 1;
    return true;
  }

  function mathBlock(state, startLine, endLine, silent) {
    let pos = state.bMarks[startLine] + state.tShift[startLine];
    let max = state.eMarks[startLine];
    if (state.src.slice(pos, pos + 2) !== "$$") return false;
    const first = state.src.slice(pos + 2, max).trim();
    if (silent) return true;
    const content = [];
    let line = startLine, found = false;
    if (first.endsWith("$$")) { content.push(first.slice(0, -2)); found = true; }
    else if (first) content.push(first);
    while (!found) {
      line += 1;
      if (line >= endLine) break;
      pos = state.bMarks[line] + state.tShift[line];
      max = state.eMarks[line];
      const text = state.src.slice(pos, max).trim();
      if (text.endsWith("$$")) { if (text.length > 2) content.push(text.slice(0, -2)); found = true; }
      else content.push(text);
    }
    state.line = line + 1;
    const t = state.push("math_block", "math", 0);
    t.block = true; t.content = content.join("\n"); t.map = [startLine, state.line];
    return true;
  }

  md.inline.ruler.before("escape", "math_inline", mathInline);
  md.block.ruler.before("fence", "math_block", mathBlock, { alt: ["paragraph", "reference", "blockquote", "list"] });
  md.renderer.rules.math_inline = (tokens, i) => renderMath(tokens[i].content, tokens[i].meta.display);
  md.renderer.rules.math_block = (tokens, i) => `<div class="math-display">${renderMath(tokens[i].content, true)}</div>\n`;

  // ---- citations: [[cite:SOURCE_ID @ locator]] --------------------------------------------------------------
  let citeNumbers = new Map();
  const CITE = /^\[\[cite:([^\]\s@]+)\s*(?:@\s*([^\]]*?))?\s*\]\]/;

  md.inline.ruler.before("link", "cite", (state, silent) => {
    if (!state.src.startsWith("[[cite:", state.pos)) return false;
    const m = CITE.exec(state.src.slice(state.pos));
    if (!m) return false;
    if (!silent) {
      // "reactions [[cite:x]]." reads as "reactions¹.": the marker attaches to the word before it.
      state.pending = state.pending.replace(/\s+$/, "");
      const t = state.push("cite", "button", 0);
      t.meta = { sourceId: m[1], locator: (m[2] || "").trim() };
    }
    state.pos += m[0].length;
    return true;
  });

  md.renderer.rules.cite = (tokens, i) => {
    const { sourceId, locator } = tokens[i].meta;
    if (!citeNumbers.has(sourceId)) citeNumbers.set(sourceId, citeNumbers.size + 1);
    const n = citeNumbers.get(sourceId);
    const title = (sources[sourceId] && sources[sourceId].title) || sourceId;
    const label = `${L("source", "Source")}: ${title}${locator ? ", " + locator : ""}`;
    return `<button class="cite" data-source="${esc(sourceId)}" data-locator="${esc(locator)}" aria-label="${esc(label)}"><sup>${n}</sup></button>`;
  };

  // ---- lesson blocks ------------------------------------------------------------------------------------
  const yamlBlocks = {
    check(d, id) {
      const type = d.type;
      const answers = (Array.isArray(d.answer) ? d.answer : [d.answer]).map(String);
      const head = `<div class="block check" id="${id}" data-objective="${esc(d.objective || "")}" data-type="${esc(type)}"
        data-answers="${esc(JSON.stringify(answers))}" role="group" aria-label="${esc(L("checkYourself", "Check yourself"))}">
        <div class="block-label">${esc(L("checkYourself", "Check yourself"))}</div>
        <div class="prompt">${inline(d.prompt)}</div>`;
      let body;
      if ((type === "mcq" || type === "multiSelect") && Array.isArray(d.options)) {
        // Plain buttons: one tap answers an mcq; multiSelect options toggle with aria-pressed, then Check.
        const pressed = type === "multiSelect" ? ` aria-pressed="false"` : "";
        body = `<div class="options" role="group" aria-label="${esc(L("choices", "Choices"))}">${d.options.map((o) =>
          `<button class="option"${pressed} data-value="${esc(String(o))}">${inline(o)}</button>`).join("")}</div>`
          + (type === "multiSelect" ? `<button class="action submit">${esc(L("check", "Check"))}</button>` : "");
      } else if (type === "shortAnswer") {
        body = `<form class="short"><input type="text" autocomplete="off" autocapitalize="off" spellcheck="false"
          aria-label="${esc(L("yourAnswer", "Your answer"))}" placeholder="${esc(L("yourAnswer", "Your answer"))}">
          <button class="action" type="submit">${esc(L("check", "Check"))}</button></form>`;
      } else {
        body = `<button class="action reveal">${esc(L("showAnswer", "Show answer"))}</button>`;
      }
      return head + body + `<div class="result" aria-live="polite" hidden></div>
        <div class="explanation" hidden><strong>${esc(L("answer", "Answer"))}:</strong> ${inline(answers.join(", "))}<br>${inline(d.explanation)}</div></div>`;
    },
    video(d) {
      const start = Number(d.start) || 0, end = d.end == null ? null : Number(d.end);
      const range = end ? `${clock(start)}–${clock(end)}` : "";
      return `<button class="block video" data-id="${esc(d.youtubeId)}" data-start="${start}" data-end="${end == null ? "" : end}"
        data-caption="${esc(d.caption || "")}" aria-label="${esc(L("playVideo", "Play video"))}: ${esc(d.caption || "")}">
        <span class="play" aria-hidden="true">▶</span><span class="video-text"><span class="caption">${inline(d.caption || L("video", "Video"))}</span>
        <span class="meta">${esc(L("video", "Video"))}${range ? " · " + range : ""}</span></span></button>`;
    },
    callout(d) {
      const kind = ["note", "tip", "warning", "safety"].includes(d.kind) ? d.kind : "note";
      const title = esc(L("callout." + kind, kind[0].toUpperCase() + kind.slice(1)));
      // Safety callouts are always open and can't be collapsed.
      if (kind === "safety") return `<aside class="block callout safety" role="note"><div class="block-label">⚠︎ ${title}</div><div>${inline(d.text)}</div></aside>`;
      return `<details class="block callout ${kind}" open><summary class="block-label">${title}</summary><div>${inline(d.text)}</div></details>`;
    },
    exercise(d) {
      const hints = Array.isArray(d.hints) ? d.hints : [];
      return `<div class="block exercise" data-hints="${hints.length}"><div class="block-label">${esc(L("exercise", "Exercise"))}</div>
        <div class="prompt">${inline(d.prompt)}</div>
        <ol class="hints">${hints.map((h) => `<li hidden>${inline(h)}</li>`).join("")}</ol>
        ${hints.length ? `<button class="action hint">${esc(L("showHint", "Show a hint"))} (1/${hints.length})</button>` : ""}
        <details class="solution"><summary>${esc(L("showSolution", "Show solution"))}</summary><div>${inline(d.solution)}</div></details></div>`;
    },
    figure(d) {
      if (!/^https:\/\//.test(String(d.url || ""))) return "";
      const credit = [d.credit, d.license].filter(Boolean).map(esc).join(" · ");
      return `<figure class="block"><img src="${esc(d.url)}" alt="${esc(d.alt || "")}" loading="lazy">
        <figcaption>${inline(d.caption || "")}${credit ? `<span class="credit">${credit}</span>` : ""}</figcaption></figure>`;
    },
    gloss(d) {
      const words = String(d.text || "").split(/\s+/).filter(Boolean);
      const glosses = String(d.gloss || "").split(/\s+/).filter(Boolean);
      const cells = words.map((w, i) => `<span class="pair"><span class="w" lang="${esc(labels.language || "")}">${esc(w)}</span><span class="g">${esc(glosses[i] || "")}</span></span>`).join(" ");
      return `<div class="block gloss"><div class="pairs">${cells}</div><div class="translation">${inline(d.translation)}</div></div>`;
    },
  };

  let blockCount = 0;
  const defaultFence = md.renderer.rules.fence;
  md.renderer.rules.fence = (tokens, i, options, env, self) => {
    const kind = (tokens[i].info || "").trim().split(/\s+/)[0];
    const render = yamlBlocks[kind];
    if (render) {
      try {
        const data = window.jsyaml.load(tokens[i].content);
        if (data && typeof data === "object" && !Array.isArray(data)) return render(data, `block-${++blockCount}`) + "\n";
      } catch (_) { /* unreadable block: show it as code */ }
    }
    return defaultFence(tokens, i, options, env, self); // unknown block types render as plain code
  };

  md.renderer.rules.table_open = () => `<div class="table-scroll"><table>`;
  md.renderer.rules.table_close = () => `</table></div>`;

  function clock(seconds) {
    const m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  // ---- interaction --------------------------------------------------------------------------------------
  function normalize(text) {
    return String(text).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase()
      .replace(/[−–]/g, "-").replace(/\s+/g, " ").trim().replace(/[.。]$/, "");
  }

  function sameAnswer(given, expected) {
    const a = normalize(given), b = normalize(expected);
    if (a === b) return true;
    const num = (s) => { const m = s.match(/^-?\d+(?:\.\d+)?/); return m ? Number(m[0]) : NaN; };
    const na = num(a), nb = num(b);
    if (!Number.isNaN(na) && !Number.isNaN(nb) && Math.abs(na - nb) <= Math.max(1e-9, Math.abs(nb) * 0.005)) {
      // Same number; any unit the learner wrote must match the expected one ("69.72" or "69.72 amu").
      const ua = a.replace(/^-?\d+(?:\.\d+)?\s*/, ""), ub = b.replace(/^-?\d+(?:\.\d+)?\s*/, "");
      return ua === "" || ua === ub;
    }
    return false;
  }

  function finishCheck(block, correct) {
    if (block.dataset.done) return;
    block.dataset.done = "1";
    const result = block.querySelector(".result");
    result.hidden = false;
    result.textContent = correct ? L("correct", "Correct") : L("notQuite", "Not quite");
    block.classList.add(correct ? "correct" : "incorrect");
    block.querySelector(".explanation").hidden = false;
    block.querySelectorAll("button.option, input, button.action").forEach((el) => { el.disabled = true; });
    post({ type: "check", objective: block.dataset.objective, correct });
  }

  document.addEventListener("click", (event) => {
    const target = event.target.closest("button, a");
    if (!target) return;
    if (target.classList.contains("cite")) {
      post({ type: "cite", sourceId: target.dataset.source, locator: target.dataset.locator });
    } else if (target.classList.contains("video")) {
      post({ type: "video", youtubeId: target.dataset.id, start: Number(target.dataset.start) || 0,
             end: target.dataset.end ? Number(target.dataset.end) : null, caption: target.dataset.caption });
    } else if (target.classList.contains("option")) {
      const block = target.closest(".check");
      const answers = JSON.parse(block.dataset.answers);
      if (block.dataset.type === "mcq") {
        target.classList.add("chosen", answers.includes(target.dataset.value) ? "right" : "wrong");
        block.querySelectorAll(".option").forEach((o) => { if (answers.includes(o.dataset.value)) o.classList.add("right"); });
        finishCheck(block, answers.includes(target.dataset.value));
      } else {
        const on = target.getAttribute("aria-pressed") !== "true";
        target.setAttribute("aria-pressed", String(on));
        target.classList.toggle("selected", on);
      }
    } else if (target.classList.contains("submit")) {
      const block = target.closest(".check");
      const answers = JSON.parse(block.dataset.answers).sort();
      const chosen = [...block.querySelectorAll('.option[aria-pressed="true"]')].map((o) => o.dataset.value).sort();
      block.querySelectorAll(".option").forEach((o) => { if (answers.includes(o.dataset.value)) o.classList.add("right"); });
      finishCheck(block, JSON.stringify(answers) === JSON.stringify(chosen));
    } else if (target.classList.contains("reveal")) {
      const block = target.closest(".check");
      block.querySelector(".explanation").hidden = false;
      target.hidden = true;
    } else if (target.classList.contains("hint")) {
      const block = target.closest(".exercise");
      const hidden = block.querySelectorAll(".hints li[hidden]");
      if (hidden.length) hidden[0].hidden = false;
      const total = Number(block.dataset.hints), shown = total - hidden.length + 1;
      if (shown >= total) target.hidden = true;
      else target.textContent = `${L("showHint", "Show a hint")} (${shown + 1}/${total})`;
    }
  });

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form.short");
    if (!form) return;
    event.preventDefault();
    const block = form.closest(".check");
    const value = form.querySelector("input").value;
    if (!value.trim()) return;
    const answers = JSON.parse(block.dataset.answers);
    finishCheck(block, answers.some((a) => sameAnswer(value, a)));
  });

  // ---- reading position ---------------------------------------------------------------------------------
  const scroller = () => document.scrollingElement || document.documentElement;
  function fraction() {
    const el = scroller();
    const room = el.scrollHeight - window.innerHeight;
    return room <= 0 ? 1 : Math.min(1, Math.max(0, el.scrollTop / room));
  }
  let pending = false;
  window.addEventListener("scroll", () => {
    if (pending) return;
    pending = true;
    setTimeout(() => { pending = false; post({ type: "scroll", fraction: fraction() }); }, 250);
  }, { passive: true });

  function restore(f) {
    const el = scroller();
    const room = el.scrollHeight - window.innerHeight;
    if (room > 0 && f > 0) el.scrollTop = Math.round(room * Math.min(1, f));
  }

  // ---- entry point --------------------------------------------------------------------------------------
  window.Polymath = {
    render(payload) {
      labels = payload.labels || {};
      sources = payload.sources || {};
      citeNumbers = new Map();
      blockCount = 0;
      document.documentElement.lang = payload.language || "en";
      document.body.classList.toggle("serif", payload.font === "serif");
      if (payload.accent) document.documentElement.style.setProperty("--accent", payload.accent);
      if (payload.accentDark) document.documentElement.style.setProperty("--accent-dark", payload.accentDark);
      const root = document.getElementById("lesson");
      try {
        root.innerHTML = md.render(payload.markdown || "");
      } catch (e) {
        post({ type: "error", message: String(e && e.message || e) });
        return 0;
      }
      return new Promise((resolve) => {
        const finish = () => requestAnimationFrame(() => {
          restore(Number(payload.position) || 0);
          const f = fraction();
          post({ type: "ready", height: scroller().scrollHeight, fraction: f });
          resolve(f);
        });
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(finish); else finish();
      });
    },
    fraction,
  };
})();
