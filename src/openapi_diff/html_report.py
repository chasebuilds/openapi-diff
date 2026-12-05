"""Self-contained frosted-glass HTML report. No external fonts, scripts or images.

Views: #overview, #findings, #rules, #specs. Add ?theme=dark or ?theme=light to force a theme.
"""

from __future__ import annotations

import html
import json

from . import __version__
from .model import DiffResult
from .reports import findings_by_category
from .rules import RULES


def _data(r: DiffResult) -> str:
    hits: dict[str, int] = {}
    for f in r.active():
        hits[f.rule] = hits.get(f.rule, 0) + 1
    doc = {
        "version": __version__,
        "old": vars(r.old), "new": vars(r.new),
        "counts": r.counts(),
        "byCat": findings_by_category(r.findings),
        "findings": [f.to_dict() for f in r.findings],
        "warnings": r.warnings,
        "rules": [{"id": x.id, "cat": x.category, "title": x.title, "req": x.request.value, "resp": x.response.value,
                   "why": x.why, "hits": hits.get(x.id, 0)} for x in RULES.values()],
    }
    raw = json.dumps(doc, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_html(r: DiffResult) -> str:
    title = html.escape(f"API diff: {r.new.title or r.new.path}")
    return _PAGE.replace("__TITLE__", title).replace("__DATA__", _data(r))


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root {
  --wall: #cdb9a3; --wall-2: #e9ddcf; --wood: #6b4a33; --wood-2: #8a6447; --floor: #b89a80; --glow: #fff6e6; --leaf: #6f7f52; --sofa-1: #4a3a30; --sofa-2: #2c221c;
  --screen: #1d2420; --screen-2: #2b3430; --add: #5cc08f; --del: #f07a5c;
  --ink: #2a2019; --ink-2: rgba(42, 32, 25, .66); --ink-3: rgba(42, 32, 25, .42);
  --glass: rgba(255, 250, 244, .20); --glass-edge: rgba(255, 255, 255, .55); --card: rgba(255, 252, 248, .52); --card-hi: rgba(255, 255, 255, .78); --solidcard: rgba(255, 252, 248, .86);
  --shadow: rgba(70, 40, 20, .22);
  --me: #e2583a; --good: #1f8a66; --good-bg: rgba(31, 154, 114, .14); --bad: #b83d25; --bad-bg: rgba(226, 88, 58, .14); --warn: #94590b; --warn-bg: rgba(200, 130, 20, .16);
  --solid: #2a2019; --solid-fg: #fbf5ee; --orb-hi: #fff; --orb-lo: #3f6532;
  --f-ui: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
  --f-num: "Cascadia Mono", "SF Mono", ui-monospace, Menlo, Consolas, monospace;
  --r-lg: 28px; --r-md: 18px; --r-pill: 999px;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --screen: #0f1311; --screen-2: #1a201d;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .45);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .90);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark } }
:root[data-theme="dark"] {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --screen: #0f1311; --screen-2: #1a201d;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .45);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .90);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark }

* { box-sizing: border-box }
html, body { min-height: 100%; margin: 0 }
body { background: var(--wall); color: var(--ink); font-family: var(--f-ui); font-size: 14px; line-height: 1.5; -webkit-font-smoothing: antialiased }
.num, code { font-family: var(--f-num); font-variant-numeric: tabular-nums; letter-spacing: -.01em }
code { font-size: 12px; overflow-wrap: anywhere }
code.rid { white-space: nowrap; overflow-wrap: normal }

.room { position: fixed; inset: 0; z-index: 0; overflow: hidden;
  background: radial-gradient(60% 50% at 78% 18%, var(--glow), transparent 70%), linear-gradient(180deg, var(--wall-2) 0%, var(--wall) 62%, var(--floor) 62.2%, var(--floor) 100%) }
.room i { position: absolute; display: block }
.room .panel { left: 0; top: 0; width: 13%; height: 70%; background: repeating-linear-gradient(90deg, var(--wood) 0 18px, var(--wood-2) 18px 22px) }
.room .shelf { right: 6%; top: 8%; width: 30%; height: 46%; border-radius: 6px; background: linear-gradient(180deg, var(--wood-2), var(--wood)); box-shadow: inset 0 -14px 0 rgba(0,0,0,.18) }
/* The subject object: a wall monitor showing a two-column diff. */
.room .monitor { right: 9%; top: 11%; width: 24%; height: 34%; border-radius: 8px; border: 6px solid var(--wood);
  background:
    repeating-linear-gradient(180deg, transparent 0 14px, rgba(0,0,0,0) 14px 22px),
    linear-gradient(90deg, transparent 49.4%, var(--wood) 49.4% 50.6%, transparent 50.6%),
    repeating-linear-gradient(180deg, var(--screen-2) 0 10px, transparent 10px 22px),
    var(--screen) }
.room .monitor::before, .room .monitor::after { content: ""; position: absolute; height: 10px; border-radius: 3px }
.room .monitor::before { left: 6%; top: 32px; width: 34%; background: var(--del); opacity: .75; box-shadow: 0 66px 0 var(--del) }
.room .monitor::after { left: 56%; top: 54px; width: 30%; background: var(--add); opacity: .75; box-shadow: 0 44px 0 var(--add), 0 88px 0 var(--add) }
.room .sofa { left: -4%; bottom: 8%; width: 34%; height: 22%; border-radius: 40px 40px 12px 12px; background: linear-gradient(180deg, var(--sofa-1), var(--sofa-2)) }
.room .lamp { left: 26%; top: 18%; width: 160px; height: 160px; border-radius: 50%; background: radial-gradient(circle, var(--glow) 0%, transparent 65%) }
.room .plant { right: 2%; bottom: 14%; width: 120px; height: 240px; border-radius: 60px 60px 20px 20px; background: radial-gradient(ellipse at 50% 30%, var(--leaf), transparent 70%) }
.room .table { left: 40%; bottom: 4%; width: 26%; height: 9%; border-radius: 50%; background: radial-gradient(ellipse, var(--wood-2), var(--wood) 70%, transparent 72%) }

.glass { background: var(--glass); -webkit-backdrop-filter: blur(26px) saturate(150%); backdrop-filter: blur(26px) saturate(150%);
  border: 1px solid var(--glass-edge); box-shadow: inset 0 1px 0 var(--glass-edge), 0 24px 60px -20px var(--shadow) }
.card { background: var(--card); border: 1px solid var(--glass-edge); border-radius: var(--r-md); box-shadow: inset 0 1px 0 var(--glass-edge);
  transition: transform .25s cubic-bezier(.2,.8,.2,1), background .25s }
.card.lift:hover { transform: translateY(-4px); background: var(--card-hi) }
.card.solid-read { background: var(--solidcard) }

.app { position: relative; z-index: 1; max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px;
  padding-block: 18px 110px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)) }
.bar { display: flex; align-items: center; gap: 12px; padding: 7px 8px; border-radius: var(--r-pill) }
.who { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 13px; white-space: nowrap }
.who b { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--solid); color: var(--solid-fg); font-size: 11px; letter-spacing: .04em }
.mid { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; max-width: 480px; margin: 0 auto; padding: 7px 14px; border-radius: var(--r-pill); background: var(--card); font-size: 13px; color: var(--ink-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
.mid .orb { flex: none; width: 14px; height: 14px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, var(--orb-hi), var(--me) 55%, var(--orb-lo)) }
.chip { font-size: 12px; padding: 6px 12px; border-radius: var(--r-pill); background: var(--card); white-space: nowrap; color: var(--ink-2) }
.theme-btn { font: inherit; font-size: 12px; border: 0; cursor: pointer; padding: 6px 12px; border-radius: var(--r-pill); background: var(--card); color: var(--ink-2) }

.stage { border-radius: var(--r-lg); padding: clamp(18px, 3vw, 30px); min-height: 60vh }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 20px }
h1 { margin: 0; font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif; font-size: clamp(24px, 3.4vw, 34px); font-weight: 600; letter-spacing: -.015em; text-wrap: balance }
.sub { margin: 4px 0 0; color: var(--ink-2); max-width: 70ch }
.tag { font-family: var(--f-num); font-size: 11px; padding: 7px 12px; border-radius: var(--r-pill); background: var(--solid); color: var(--solid-fg); white-space: nowrap }
.tag.bad { background: var(--bad); color: #fff } .tag.good { background: var(--good); color: #fff }

.view { animation: unfrost .45s cubic-bezier(.2,.8,.2,1) both; display: flex; flex-direction: column; gap: 14px }
@keyframes unfrost { from { filter: blur(14px); opacity: .25; transform: scale(.985) } to { filter: none; opacity: 1; transform: none } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px }
.tile { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; min-width: 0; text-align: left; font: inherit; color: inherit; cursor: pointer }
.tile .lbl { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px; font-family: var(--f-num); text-transform: uppercase; letter-spacing: .04em }
.tile .big { font-size: 34px; font-weight: 500 }
.tile.solid { background: var(--solid); color: var(--solid-fg); border-color: transparent }
.tile.solid .lbl, .tile.solid .note { color: inherit; opacity: .78 }
.note { font-size: 12px; color: var(--ink-2) }
.pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--r-pill); width: fit-content; white-space: nowrap }
.pill.breaking { background: var(--bad-bg); color: var(--bad) }
.pill.potentially-breaking { background: var(--warn-bg); color: var(--warn) }
.pill.non-breaking { background: var(--good-bg); color: var(--good) }
.pill.flat { background: var(--card); color: var(--ink-2) }

.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 14px }
.panel-card { padding: 18px 20px; min-width: 0 }
.panel-card h2 { margin: 0 0 8px; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; flex-wrap: wrap }
.panel-card p { margin: 0 0 10px; max-width: 70ch }
.row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 14px }
.row-head h2 { margin: 0 }
.legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); flex-wrap: wrap }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend .sw { width: 14px; height: 8px; border-radius: 3px; background: var(--c) }

/* Stacked bars: findings per category, split by severity */
.sc { display: grid; grid-template-columns: minmax(110px, 160px) minmax(0, 1fr) 48px; column-gap: 14px; row-gap: 6px; align-items: center }
.sc .row { display: contents }
.sc .name { font-size: 13px; font-family: var(--f-num) }
.strack { position: relative; height: 22px; border-radius: 6px; display: flex; overflow: hidden; background: color-mix(in srgb, var(--ink-3) 18%, transparent) }
.strack i { display: block; height: 100%; background: var(--c); transition: filter .2s }
.sc .row:hover .strack i, .sc .row:focus-visible .strack i { filter: brightness(1.12) }
.sc .row:hover .name, .sc .row:focus-visible .name { color: var(--me) }
.sc .val { font-size: 12px; text-align: right }

table { width: 100%; border-collapse: collapse; font-size: 13px }
th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px; padding: 0 10px 10px; white-space: nowrap; font-family: var(--f-num); text-transform: uppercase; letter-spacing: .03em }
td { padding: 10px 10px; border-top: 1px solid var(--glass-edge); vertical-align: top }
tbody tr:hover td { background: var(--card) }
td.n, th.n { text-align: right; white-space: nowrap }
.scroll { overflow-x: auto }
.scroll table { min-width: 640px }
tr.waived td { opacity: .6 }

.filters { display: flex; gap: 6px; flex-wrap: wrap }
.filters button { font: inherit; font-size: 12.5px; border: 1px solid var(--glass-edge); background: var(--card); color: var(--ink-2); padding: 6px 12px; border-radius: var(--r-pill); cursor: pointer; transition: background .2s, transform .15s }
.filters button:active { transform: scale(.96) }
.filters button[aria-pressed="true"] { background: var(--solid); color: var(--solid-fg) }
.search { font: inherit; font-size: 13px; padding: 7px 12px; border-radius: var(--r-pill); border: 1px solid var(--glass-edge); background: var(--card); color: var(--ink); min-width: 0; width: min(280px, 100%) }
.steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 8px; max-width: 70ch }
.kv { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 14px; font-size: 13px }
.kv dt { color: var(--ink-2) } .kv dd { margin: 0; overflow-wrap: anywhere }
.empty { padding: 28px; text-align: center; color: var(--ink-2) }
.hint { font-size: 11.5px; color: var(--ink-3); margin-top: 12px }

[data-tip], [data-f] { cursor: help }
.i { flex: none; display: inline-grid; place-items: center; width: 15px; height: 15px; border-radius: 50%; font-size: 10px; font-weight: 700; line-height: 1; border: 1px solid currentColor; opacity: .7 }
.i:hover, .i:focus-visible { opacity: 1 }
.tip { position: fixed; z-index: 30; left: 0; top: 0; max-width: min(320px, calc(100vw - 24px)); padding: 11px 13px; border-radius: 14px;
  background: var(--solid); color: var(--solid-fg); font-size: 12.5px; line-height: 1.5; box-shadow: 0 14px 34px -10px var(--shadow);
  pointer-events: none; opacity: 0; transform: translateY(4px); transition: opacity .15s, transform .15s }
.tip.on { opacity: 1; transform: none }
.tip .t { display: block; font-weight: 600; margin-bottom: 3px }
.tip .r { display: flex; justify-content: space-between; gap: 14px }
.tip hr { border: 0; border-top: 1px solid currentColor; opacity: .2; margin: 7px 0 }

.dock { position: fixed; z-index: 5; left: 50%; transform: translateX(-50%); bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  display: flex; gap: 4px; padding: 6px; border-radius: var(--r-pill); max-width: calc(100vw - 24px); overflow-x: auto }
.dock button { font: inherit; font-size: 13px; font-weight: 500; color: var(--ink-2); background: transparent; border: 0; padding: 9px 15px; border-radius: var(--r-pill); cursor: pointer; transition: background .2s, color .2s; white-space: nowrap }
.dock button:hover { color: var(--ink) }
.dock button[aria-current="page"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
button:focus-visible, [tabindex]:focus-visible, input:focus-visible { outline: 2px solid var(--me); outline-offset: 2px }

@media (prefers-reduced-motion: reduce) { .view { animation: none } .card, .tip, .strack i { transition: none } }
@media (max-width: 860px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)) } .bar .chip { display: none } }
@media (max-width: 520px) {
  .who span { display: none }
  .sc { grid-template-columns: minmax(0, 1fr) 40px }
  .sc .name { grid-column: 1 / -1; margin-top: 6px }
  .tile .big { font-size: 26px }
  .dock button { padding: 9px 11px; font-size: 12.5px }
}
</style>
</head>
<body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="shelf"></i><i class="monitor"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>

<div class="app">
  <header class="bar glass">
    <div class="who" data-tip="who" tabindex="0"><b>OD</b><span>openapi-diff</span></div>
    <div class="mid" id="mid"><span class="orb" aria-hidden="true"></span><span id="midtext"></span></div>
    <span class="chip num" data-tip="data" tabindex="0" id="chip"></span>
    <button class="theme-btn" type="button" id="theme" aria-label="Switch light or dark theme">Theme</button>
  </header>
  <main class="stage glass" id="stage"></main>
</div>

<nav class="dock glass" aria-label="Views">
  <button type="button" data-view="overview">Overview</button>
  <button type="button" data-view="findings">Findings</button>
  <button type="button" data-view="rules">Rules</button>
  <button type="button" data-view="specs">Specs</button>
</nav>
<div class="tip" id="tip" role="tooltip"></div>

<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById("data").textContent);
const SEV = ["breaking", "potentially-breaking", "non-breaking"];
const SEVL = {"breaking": "Breaking", "potentially-breaking": "Potentially breaking", "non-breaking": "Non-breaking"};
const SEVC = {"breaking": "var(--bad)", "potentially-breaking": "var(--warn)", "non-breaking": "var(--good)"};
const TIPS = {
  who: `<span class="t">openapi-diff ${D.version}</span>Compares two OpenAPI 3.0 or 3.1 specs and sorts every change by how likely it is to break an existing client.`,
  data: `<span class="t">Inputs</span>Old: ${esc(D.old.path)}<br>New: ${esc(D.new.path)}`,
  breaking: `<span class="t">Breaking</span>An existing client will fail: a removed path, a new required field in a request, a removed field in a response.`,
  "potentially-breaking": `<span class="t">Potentially breaking</span>Depends on the client: a new enum value in a response breaks an exhaustive switch, but most clients ignore it.`,
  "non-breaking": `<span class="t">Non-breaking</span>Existing clients keep working: added paths, optional parameters, new response fields.`,
  waived: `<span class="t">Waived</span>Accepted in the ignore file with a reason and an expiry date. Waived findings never fail CI.`,
  side: `<span class="t">Request or response side</span>The same change flips meaning by direction. A new enum value is safe in a request (more accepted) and risky in a response (clients may not know it).`,
  pointer: `<span class="t">JSON pointer</span>Where the change sits in each spec. Pointers follow $refs to the place the schema is defined, so a shared component shows its own path.`
};
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c])) }
const info = key => `<span class="i" data-tip="${key}" tabindex="0" aria-label="What does this mean?">?</span>`;
const stage = document.getElementById("stage"), tip = document.getElementById("tip");
const C = D.counts, active = D.findings.filter(f => !f.waived);
const verdict = C.breaking ? ["bad", `${C.breaking} breaking`] : C["potentially-breaking"] ? ["", "review needed"] : ["good", "no breaking changes"];
document.getElementById("midtext").textContent = `${D.old.title || D.old.path} ${D.old.version} to ${D.new.version}: ${active.length} changes`;
document.getElementById("chip").textContent = `OpenAPI ${D.old.openapi} / ${D.new.openapi}`;

function sevPill(s) { return `<span class="pill ${s}">${SEVL[s]}</span>` }

function overview() {
  const cats = Object.entries(D.byCat).map(([c, v]) => ({c, v, t: SEV.reduce((a, s) => a + v[s], 0)}));
  const max = Math.max(1, ...cats.map(x => x.t));
  const top = active.filter(f => f.severity === "breaking").slice(0, 6);
  return `<div class="head"><div><h1>${esc(D.new.title || "API")}: what changed</h1>
    <p class="sub">${esc(D.old.path)} (v${esc(D.old.version)}) against ${esc(D.new.path)} (v${esc(D.new.version)}). Each change is rated by whether an existing client would break, with request and response sides judged separately.</p></div>
    <span class="tag ${verdict[0]}">${verdict[1]}</span></div>
  <div class="tiles">
    ${SEV.map((s, i) => `<button type="button" class="card lift tile ${i === 0 ? "solid" : ""}" data-go="${s}"><span class="lbl">${SEVL[s]} ${info(s)}</span><span class="big num">${C[s]}</span><span class="note">${s === "breaking" ? "existing clients fail" : s === "non-breaking" ? "safe for clients" : "depends on the client"}</span></button>`).join("")}
    <button type="button" class="card lift tile" data-go="waived"><span class="lbl">Waived ${info("waived")}</span><span class="big num">${C.waived}</span><span class="note">accepted with a reason</span></button>
  </div>
  <section class="card panel-card"><div class="row-head"><h2>Changes by area</h2>
    <div class="legend">${SEV.map(s => `<span><i class="sw" style="--c:${SEVC[s]}"></i>${SEVL[s]}</span>`).join("")}</div></div>
    <div class="sc">${cats.map((x, i) => `<div class="row" data-f="${i}" tabindex="0" aria-label="${x.c}: ${x.t} changes">
      <div class="name">${x.c}</div>
      <div class="strack">${SEV.map(s => x.v[s] ? `<i style="width:${x.v[s] / max * 100}%;--c:${SEVC[s]}"></i>` : "").join("")}</div>
      <div class="val num">${x.t}</div></div>`).join("")}</div>
    <p class="hint">Hover or tap a row for the split. Tap a tile to open the matching findings.</p></section>
  <section class="card panel-card solid-read"><h2>Top breaking changes</h2>
    ${top.length ? `<ol class="steps">${top.map(f => `<li><b>${esc(f.context)}</b>: ${esc(f.message)} <code>${esc(f.id)}</code></li>`).join("")}</ol>` : `<p>None. Nothing here should break an existing client.</p>`}
  </section>`;
}

let filter = "all", query = "";
function findingsRows() {
  const q = query.toLowerCase();
  return D.findings.filter(f => (filter === "all" ? !f.waived : filter === "waived" ? f.waived : (!f.waived && f.severity === filter)))
    .filter(f => !q || [f.id, f.context, f.message, f.old, f.new].join(" ").toLowerCase().includes(q));
}
function findingsTable() {
  const rows = findingsRows();
  if (!rows.length) return `<div class="empty">No findings match.</div>`;
  return `<div class="scroll"><table><thead><tr><th>Severity</th><th>Rule</th><th>Where</th><th>What changed</th><th>Pointer ${info("pointer")}</th></tr></thead><tbody>
    ${rows.map(f => `<tr class="${f.waived ? "waived" : ""}"><td>${f.waived ? `<span class="pill flat" title="${esc(f.waived)}">waived</span>` : sevPill(f.severity)}${f.side ? `<div class="note">${f.side}</div>` : ""}</td>
      <td><code class="rid">${esc(f.id)}</code></td><td>${esc(f.context)}</td><td>${esc(f.message)}${f.waived ? `<div class="note">Reason: ${esc(f.waived)}</div>` : ""}</td>
      <td>${f.old ? `<div><span class="note">old</span> <code>${esc(f.old)}</code></div>` : ""}${f.new ? `<div><span class="note">new</span> <code>${esc(f.new)}</code></div>` : ""}</td></tr>`).join("")}
  </tbody></table></div>`;
}
function findings() {
  const opts = [["all", `All active (${active.length})`], ...SEV.map(s => [s, `${SEVL[s]} (${C[s]})`]), ["waived", `Waived (${C.waived})`]];
  return `<div class="head"><div><h1>Findings</h1><p class="sub">Every change, worst first. The side ${info("side")} says whether the change sits in what clients send or what they read.</p></div></div>
  <div class="row-head"><div class="filters" role="group" aria-label="Filter by severity">${opts.map(([k, l]) => `<button type="button" data-filter="${k}" aria-pressed="${filter === k}">${l}</button>`).join("")}</div>
    <input class="search" id="q" type="search" placeholder="Search rule, path, message" value="${esc(query)}" aria-label="Search findings"></div>
  <section class="card panel-card solid-read" id="ftable">${findingsTable()}</section>
  ${D.warnings.length ? `<section class="card panel-card"><h2>Warnings</h2><ul class="steps">${D.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></section>` : ""}`;
}

function rules() {
  return `<div class="head"><div><h1>Rule catalog</h1><p class="sub">${D.rules.length} rules. Direction-aware rules carry one severity for requests and one for responses ${info("side")}.</p></div></div>
  <section class="card panel-card solid-read"><div class="scroll"><table><thead><tr><th>Rule</th><th>Area</th><th>Request</th><th>Response</th><th class="n">Hits</th><th>Why</th></tr></thead><tbody>
  ${D.rules.map(r => `<tr><td><code>${esc(r.id)}</code><div class="note">${esc(r.title)}</div></td><td>${esc(r.cat)}</td><td>${sevPill(r.req)}</td><td>${sevPill(r.resp)}</td><td class="n num">${r.hits || ""}</td><td>${esc(r.why)}</td></tr>`).join("")}
  </tbody></table></div></section>`;
}

function specs() {
  const card = (label, s) => `<section class="card lift panel-card"><h2>${label}</h2><dl class="kv">
    <dt>File</dt><dd><code>${esc(s.path)}</code></dd><dt>Title</dt><dd>${esc(s.title)}</dd><dt>API version</dt><dd class="num">${esc(s.version)}</dd>
    <dt>OpenAPI</dt><dd class="num">${esc(s.openapi)}</dd><dt>Operations</dt><dd class="num">${s.operations}</dd></dl></section>`;
  return `<div class="head"><div><h1>Inputs and method</h1><p class="sub">What was compared and how to read the result.</p></div></div>
  <div class="grid2">${card("Old spec", D.old)}${card("New spec", D.new)}</div>
  <section class="card panel-card solid-read"><h2>How the verdict is made</h2><ol class="steps">
    <li>Both files are parsed (YAML or JSON). Local $refs are followed on demand; refs to the web or outside the root folder are refused.</li>
    <li>Paths are matched by template, so <code>/books/{id}</code> and <code>/books/{bookId}</code> are the same path.</li>
    <li>Schemas are compared recursively. A change in a request is judged from the client that sends it; a change in a response from the client that reads it.</li>
    <li>CI fails (exit 1) when any non-waived finding is at or above <code>--fail-on</code>, which defaults to breaking.</li>
  </ol><p class="hint">oneOf, anyOf and allOf members are matched by $ref name or position, not by meaning. Moving a property between allOf members shows up as a removal plus an addition.</p></section>`;
}

/* Tooltips: hover with a mouse, focus with a keyboard, tap on a phone */
const SEL = "[data-tip],[data-f]";
let tipFor = null;
function tipHTML(el) {
  if (el.dataset.tip) return TIPS[el.dataset.tip] || "";
  if (el.dataset.f) {
    const [c, v] = Object.entries(D.byCat)[+el.dataset.f];
    return `<span class="t">${esc(c)}</span>${SEV.map(s => `<div class="r"><span>${SEVL[s]}</span><span class="num">${v[s]}</span></div>`).join("")}`;
  }
  return "";
}
function showTip(el) {
  const h = tipHTML(el);
  if (!h) return hideTip();
  tipFor = el; tip.innerHTML = h; tip.classList.add("on");
  const r = (el.classList.contains("row") ? el.querySelector(".strack") : el).getBoundingClientRect();
  const t = tip.getBoundingClientRect(), pad = 12;
  const left = Math.max(pad, Math.min(r.left + r.width / 2 - t.width / 2, innerWidth - t.width - pad));
  let top = r.top - t.height - 10;
  if (top < pad) top = Math.min(r.bottom + 10, innerHeight - t.height - pad);
  tip.style.left = left + "px"; tip.style.top = Math.max(pad, top) + "px";
}
function hideTip() { tipFor = null; tip.classList.remove("on") }
document.addEventListener("pointerover", e => {
  if (e.pointerType !== "mouse") return;
  const el = e.target.closest(SEL);
  if (el && el !== tipFor) showTip(el); else if (!el && tipFor) hideTip();
});
document.addEventListener("click", e => {
  const go = e.target.closest("[data-go]");
  if (go) { filter = go.dataset.go; show("findings"); return }
  const fb = e.target.closest("[data-filter]");
  if (fb) { filter = fb.dataset.filter; document.querySelectorAll("[data-filter]").forEach(b => b.setAttribute("aria-pressed", b === fb)); document.getElementById("ftable").innerHTML = findingsTable(); return }
  const el = e.target.closest(SEL);
  if (el) { el === tipFor && e.pointerType !== "mouse" ? hideTip() : showTip(el) } else hideTip();
});
document.addEventListener("input", e => { if (e.target.id === "q") { query = e.target.value; document.getElementById("ftable").innerHTML = findingsTable() } });
document.addEventListener("focusin", e => { const el = e.target.closest(SEL); if (el && e.target === el) showTip(el) });
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip() });
addEventListener("scroll", hideTip, {passive: true});
addEventListener("resize", hideTip);

/* Theme: ?theme=dark|light forces one; the button toggles. */
const root = document.documentElement;
const forced = new URLSearchParams(location.search).get("theme");
if (forced === "dark" || forced === "light") root.dataset.theme = forced;
document.getElementById("theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
});

const VIEWS = {overview, findings, rules, specs};
function show(name, keepHash) {
  hideTip();
  const cur = VIEWS[name] ? name : "overview";
  stage.innerHTML = `<div class="view">${VIEWS[cur]()}</div>`;
  document.querySelectorAll(".dock button").forEach(b => b.dataset.view === cur ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  if (!keepHash) { try { history.replaceState(null, "", location.search + "#" + cur) } catch (_) {} scrollTo({top: 0}) }
}
document.querySelectorAll(".dock button").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));
addEventListener("hashchange", () => show(location.hash.slice(1), true));
show(location.hash.slice(1), true);
</script>
</body>
</html>
"""
