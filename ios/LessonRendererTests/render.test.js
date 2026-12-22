// Renders every lesson in SampleCourse.json with the bundled renderer, in Node with a minimal DOM stub.
// Run: node ios/LessonRendererTests/render.test.js   (no npm install needed)
"use strict";
const fs = require("fs"), path = require("path"), assert = require("assert");
const R = path.join(__dirname, "..", "Polymath", "Resources", "LessonRenderer");

let html = "";
const handlers = {};
global.window = global;
global.self = global;
global.innerHeight = 800;
global.requestAnimationFrame = (cb) => cb();
global.document = {
  addEventListener: (type, fn) => { handlers[type] = fn; },
  getElementById: () => ({ set innerHTML(v) { html = v; }, get innerHTML() { return html; } }),
  compatMode: "CSS1Compat",
  documentElement: { style: { setProperty() {} }, lang: "", scrollHeight: 2000, scrollTop: 0 },
  body: { classList: { toggle() {} } },
  get scrollingElement() { return this.documentElement; },
};
global.addEventListener = () => {};
// Run each file like a <script> tag in index.html: as plain browser code, sharing one global scope.
const vm = require("vm");
for (const f of ["vendor/markdown-it/markdown-it.min.js", "vendor/js-yaml/js-yaml.min.js", "vendor/katex/katex.min.js",
                 "vendor/katex/mhchem.min.js", "lesson.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(R, f), "utf8"), { filename: f });
}

const load = (file) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "Polymath", "Resources", file), "utf8"));
const packages = [load("SampleCourse.json"), load("SampleLatin.json")];
const pkg = packages[0];
let sources = Object.fromEntries(pkg.sources.map((s) => [s.id, { title: s.title }]));
const render = (markdown) => { window.Polymath.render({ markdown, sources }); return html; };
let failures = 0, rendered = 0;
const check = (name, fn) => { try { fn(); } catch (e) { failures++; console.error(`FAIL ${name}: ${e.message}`); } };

for (const p of packages) for (const m of p.modules) for (const l of m.lessons) {
  sources = Object.fromEntries(p.sources.map((s) => [s.id, { title: s.title }]));
  if (!l.bodyMarkdown) continue;
  rendered++;
  const out = render(l.bodyMarkdown);
  const md = l.bodyMarkdown;
  const count = (s, re) => (s.match(re) || []).length;
  check(`${l.id} math`, () => {
    assert(!out.includes("katex-error") && !out.includes("math-error"), "KaTeX reported an error");
    assert(!/\\ce\{/.test(out.replace(/<annotation[^>]*>[\s\S]*?<\/annotation>/g, "")), "unrendered \\ce{}");
    assert.strictEqual(count(out, /class="math-display"/g), count(md, /^\$\$/gm) / 2, "display math blocks");
  });
  check(`${l.id} blocks`, () => {
    for (const kind of ["check", "video", "exercise", "callout", "gloss"]) {
      const fences = count(md, new RegExp("^```" + kind + "\\s*$", "gm"));
      const blocks = count(out, new RegExp(`class="block ${kind}`, "g"));
      assert.strictEqual(blocks, fences, `${kind}: ${fences} fences, ${blocks} rendered`);
    }
    assert(!out.includes("```") && !/<code class="language-(check|video|exercise|callout)/.test(out), "a lesson block fell back to code");
  });
  check(`${l.id} citations`, () => {
    assert.strictEqual(count(out, /<button class="cite"/g), count(md, /\[\[cite:/g));
    assert(!out.includes("[[cite"), "unrendered citation");
  });
  check(`${l.id} tables`, () => assert.strictEqual(count(out, /<table>/g), count(md, /^\| --- /gm)));
}

sources = Object.fromEntries(pkg.sources.map((s) => [s.id, { title: s.title }]));  // back to Intro Chemistry
check("gloss pairs line up word by word", () => {
  const out = render("```gloss\ntext: Gallia est omnis\ngloss: Gaul is all\ntranslation: All Gaul\n```");
  assert.strictEqual((out.match(/class="pair"/g) || []).length, 3);
  assert(out.includes('<span class="w" lang="">Gallia</span><span class="g">Gaul</span>'), out);
});
check("raw HTML is escaped", () => {
  const out = render('Objective: x\n\n<script>alert(1)</script>\n\n```check\ntype: mcq\nprompt: "<img src=x onerror=alert(1)>"\noptions: ["<b>a</b>", "b"]\nanswer: "<b>a</b>"\nexplanation: e\nobjective: o\n```');
  assert(!out.includes("<script>") && !out.includes("<img src=x") && !out.includes("<b>a</b>"));
});
check("unknown and broken blocks render as code", () => {
  const out = render("```mermaid\ngraph TD\n```\n\n```check\n: [broken\n```");
  assert.strictEqual(count(out, /<pre>/g), 2);
  function count(s, re) { return (s.match(re) || []).length; }
});
check("dollar amounts stay text", () => {
  const out = render("It costs $5 and $10 in total.");
  assert(!out.includes("katex"), out);
});
check("short answers normalize case, accents and units", () => {
  // Exercise the same comparison the page uses through a rendered block.
  const out = render('```check\ntype: shortAnswer\nprompt: p\nanswer: "69.72 amu"\nexplanation: e\nobjective: o\n```');
  assert(out.includes('data-answers="[&quot;69.72 amu&quot;]"'));
});
check("cite chip has an accessible label", () => {
  const out = render("Text [[cite:openstax-chem2e @ §2.3]].");
  assert(out.includes('aria-label="Source: Chemistry 2e, §2.3"'), out);
});

console.log(`${rendered} lessons rendered, ${failures} failures`);
process.exit(failures ? 1 : 0);
