"""Single-file NOESIS app page (todo grid, daily logs, settings); shipped as Python so the .pyz bundle carries it."""

PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOESIS</title>
<style>
:root {
  --text: #1f2329; --text-2: #646a73; --text-3: #8f959e; --line: #e5e7eb; --line-2: #eff0f2;
  --bg: #ffffff; --bg-hover: #f5f6f7; --bg-side: #f7f7f8; --blue: #3370ff; --blue-bg: #eef3ff;
  --red: #d83931; --orange: #ff8800; --yellow: #dc9b04; --gray: #8f959e; --green: #22b14c;
  --row: 42px;
}
* { box-sizing: border-box; scrollbar-width: none; }
*::-webkit-scrollbar { display: none; width: 0; height: 0; }
html, body { margin: 0; height: 100%; overflow: hidden; background: var(--bg); color: var(--text);
  font: 13px/1.5 -apple-system, "PingFang SC", "Helvetica Neue", "Microsoft YaHei", sans-serif; }
button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
.app { display: flex; height: 100vh; }
.side { width: 208px; flex: none; background: var(--bg-side); border-right: 1px solid rgba(15,23,42,.07); padding: 16px 10px 12px;
  display: flex; flex-direction: column; gap: 2px; }
.brand { font-size: 14.5px; font-weight: 600; padding: 2px 10px 14px; letter-spacing: .3px; color: #16181d; }
.brand small { color: var(--text-3); font-weight: 400; margin-left: 6px; font-size: 11.5px; letter-spacing: 0; }
.nav { display: flex; align-items: center; gap: 9px; width: 100%; height: 34px; padding: 0 10px; border-radius: 8px; text-align: left;
  color: #373c46; transition: background .12s, color .12s; }
.nav svg { width: 15px; height: 15px; flex: none; stroke: currentColor; fill: none; stroke-width: 1.55; stroke-linecap: round; stroke-linejoin: round; opacity: .78; }
.nav:hover { background: rgba(15,23,42,.045); color: #16181d; }
.nav.active { background: rgba(15,23,42,.075); color: #16181d; font-weight: 500; }
.nav.active svg { opacity: 1; }
.nav .badge { margin-left: auto; padding: 0 4px; border-radius: 6px; line-height: 18px; text-align: right;
  color: var(--text-3); background: transparent; font-size: 11.5px; font-weight: 400; font-variant-numeric: tabular-nums; }
.nav .badge:empty { display: none; }
.nav.active .badge { color: #525866; background: transparent; }
body.docked-side .side { width: 100%; border-right: 0; }
body.docked-side main { display: none; }
/* Inside the Dock app the page runs under a transparent title bar: leave room for the window buttons. */
.native .side { padding-top: 46px; }
.side .bottom { margin-top: auto; }
main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.view { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.view[hidden] { display: none; }
.top { display: flex; align-items: center; gap: 12px; height: 56px; flex: none; padding: 0 20px; border-bottom: 1px solid var(--line-2); }
.top h1 { font-size: 16px; font-weight: 600; margin: 0; white-space: nowrap; }
.top .sub { color: var(--text-3); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.spacer { flex: 1; }
.search { height: 30px; width: 220px; min-width: 120px; flex: 0 1 220px; border: 1px solid var(--line); border-radius: 6px;
  padding: 0 10px; font: inherit; outline: none; }
.search:focus { border-color: var(--blue); }
.btn { height: 30px; padding: 0 12px; border-radius: 6px; border: 1px solid var(--line); background: #fff; white-space: nowrap; flex: none; }
.btn:hover { background: var(--bg-hover); }
.btn.primary { background: var(--blue); border-color: var(--blue); color: #fff; }
.btn.primary:hover { background: #4e83fd; }
.btn.danger { color: var(--red); }
.btn[hidden] { display: none; }
.today-pill { height: 30px; padding: 0 11px; border-radius: 15px; border: 1px solid var(--line-2);
  background: var(--bg-hover); color: var(--text-3); font-size: 12px; white-space: nowrap; flex: none;
  font-variant-numeric: tabular-nums; }
.today-pill:empty { display: none; }
.today-pill:disabled { cursor: default; }
.today-pill.has-done { background: #e8f8e6; border-color: #cbeec6; color: #1f7a17; font-weight: 500; }
.today-pill.has-done:hover { background: #daf3d7; }
.wrap { flex: 1; min-height: 0; overflow: auto; padding: 0 0 32px; }

/* Columns share the window width; minimums only overflow on very narrow windows. */
.grid { width: 100%; min-width: 1150px; font-size: 14px; }
.row { display: flex; min-height: var(--row); }
.cell { border-right: 1px solid var(--line-2); border-bottom: 1px solid var(--line-2); padding: 0 8px;
  display: flex; align-items: center; gap: 6px; overflow: hidden; background: inherit; }
.c-title { flex: 3 1 0; min-width: 300px; } .c-tag { flex: 0 0 116px; } .c-status { flex: 0 0 82px; }
.c-cat { flex: 1 1 0; min-width: 100px; } .c-note { flex: 2 1 0; min-width: 120px; } .c-folder { flex: 2 1 0; min-width: 140px; }
.c-dur { flex: 0 0 146px; } .c-upd { flex: 0 0 100px; } .c-crt { flex: 0 0 100px; border-right: 0; }
.c-parent { flex: 1 1 0; min-width: 100px; border-right: 0; display: none; }
/* The indented tree already shows parentage; the column returns when there is room for it. */
@media (min-width: 1600px) { .c-parent { display: flex; } .c-crt { border-right: 1px solid var(--line-2); } }
.cell.frozen { position: sticky; left: 0; z-index: 2; border-right: 1px solid var(--line); }
.head { position: sticky; top: 0; z-index: 4; background: #fff; }
.head .cell { height: 40px; color: var(--text-2); border-bottom: 1px solid var(--line); background: #fff; }
.head .cell.frozen { z-index: 5; }
.head .cell { position: relative; }
.grip { position: absolute; top: 0; right: -1px; width: 7px; height: 100%; cursor: col-resize; z-index: 1; }
.grip:hover, .grip.on { background: linear-gradient(var(--blue), var(--blue)) center / 2px 100% no-repeat; }
body.resizing, body.resizing * { cursor: col-resize !important; user-select: none; }
.head .icon { color: var(--text-3); width: 14px; height: 14px; flex: none; display: inline-flex; }
.head .icon svg { width: 14px; height: 14px; stroke: currentColor; fill: none; stroke-width: 1.4; stroke-linecap: round; stroke-linejoin: round; }
.data { background: #fff; }
.data:hover, .data.selected { background: var(--bg-hover); }
.data .cell.editable { cursor: pointer; }
.data .cell.editable:hover { box-shadow: inset 0 0 0 1px #bacefd; }
.drag { width: 16px; height: 22px; flex: none; display: inline-flex; align-items: center; justify-content: center;
  color: var(--text-3); opacity: 0; cursor: grab; border-radius: 3px; }
.data:hover .drag, .data.dragging .drag { opacity: 1; }
.drag:hover { color: var(--text); background: var(--line); }
.drag svg { width: 12px; height: 12px; fill: currentColor; }
body.dragging, body.dragging * { cursor: grabbing !important; user-select: none; }
body.dragging .data:hover { background: #fff; }
body.dragging .data.selected:hover { background: var(--bg-hover); }
body.dragging .data:hover .rowtools, body.dragging .data:hover .add-folder { display: none; }
body.dragging .data:not(.dragging):hover .drag { opacity: 0; }
body.dragging .data:not(.selected):hover .idx .num { display: inline; }
body.dragging .data:not(.selected):hover .idx input { display: none; }
body.dragging .data:not(.drop-inside) .cell.editable:hover { box-shadow: none; }
.data.dragging { opacity: .38; }
.data.drop-inside { background: var(--blue-bg) !important; }
.data.drop-inside .cell { box-shadow: inset 0 1.5px 0 var(--blue), inset 0 -1.5px 0 var(--blue); }
.data.drop-inside .cell.frozen { box-shadow: inset 2px 1.5px 0 var(--blue), inset 0 -1.5px 0 var(--blue); }
.ghead.drop-group { background: var(--blue-bg); }
.ghead.drop-group .cell { box-shadow: inset 0 1.5px 0 var(--blue), inset 0 -1.5px 0 var(--blue); }
.addrow.drop-out .cell { background: #f0f5ff; color: var(--blue); }
.drop-line { position: fixed; height: 2px; background: var(--blue); z-index: 25; pointer-events: none; border-radius: 1px; }
.drop-line::before { content: ''; position: absolute; left: -4px; top: -3px; width: 8px; height: 8px;
  border-radius: 50%; background: var(--blue); }
.drag-ghost { position: fixed; z-index: 30; pointer-events: none; display: flex; align-items: center; gap: 8px;
  max-width: 360px; padding: 6px 10px; border-radius: 8px; background: #fff; border: 1px solid var(--line);
  box-shadow: 0 8px 24px rgba(31,35,41,.16); font-size: 13px; }
.drag-ghost .g-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 180px; font-weight: 500; }
.drag-ghost .g-sub { color: var(--text-3); font-size: 12px; flex: none; }
.drag-ghost .g-hint { padding: 1px 8px; border-radius: 10px; font-size: 11px; flex: none;
  background: var(--blue-bg); color: var(--blue); font-weight: 500; max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.drag-ghost .g-hint.out { background: #e8f8e6; color: #1f7a17; }
.idx { width: 28px; flex: none; color: var(--text-3); font-size: 13px; text-align: center; font-variant-numeric: tabular-nums; }
.idx input { display: none; margin: 0; width: 16px; height: 16px; cursor: pointer; vertical-align: middle; }
.data:hover .idx .num, .data.selected .idx .num { display: none; }
.data:hover .idx input, .data.selected .idx input, .head .idx input { display: inline-block; }
.caret { width: 22px; flex: none; color: var(--text-2); font-size: 11px; text-align: center; }
.caret button { width: 22px; height: 22px; border-radius: 4px; }
.caret button:hover { background: var(--line); }
.title { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.title.empty { color: var(--text-3); }
.done-mark { color: #1f7a17; font-size: 12px; font-weight: 600; flex: none; }
.parent-ref { color: var(--text-3); font-size: 12px; flex: 0 1 auto; max-width: 40%;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.subcount { color: var(--text-3); font-size: 13px; flex: none; }
.rowtools { display: none; gap: 6px; flex: none; }
.data:hover .rowtools { display: flex; }
.tool { height: 28px; padding: 0 10px; border: 1px solid var(--line); border-radius: 6px; background: #fff;
  color: var(--text-2); font-size: 13px; white-space: nowrap; }
.tool:hover { color: var(--blue); border-color: var(--blue); }
.pill { display: inline-flex; align-items: center; gap: 3px; height: 24px; padding: 0 10px; border-radius: 12px;
  font-size: 13px; white-space: nowrap; line-height: 24px; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
.tag-urgent_important { background: var(--red); color: #fff; }
.tag-important { background: var(--orange); color: #fff; }
.tag-urgent { background: var(--yellow); color: #fff; }
.tag-neither { background: var(--gray); color: #fff; }
.st-todo { background: var(--blue-bg); color: #1f2329; }
.st-doing { background: #fff1d6; color: #8f5c00; }
.st-done { background: var(--green); color: #fff; }
.st-done-today { background: #e8f8e6; color: #1f7a17; }
.muted { color: var(--text-3); }
.clip { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.folders { display: flex; gap: 4px; align-items: center; min-width: 0; overflow: hidden; flex: 1; }
.chip { display: inline-flex; align-items: center; gap: 4px; height: 26px; max-width: 150px; padding: 0 8px;
  border-radius: 4px; background: #f0f1f2; font-size: 13px; flex: none; }
.chip:hover { background: var(--blue-bg); color: var(--blue); }
.chip .x { display: none; color: var(--text-3); padding: 0 1px; }
.chip:hover .x { display: inline; }
.chip .x:hover { color: var(--red); }
.chip.missing { text-decoration: line-through; color: var(--text-3); }
.add-folder { visibility: hidden; flex: none; width: 26px; height: 26px; border-radius: 4px; color: var(--text-2); font-size: 15px; }
.data:hover .add-folder { visibility: visible; }
.add-folder:hover { background: var(--line); color: var(--blue); }
.group { margin: 12px 0 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); scroll-margin-top: 44px; }
.ghead { display: flex; height: 44px; background: #fff; }
.ghead .cell { border-bottom: 0; }
.ghead .cell.frozen { cursor: pointer; }
.cell.rest { flex: 1 1 0; border-right: 0; }
.ghead .fold { width: 24px; height: 24px; color: var(--text-2); font-size: 11px; flex: none; }
.ghead .count { margin-left: auto; color: var(--text-3); font-size: 13px; white-space: nowrap; }
.ghead + .rows .data:first-child .cell, .ghead + .rows .addrow .cell { border-top: 1px solid var(--line-2); }
.addrow .cell { color: var(--text-3); font-size: 20px; border-bottom: 0; }
.addrow .cell.frozen { cursor: pointer; }
.addrow .cell.frozen:hover { color: var(--blue); background: var(--bg-hover); }
.collapsed .rows { display: none; }
.editor { position: fixed; z-index: 20; border: 2px solid var(--blue); background: #fff; font: inherit; padding: 5px 8px;
  outline: none; resize: none; border-radius: 2px; box-shadow: 0 4px 12px rgba(31,35,41,.12); }
.menu { position: fixed; z-index: 20; background: #fff; border: 1px solid var(--line); border-radius: 8px;
  box-shadow: 0 6px 24px rgba(31,35,41,.12); padding: 4px; min-width: 160px; }
.menu button { display: flex; width: 100%; align-items: center; padding: 6px 8px; border-radius: 4px; }
.menu button:hover { background: var(--bg-hover); }
.menu .clear { color: var(--text-2); }
.toast { position: fixed; left: 50%; top: 16px; transform: translateX(-50%); background: #1f2329; color: #fff;
  padding: 8px 14px; border-radius: 6px; z-index: 30; font-size: 13px; }
.empty-board { padding: 60px 20px; text-align: center; color: var(--text-3); }

.daily { flex: 1; min-height: 0; display: flex; }
.days { width: 184px; flex: none; border-right: 1px solid var(--line-2); overflow: auto; padding: 4px 8px 24px; }
.month { color: var(--text-3); font-size: 12px; padding: 12px 10px 4px; }
.day { display: flex; justify-content: space-between; width: 100%; padding: 7px 10px; border-radius: 6px; }
.day:hover { background: var(--bg-hover); }
.day.active { background: var(--blue-bg); color: var(--blue); }
.day .week { color: var(--text-3); font-size: 12px; }
.doc { flex: 1; min-width: 0; overflow: auto; padding: 28px 48px 80px; }
.doc article { max-width: 880px; margin: 0 auto; font-size: 14px; line-height: 1.75; overflow-wrap: anywhere; }
.doc h1 { font-size: 22px; margin: 0 0 16px; }
.doc h2 { font-size: 17px; margin: 28px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line-2); }
.doc h3 { font-size: 15px; margin: 22px 0 8px; }
.doc h4 { font-size: 14px; margin: 16px 0 6px; color: var(--text-2); }
.doc ul { padding-left: 22px; margin: 6px 0; }
.doc a { color: var(--blue); text-decoration: none; }
.doc a:hover { text-decoration: underline; }
.doc code { background: #f2f3f5; border-radius: 4px; padding: 1px 4px; font-size: 12.5px; }
.doc pre { background: #f5f6f7; border-radius: 6px; padding: 10px 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
.doc table { border-collapse: collapse; width: 100%; font-size: 13px; margin: 8px 0; table-layout: fixed; }
.doc th, .doc td { border: 1px solid var(--line); padding: 6px 10px; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
.doc th { background: #f5f6f7; font-weight: 500; }
.doc .empty-board { padding-top: 120px; }
.doc li h1, .doc li h2, .doc li h3, .doc li h4, .doc li h5, .doc li h6 { font-size: 14px; margin: 10px 0 4px; padding: 0; border: 0; color: var(--text); }
.doc li p { margin: 4px 0; }
.doc li table, .doc li pre { margin: 6px 0; }
.goal-doc .task-list-item { list-style: none; }
.goal-doc .task-list-item-checkbox { margin: 0 7px 0 -19px; vertical-align: -1px; }
.goal-doc .task-list-item-checkbox:enabled { cursor: pointer; }
.goal-doc li:has(> .task-list-item-checkbox:checked), .goal-doc li:has(> p > .task-list-item-checkbox:checked) { color: var(--text-3); }
.g-hero { max-width: 880px; margin: 0 auto 12px; }
.g-title { font-size: 22px; font-weight: 600; margin: 0 0 4px; }
.g-motto { color: var(--text-2); font-size: 14px; margin: 0 0 16px; }
.g-stage { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; margin: 0 0 14px; padding: 10px 14px;
  border-radius: 8px; background: var(--blue-bg); }
.g-stage-label { color: var(--blue); font-size: 12px; font-weight: 500; }
.g-stage-name { font-size: 15px; font-weight: 600; }
.g-stage-date { color: var(--text-2); font-size: 12px; margin-left: auto; font-variant-numeric: tabular-nums; }
.g-hist { max-width: 880px; margin: 0 auto; }
#view-routine .top { gap: 10px; }
.r-weeknav { display: inline-flex; gap: 4px; flex: none; }
.r-weeknav .btn { height: 28px; padding: 0 10px; font-variant-numeric: tabular-nums; }
.r-weeknav[hidden], #routine-mode[hidden], #goal-tab[hidden] { display: none; }
.r-strip { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; }
.r-dbtn { display: flex; flex-direction: column; align-items: center; gap: 1px; padding: 8px 4px; border-radius: 10px; background: #fff;
  border: 1px solid var(--line-2); font-variant-numeric: tabular-nums; min-width: 0; }
.r-dbtn:hover { border-color: var(--line); }
.r-dbtn.on { border-color: var(--blue); box-shadow: inset 0 0 0 1px var(--blue); }
.r-dw { font-size: 12px; color: var(--text-2); white-space: nowrap; }
.r-dd { font-size: 15px; font-weight: 600; }
.r-dn { font-size: 11px; color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
.today > .r-dw, .today > .r-dd { color: var(--blue); }
.r-split { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(280px, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1040px) { .r-split { grid-template-columns: minmax(0, 1fr); } }
.r-side { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.r-row { display: grid; grid-template-columns: 50px 16px minmax(0, 1fr) 22px; column-gap: 10px; padding: 10px 8px; border-radius: 8px; }
.r-row.past { opacity: .5; }
.r-row.now { background: var(--blue-bg); }
.r-time { display: flex; flex-direction: column; color: var(--text-3); font-size: 12px; line-height: 1.5; font-variant-numeric: tabular-nums; }
.r-time b { color: var(--text); font-weight: 600; font-size: 13px; }
.r-rail { position: relative; display: flex; justify-content: center; }
.r-rail::before { content: ''; position: absolute; top: -10px; bottom: -10px; width: 2px; background: var(--line-2); }
.r-row:first-child .r-rail::before { top: 8px; }
.r-row:last-child .r-rail::before { bottom: calc(100% - 8px); }
.r-dot { position: relative; width: 12px; height: 12px; margin-top: 3px; border-radius: 50%; background: var(--k); box-shadow: 0 0 0 3px #fff; }
.r-row.now .r-dot { box-shadow: 0 0 0 3px var(--blue-bg), 0 0 0 5px var(--k); }
.r-row.gap .r-dot { background: #fff; border: 2px dashed var(--line); }
.r-body { min-width: 0; }
.r-title { font-size: 14px; font-weight: 500; }
.r-row.gap .r-title { color: var(--text-3); font-size: 13px; font-weight: 400; }
.r-meta { display: flex; align-items: center; gap: 6px; margin-top: 2px; color: var(--text-3); font-size: 12px; font-variant-numeric: tabular-nums; }
.r-kind { padding: 0 6px; border-radius: 4px; font-size: 11px; line-height: 17px; color: var(--k); background: color-mix(in srgb, var(--k) 13%, #fff); }
.r-note { margin-top: 4px; color: var(--text-2); font-size: 12.5px; line-height: 1.6; }
.r-prog { margin-top: 8px; }
.r-prog-text { margin-top: 4px; color: var(--blue); font-size: 12px; font-weight: 500; }
.r-check { width: 17px; height: 17px; margin: 2px 0 0; cursor: pointer; accent-color: var(--green); }
.r-check:disabled { cursor: default; }
.r-now-title { margin: 8px 0 2px; font-size: 18px; font-weight: 600; }
.r-now-sub { color: var(--text-2); font-size: 12.5px; font-variant-numeric: tabular-nums; }
.r-next { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--line-2); color: var(--text-2); font-size: 12.5px; }
.r-tip { color: var(--text-2); font-size: 13px; line-height: 1.7; }
.r-alloc { display: flex; flex-direction: column; gap: 9px; }
.r-arow { display: grid; grid-template-columns: 56px minmax(0, 1fr) 84px; align-items: center; gap: 10px; font-size: 12.5px; }
.r-arow .g-fill { background: var(--k); }
.r-aval { text-align: right; color: var(--text-2); font-variant-numeric: tabular-nums; white-space: nowrap; }
.r-error { padding: 14px 16px; border: 1px solid #f6c7c4; border-radius: 10px; background: #fff5f4; color: var(--red); white-space: pre-wrap; }
.r-week { display: grid; grid-template-columns: 46px repeat(7, minmax(0, 1fr)); }
.r-wh { display: flex; flex-direction: column; align-items: center; padding: 4px 2px 8px; border-radius: 8px; font-variant-numeric: tabular-nums; min-width: 0; }
.r-wh:hover { background: var(--bg-hover); }
.r-axis { position: relative; }
.r-axis span { position: absolute; right: 8px; transform: translateY(-50%); color: var(--text-3); font-size: 11px; font-variant-numeric: tabular-nums; }
.r-col { position: relative; border-left: 1px solid var(--line-2);
  background-image: repeating-linear-gradient(to bottom, var(--line-2) 0 1px, transparent 1px var(--hour)); }
.r-col.today { background-color: rgba(51,112,255,.04); }
.r-blk { position: absolute; left: 3px; right: 3px; display: flex; flex-direction: column; justify-content: flex-start;
  overflow: hidden; padding: 2px 6px; border-radius: 5px; border-left: 3px solid var(--k);
  background: color-mix(in srgb, var(--k) 15%, #fff); color: var(--text); font-size: 11.5px; line-height: 1.35; text-align: left; }
.r-blk:hover { z-index: 2; filter: brightness(.97); }
.r-blk b { display: block; overflow: hidden; font-weight: 500; white-space: nowrap; text-overflow: ellipsis; }
.r-blk small { color: var(--text-2); font-size: 10.5px; font-variant-numeric: tabular-nums; }
.r-blk.done b::after { content: ' ✓'; color: var(--green); font-weight: 700; }
.r-blk.sleep { border-left-color: #a5a8e6; background: repeating-linear-gradient(135deg, #f0f1fb 0 6px, #f7f7fd 6px 12px); color: var(--text-3); cursor: default; }
.r-nowline { position: absolute; left: -1px; right: 0; z-index: 3; height: 2px; background: var(--red); pointer-events: none; }
.r-nowline::before { content: ''; position: absolute; left: -4px; top: -3px; width: 8px; height: 8px; border-radius: 50%; background: var(--red); }
.g-hist-day { font-size: 14px; font-weight: 600; margin: 22px 0 8px; padding-bottom: 6px; border-bottom: 1px solid var(--line-2); }
.g-hist-day:first-child { margin-top: 0; }
.g-rev { display: grid; grid-template-columns: 52px 84px minmax(0, 1fr); gap: 10px; padding: 8px 0; font-size: 13px; }
.g-rev + .g-rev { border-top: 1px dashed var(--line-2); }
.g-rev-time { color: var(--text-3); font-variant-numeric: tabular-nums; }
.g-rev-src { justify-self: start; height: 20px; padding: 0 7px; border-radius: 4px; background: var(--bg-hover); color: var(--text-2); font-size: 12px; line-height: 20px; }
.g-rev-list { display: flex; flex-direction: column; gap: 3px; min-width: 0; overflow-wrap: anywhere; }
.g-chg-done { color: #1f7a17; }
.g-chg-undone { color: var(--text-3); }
.g-chg-add { color: var(--text); }
.g-chg-del { color: var(--red); text-decoration: line-through; }
.g-chg-note { color: var(--text-3); }
.g-stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
@media (max-width: 900px) { .g-stats { grid-template-columns: minmax(0, 1fr); } }
.g-stat { display: flex; flex-direction: column; gap: 6px; border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; min-width: 0; }
.g-label { color: var(--text-3); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.g-num { font-size: 26px; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums; }
.g-num small { margin-left: 4px; color: var(--text-2); font-size: 13px; font-weight: 400; }
.g-track { height: 6px; border-radius: 3px; background: var(--line-2); overflow: hidden; }
.g-fill { height: 100%; border-radius: 3px; background: var(--blue); }
.g-fill.done { background: var(--green); }
.g-secs { margin-top: 12px; border: 1px solid var(--line); border-radius: 8px; padding: 6px 14px; }
.g-sec { display: grid; grid-template-columns: minmax(0, 1fr) 160px 48px; align-items: center; gap: 12px; height: 32px; font-size: 13px; }
.g-sec-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.g-sec-n { text-align: right; color: var(--text-2); font-variant-numeric: tabular-nums; }

.settings { flex: 1; overflow: auto; padding: 28px 40px; }
.card { max-width: 640px; border: 1px solid var(--line); border-radius: 8px; }
.setting { display: flex; align-items: center; gap: 16px; padding: 16px 20px; }
.setting + .setting { border-top: 1px solid var(--line-2); }
.setting .label { font-weight: 500; }
.setting .hint { color: var(--text-3); font-size: 12px; margin-top: 2px; }
.segment { margin-left: auto; display: inline-flex; padding: 2px; background: #f0f1f2; border-radius: 6px; flex: none; }
.segment button { height: 28px; padding: 0 14px; border-radius: 5px; color: var(--text-2); }
.segment button.on { background: #fff; color: var(--text); font-weight: 500; box-shadow: 0 1px 2px rgba(31,35,41,.12); }

.top .segment { margin-left: 0; }
.top .segment button { height: 26px; padding: 0 11px; font-size: 12.5px; }
.day-chip { display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 10px; border-radius: 13px;
  background: var(--blue-bg); color: var(--blue); font-size: 12px; font-weight: 500; flex: none; font-variant-numeric: tabular-nums; }
.day-chip:hover { background: #d0dfff; }
.day-chip[hidden] { display: none; }
.usage-wrap { flex: 1; min-height: 0; overflow: auto; padding: 20px 28px 56px; background: #fafbfc; }
.usage-inner { max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.u-cards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
@media (max-width: 1020px) { .u-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.u-card { background: #fff; border: 1px solid var(--line-2); border-radius: 10px; padding: 14px 16px;
  box-shadow: 0 1px 2px rgba(31,35,41,.03); display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.u-card .k-label { color: var(--text-2); font-size: 12px; display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.u-card .k-val { font-size: 24px; font-weight: 600; line-height: 1.25; letter-spacing: -.3px; font-variant-numeric: tabular-nums;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.u-card .k-val.model-val { font-size: 16.5px; line-height: 30px; letter-spacing: -.1px; }
.u-card .k-sub { color: var(--text-3); font-size: 12px; font-variant-numeric: tabular-nums;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.u-panel { background: #fff; border: 1px solid var(--line-2); border-radius: 10px; padding: 16px 20px;
  box-shadow: 0 1px 2px rgba(31,35,41,.03); min-width: 0; }
.u-phead { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 16px; margin-bottom: 14px; }
.u-ptitle { font-size: 14px; font-weight: 600; }
.u-psub { color: var(--text-3); font-size: 12px; font-variant-numeric: tabular-nums; }
.u-stats-pills { margin-left: auto; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 12px; color: var(--text-2); font-variant-numeric: tabular-nums; }
.u-stat-pill { padding: 2px 9px; border-radius: 10px; background: var(--bg-hover); }
.u-stat-pill.accent { background: var(--blue-bg); color: var(--blue); font-weight: 500; cursor: pointer; border: 0; font-family: inherit; font-size: inherit; }
.u-stat-pill.accent:hover { filter: brightness(.96); }
.u-stat-pill strong { font-weight: 600; color: var(--text); }
#view-usage .top { gap: 10px; }
@media (max-width: 1200px) { #view-usage .top .sub { display: none; } }

.hm-scroll { overflow-x: auto; padding-bottom: 2px; }
.hm-grid-wrap { display: flex; flex-direction: column; width: 100%; min-width: 780px; }
.hm-months { display: grid; grid-template-columns: repeat(var(--hm-cols, 53), minmax(0, 1fr)); gap: 3px;
  height: 18px; margin-left: 32px; color: var(--text-3); font-size: 11px; }
.hm-months span { white-space: nowrap; }
.hm-body { display: flex; align-items: stretch; gap: 6px; }
.hm-wlabels { width: 26px; flex: none; display: grid; grid-template-rows: repeat(7, 1fr); gap: 3px;
  color: var(--text-3); font-size: 11px; align-items: center; }
.hm-weeks { display: grid; grid-template-columns: repeat(var(--hm-cols, 53), minmax(0, 1fr)); gap: 3px; flex: 1; }
.hm-col { display: grid; grid-template-rows: repeat(7, auto); gap: 3px; }
.hm-cell { width: 100%; aspect-ratio: 1 / 1; border-radius: 3px; background: #ebedf0; cursor: pointer;
  box-shadow: inset 0 0 0 1px rgba(27,31,36,.05); transition: transform .08s ease; }
.hm-cell:hover { transform: scale(1.18); z-index: 2; box-shadow: 0 0 0 1.5px var(--text); }
.hm-cell.lv-1 { background: #9be9a8; }
.hm-cell.lv-2 { background: #40c463; }
.hm-cell.lv-3 { background: #30a14e; }
.hm-cell.lv-4 { background: #216e39; }
.hm-cell.out { opacity: .28; cursor: default; pointer-events: none; }
.hm-cell.future { background: transparent; box-shadow: none; cursor: default; pointer-events: none; }
.hm-cell.sel { outline: 2px solid var(--blue); outline-offset: 1px; z-index: 2; }
.hm-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 10px; color: var(--text-3); font-size: 11.5px; }
.hm-legend { display: inline-flex; align-items: center; gap: 4px; }
.hm-legend i { display: inline-block; width: 11px; height: 11px; border-radius: 2.5px; box-shadow: inset 0 0 0 1px rgba(27,31,36,.05); }

.u-legend { margin-left: auto; display: flex; flex-wrap: wrap; gap: 6px 12px; font-size: 12px; color: var(--text-2); }
.u-leg-item { display: inline-flex; align-items: center; gap: 5px; max-width: 220px; }
.u-dot { width: 9px; height: 9px; border-radius: 50%; flex: none; display: inline-block; }
.u-chart { position: relative; height: 212px; display: flex; flex-direction: column; padding-top: 6px; }
.u-plot { position: relative; flex: 1; display: flex; margin-left: 60px; border-bottom: 1px solid var(--line); }
.u-ylines { position: absolute; inset: 0 0 0 -60px; pointer-events: none; display: flex; flex-direction: column; justify-content: space-between; }
.u-yline { display: flex; align-items: center; gap: 6px; width: 100%; height: 0; }
.u-yline span { width: 54px; flex: none; white-space: nowrap; text-align: right; color: var(--text-3); font-size: 11px; font-variant-numeric: tabular-nums; transform: translateY(-1px); }
.u-yline i { flex: 1; border-top: 1px dashed var(--line-2); }
.u-yline:last-child i { border-top-color: transparent; }
.u-bars { position: relative; z-index: 1; flex: 1; display: flex; align-items: flex-end; gap: 4px; padding: 0 4px; height: 100%; }
.u-bcol { flex: 1; min-width: 0; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center;
  border-radius: 4px 4px 0 0; padding: 0 1px; }
.u-bcol.clickable { cursor: pointer; }
.u-bcol:hover { background: rgba(51,112,255,.05); }
.u-bcol.active { background: rgba(51,112,255,.09); }
.u-bstack { width: 100%; max-width: 34px; display: flex; flex-direction: column-reverse; border-radius: 4px 4px 0 0; overflow: hidden; min-height: 0; }
.u-bseg { width: 100%; min-height: 1.5px; transition: height .18s ease; }
.u-xlabels { display: flex; gap: 4px; margin-left: 60px; padding: 6px 4px 0; height: 22px; }
.u-xlabel { flex: 1; min-width: 0; text-align: center; color: var(--text-3); font-size: 11px; font-variant-numeric: tabular-nums;
  white-space: nowrap; overflow: visible; }

.u-split { display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(300px, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1120px) { .u-split { grid-template-columns: minmax(0, 1fr); } }
.u-share-bar { display: flex; height: 10px; border-radius: 5px; overflow: hidden; background: var(--line-2); margin-bottom: 14px; gap: 1px; }
.u-share-bar i { display: block; height: 100%; min-width: 3px; }
.u-table-wrap { overflow-x: auto; }
.u-table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.u-table th { text-align: right; color: var(--text-3); font-weight: 500; font-size: 12px; padding: 6px 8px; border-bottom: 1px solid var(--line-2); white-space: nowrap; }
.u-table th:first-child, .u-table td:first-child { text-align: left; padding-left: 2px; white-space: normal; }
.u-table th:last-child, .u-table td:last-child { padding-right: 2px; }
.u-table td { text-align: right; padding: 10px 8px; border-bottom: 1px solid var(--line-2); vertical-align: top; white-space: nowrap; line-height: 1.35; }
.u-table tr:last-child td { border-bottom: 0; }
.u-table tr:hover td { background: #fafbfc; }
.u-mcell { display: flex; align-items: flex-start; gap: 8px; min-width: 0; }
.u-mcell .u-dot { margin-top: 4px; }
.u-mbody { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.u-mname { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 240px; }
.u-mtags { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.u-src-tag { display: inline-flex; align-items: center; height: 17px; padding: 0 5px; border-radius: 4px;
  background: var(--bg-hover); color: var(--text-2); font-size: 11px; font-weight: 400; line-height: 1; flex: none; }
.u-subnum { display: block; color: var(--text-3); font-size: 11px; margin-top: 2px; white-space: nowrap; }
.u-tot-val { display: block; font-weight: 600; color: var(--text); white-space: nowrap; }
.u-tot-sub { display: flex; align-items: center; justify-content: flex-end; gap: 6px; margin-top: 2px; white-space: nowrap; }
.u-tot-pct { color: var(--text-3); font-size: 11px; min-width: 36px; text-align: right; }
.u-mini-track { width: 48px; height: 5px; border-radius: 3px; background: var(--line-2); overflow: hidden; flex: none; }
.u-mini-fill { height: 100%; border-radius: 3px; }

.u-side-stack { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.u-src-row { display: flex; flex-direction: column; gap: 5px; padding: 8px 10px; border-radius: 7px; cursor: pointer; }
.u-src-row:hover { background: var(--bg-hover); }
.u-src-row.on { background: var(--blue-bg); }
.u-src-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; font-variant-numeric: tabular-nums; }
.u-src-top > span:last-child { white-space: nowrap; flex: none; }
.u-src-name { font-weight: 500; display: flex; align-items: center; gap: 6px; min-width: 0; white-space: nowrap; }
.u-src-track { height: 6px; border-radius: 3px; background: var(--line-2); overflow: hidden; }
.u-src-fill { height: 100%; border-radius: 3px; background: var(--blue); }
.u-days-list { display: flex; flex-direction: column; max-height: 310px; overflow: auto; }
.u-day-row { display: flex; align-items: center; gap: 10px; padding: 8px 8px; border-bottom: 1px solid var(--line-2);
  font-size: 12.5px; font-variant-numeric: tabular-nums; cursor: pointer; border-radius: 5px; }
.u-day-row:last-child { border-bottom: 0; }
.u-day-row:hover { background: var(--bg-hover); }
.u-day-row.on { background: var(--blue-bg); color: var(--blue); }
.u-day-date { font-weight: 500; width: 84px; flex: none; }
.u-day-models { flex: 1; min-width: 0; color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.u-day-tot { font-weight: 600; flex: none; white-space: nowrap; }
.u-empty { padding: 32px 16px; text-align: center; color: var(--text-3); font-size: 13px; }

.u-tip { position: fixed; z-index: 40; pointer-events: none; background: #1f2329; color: #fff; padding: 9px 12px;
  border-radius: 8px; font-size: 12px; line-height: 1.55; box-shadow: 0 8px 24px rgba(0,0,0,.22);
  max-width: 300px; font-variant-numeric: tabular-nums; }
.u-tip-head { font-weight: 600; margin-bottom: 3px; color: #fff; }
.u-tip-sub { color: rgba(255,255,255,.72); font-size: 11.5px; }
.u-tip-models { margin-top: 5px; padding-top: 5px; border-top: 1px solid rgba(255,255,255,.14); display: flex; flex-direction: column; gap: 2px; }
.u-tip-mrow { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11.5px; }
.u-tip-mrow > span:last-child { white-space: nowrap; flex: none; }
.u-tip-mname { display: flex; align-items: center; gap: 5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.side-sep { margin: 12px 10px 4px; padding-top: 11px; border-top: 1px solid rgba(15,23,42,.06); font-size: 11px; color: var(--text-3);
  letter-spacing: .3px; display: flex; align-items: center; justify-content: space-between; }
.nav .wb-dot { margin-left: auto; width: 7px; height: 7px; border-radius: 50%; flex: none; display: none; }
.nav .wb-dot.running { display: inline-block; background: #4a7cff; box-shadow: 0 0 0 2px rgba(74,124,255,.16); animation: wbPulse 1.6s ease-in-out infinite; }
.nav .wb-dot.waiting { display: inline-block; background: #e68a00; box-shadow: 0 0 0 2px rgba(230,138,0,.15); }
.nav .wb-dot.done { display: inline-block; background: var(--green); box-shadow: 0 0 0 2px rgba(34,177,76,.16); }
.nav .wb-key { margin-left: auto; font-size: 11px; color: var(--text-3); opacity: 0; transition: opacity .15s; font-variant-numeric: tabular-nums; }
.nav:hover .wb-key { opacity: .5; }
.nav .wb-dot.running ~ .wb-key, .nav .wb-dot.waiting ~ .wb-key, .nav .wb-dot.done ~ .wb-key { margin-left: 6px; }
@keyframes wbPulse { 0%, 100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.2); opacity: .5; } }
.wb-dock-wrap { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; padding: 32px; background: #fafbfc; }
.wb-dock-card { width: 100%; max-width: 520px; background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 24px;
  display: flex; flex-direction: column; gap: 14px; }
.wb-dock-head { display: flex; align-items: center; gap: 12px; }
.wb-dock-badge { width: 38px; height: 38px; border-radius: 10px; display: inline-flex; align-items: center; justify-content: center;
  color: #fff; font-weight: 600; font-size: 13px; flex: none; }
.wb-dock-title { font-size: 16px; font-weight: 600; }
.wb-dock-sub { font-size: 12px; color: var(--text-2); margin-top: 2px; }
.wb-dock-meta { display: flex; flex-wrap: wrap; gap: 8px; }
.wb-pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 99px; font-size: 12px;
  background: var(--bg-hover); color: var(--text-2); border: 1px solid var(--line-2); }
.wb-pill.ok { background: #e8f8e6; border-color: #cbeec6; color: #1f7a17; }
.wb-pill.warn { background: #fff5e5; border-color: #ffd8a8; color: #b85d00; }
.wb-pill.run { background: var(--blue-bg); border-color: #c2d6ff; color: var(--blue); }
.wb-dock-actions { display: flex; flex-wrap: wrap; gap: 8px; padding-top: 4px; }
.wb-layout { flex: 1; min-height: 0; display: flex; }
.wb-history { width: 248px; flex: none; border-right: 1px solid var(--line-2); overflow: auto; padding: 10px 8px; display: flex; flex-direction: column; gap: 4px; }
.wb-hist-head { font-size: 11.5px; color: var(--text-3); padding: 4px 8px 6px; font-weight: 500; }
.wb-hist-item { text-align: left; padding: 8px 10px; border-radius: 8px; border: 1px solid transparent; display: flex; flex-direction: column; gap: 4px; }
.wb-hist-item:hover { background: var(--bg-hover); }
.wb-hist-item.active { background: var(--blue-bg); border-color: #c7d9ff; }
.wb-hist-prompt { font-size: 12.5px; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wb-hist-meta { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-3); }
.wb-main { flex: 1; min-width: 0; overflow: auto; padding: 18px 22px 32px; display: flex; flex-direction: column; gap: 16px; }
.wb-composer { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 12px; }
.wb-textarea { width: 100%; min-height: 86px; max-height: 220px; resize: vertical; border: 1px solid var(--line); border-radius: 8px;
  padding: 10px 12px; font: inherit; outline: none; line-height: 1.55; }
.wb-textarea:focus { border-color: var(--blue); }
.wb-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.wb-dir { flex: 1; min-width: 220px; height: 30px; border: 1px solid var(--line); border-radius: 6px; padding: 0 10px; font: inherit; outline: none; }
.wb-dir:focus { border-color: var(--blue); }
.wb-tools { display: flex; flex-wrap: wrap; gap: 8px; }
.wb-tool-chip { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 10px; border-radius: 8px;
  border: 1px solid var(--line); background: #fff; font-size: 12.5px; }
.wb-tool-chip.on { border-color: var(--blue); background: var(--blue-bg); color: var(--blue); font-weight: 500; }
.wb-tool-chip select { font: inherit; font-size: 11px; border: 1px solid var(--line); border-radius: 4px; background: #fff; color: var(--text-2); padding: 1px 4px; }
.wb-check { display: inline-flex; align-items: center; gap: 5px; font-size: 12.5px; color: var(--text-2); cursor: pointer; user-select: none; }
.wb-quick-dirs { display: flex; flex-wrap: wrap; gap: 6px; }
.wb-qdir { font-size: 11.5px; padding: 2px 8px; border-radius: 99px; background: var(--bg-hover); color: var(--text-2); border: 1px solid var(--line-2); }
.wb-qdir:hover { border-color: var(--blue); color: var(--blue); }
.wb-run-card { background: #fff; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; }
.wb-run-bar { display: flex; align-items: center; gap: 8px; padding: 10px 14px; border-bottom: 1px solid var(--line-2); background: #fafbfc; flex-wrap: wrap; }
.wb-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
.wb-tab { display: inline-flex; align-items: center; gap: 6px; height: 30px; padding: 0 11px; border-radius: 6px; border: 1px solid var(--line); background: #fff; font-size: 12.5px; }
.wb-tab.active { border-color: var(--blue); background: var(--blue-bg); color: var(--blue); font-weight: 500; }
.wb-tab.winner { border-color: var(--green); }
.wb-output { padding: 14px 16px; margin: 0; white-space: pre-wrap; word-break: break-word; font: 12.5px/1.6 ui-monospace, SFMono-Regular, Menlo, monospace;
  max-height: 460px; overflow: auto; background: #fff; }
.wb-diff-box { border-top: 1px solid var(--line-2); background: #fafbfc; padding: 12px 16px; }
.wb-diff-box pre { margin: 8px 0 0; white-space: pre-wrap; word-break: break-word; font: 12px/1.55 ui-monospace, SFMono-Regular, Menlo, monospace; max-height: 320px; overflow: auto; }
.wb-hook-pre { margin: 8px 0 0; padding: 10px 12px; background: var(--bg-hover); border: 1px solid var(--line-2); border-radius: 6px;
  font: 11.5px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; white-space: pre-wrap; word-break: break-all; }
</style>
<style id="colw"></style>
</head>
<body>
<div class="app">
<nav class="side">
  <div class="brand">NOESIS<small data-t="brand"></small></div>
  <button class="nav" data-view="goal"><svg viewBox="0 0 16 16"><path d="M3.5 14.5V2M3.5 2.5h8.5l-2 3 2 3H3.5"/></svg><span data-t="goal"></span><span class="badge" id="goal-badge"></span></button>
  <button class="nav" data-view="routine"><svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="6"/><path d="M8 4.8V8l2.2 1.6"/></svg><span data-t="routine"></span><span class="badge" id="routine-badge"></span></button>
  <button class="nav" data-view="todo"><svg viewBox="0 0 16 16"><rect x="2" y="2" width="12" height="12" rx="2.5"/><path d="M5 8.2l2 2 4-4.2"/></svg><span data-t="todo"></span><span class="badge" id="todo-count"></span></button>
  <button class="nav" data-view="daily"><svg viewBox="0 0 16 16"><rect x="2.5" y="1.5" width="11" height="13" rx="2"/><path d="M5 5h6M5 8h6M5 11h3.5"/></svg><span data-t="daily"></span><span class="badge" id="daily-count"></span></button>
  <button class="nav" data-view="usage"><svg viewBox="0 0 16 16"><path d="M2.5 13.5h11M4.5 11V7.5M8 11V3.5M11.5 11V5.5"/></svg><span data-t="usage"></span><span class="badge" id="usage-badge"></span></button>
  <div class="side-sep"><span data-t="wbSection"></span></div>
  <button class="nav" data-view="dispatch"><svg viewBox="0 0 16 16"><path d="M8.8 1.8L3.5 9h4.2l-.5 5.2L12.5 7H8.3l.5-5.2z"/></svg><span data-t="dispatch"></span><span class="wb-key">⌘0</span></button>
  <button class="nav wb-nav" data-view="tool:antigravity" data-tool="antigravity"><svg viewBox="0 0 16 16"><path d="M8 2.2l5 10.6H3L8 2.2z"/></svg><span data-t="toolAntigravity"></span><span class="wb-dot" id="wb-dot-antigravity"></span><span class="wb-key">⌘1</span></button>
  <button class="nav wb-nav" data-view="tool:codex" data-tool="codex"><svg viewBox="0 0 16 16"><path d="M5.5 5L2.5 8l3 3M10.5 5l3 3-3 3M8.8 3.5l-1.6 9"/></svg><span>Codex</span><span class="wb-dot" id="wb-dot-codex"></span><span class="wb-key">⌘2</span></button>
  <button class="nav wb-nav" data-view="tool:claude_code" data-tool="claude_code"><svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="5.5"/><path d="M6 6.5h4M6 9.5h2.8"/></svg><span data-t="toolClaude"></span><span class="wb-dot" id="wb-dot-claude_code"></span><span class="wb-key">⌘3</span></button>
  <button class="nav wb-nav" data-view="tool:dsh" data-tool="dsh"><svg viewBox="0 0 16 16"><rect x="2.2" y="3" width="11.6" height="10" rx="2"/><path d="M5 6.5l2 1.5-2 1.5M8.5 9.5h2.5"/></svg><span>DSH</span><span class="wb-dot" id="wb-dot-dsh"></span><span class="wb-key">⌘4</span></button>
  <button class="nav bottom" data-view="settings"><svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="2.2"/><path d="M8 1.8v1.6M8 12.6v1.6M1.8 8h1.6M12.6 8h1.6M3.6 3.6l1.1 1.1M11.3 11.3l1.1 1.1M3.6 12.4l1.1-1.1M11.3 4.7l1.1-1.1"/></svg><span data-t="settings"></span></button>
</nav>
<main>
<section class="view" id="view-goal" hidden>
  <div class="top">
    <h1 data-t="goal"></h1><span class="sub" data-t="goalSub"></span>
    <span class="spacer"></span>
    <div class="segment" id="goal-tab">
      <button data-tab="plan" data-t="goalPlan"></button>
      <button data-tab="history"></button>
    </div>
    <button class="btn" id="goal-open" data-t="goalOpen" hidden></button>
  </div>
  <div class="doc goal-doc" id="goal-doc"></div>
</section>
<section class="view" id="view-routine" hidden>
  <div class="top">
    <h1 data-t="routine"></h1><span class="sub" data-t="routineSub"></span>
    <span class="spacer"></span>
    <div class="r-weeknav" id="routine-weeknav" hidden>
      <button class="btn" id="routine-prev">‹</button><button class="btn" id="routine-this"></button><button class="btn" id="routine-next">›</button>
    </div>
    <div class="segment" id="routine-mode" hidden><button data-mode="day" data-t="rDay"></button><button data-mode="week" data-t="rWeek"></button></div>
    <button class="btn" id="routine-open" data-t="goalOpen" hidden></button>
  </div>
  <div class="usage-wrap" id="routine-wrap"><div class="usage-inner" id="routine-inner"></div></div>
</section>
<section class="view" id="view-todo">
  <div class="top">
    <h1 data-t="todo"></h1><span class="sub" data-t="todoSub"></span>
    <span class="spacer"></span>
    <button class="today-pill" id="today-pill"></button>
    <input class="search" id="search" data-t-placeholder="search">
    <button class="btn danger" id="bulk" hidden></button>
    <button class="btn primary" id="create" data-t="create"></button>
  </div>
  <div class="wrap" id="wrap"><div class="grid" id="grid"></div></div>
</section>
<section class="view" id="view-daily" hidden>
  <div class="top"><h1 data-t="daily"></h1><span class="sub" data-t="dailySub"></span></div>
  <div class="daily"><div class="days" id="days"></div><div class="doc" id="doc"></div></div>
</section>
<section class="view" id="view-usage" hidden>
  <div class="top">
    <h1 data-t="usage"></h1><span class="sub" data-t="usageSub"></span>
    <button class="day-chip" id="usage-day-chip" hidden></button>
    <span class="spacer"></span>
    <div class="segment" id="usage-source">
      <button data-src="all" data-t="srcAll"></button>
      <button data-src="codex">Codex</button>
      <button data-src="antigravity" data-t="srcAntigravity"></button>
      <button data-src="claude_code">Claude</button>
      <button data-src="dsh">DSH</button>
      <button data-src="magpie">Magpie</button>
      <button data-src="noesis">NOESIS</button>
    </div>
    <div class="segment" id="usage-period">
      <button data-period="today" data-t="pToday"></button>
      <button data-period="7d" data-t="p7d"></button>
      <button data-period="30d" data-t="p30d"></button>
      <button data-period="year" data-t="pYear"></button>
      <button data-period="365d" data-t="p365d"></button>
      <button data-period="all" data-t="pAll"></button>
    </div>
    <button class="btn" id="usage-sync" data-t="syncUsage"></button>
  </div>
  <div class="usage-wrap" id="usage-wrap"><div class="usage-inner" id="usage-inner"></div></div>
</section>
<section class="view" id="view-dispatch" hidden>
  <div class="top">
    <h1 data-t="dispatch"></h1><span class="sub" data-t="dispatchSub"></span>
    <span class="spacer"></span>
    <button class="btn" id="wb-refresh" data-t="wbRefresh"></button>
  </div>
  <div class="wb-layout">
    <div class="wb-history" id="wb-history"></div>
    <div class="wb-main" id="wb-dispatch-main">
      <div id="wb-composer-slot"></div>
      <div id="wb-run-slot"></div>
    </div>
  </div>
</section>
<section class="view" id="view-tool" hidden>
  <div class="top">
    <h1 id="wb-tool-title"></h1><span class="sub" id="wb-tool-sub"></span>
    <span class="spacer"></span>
    <button class="btn" id="wb-tool-resync" data-t="wbResync"></button>
    <button class="btn" id="wb-tool-open-ax" data-t="wbOpenAx" hidden></button>
  </div>
  <div class="wb-dock-wrap" id="wb-dock-wrap"></div>
</section>
<section class="view" id="view-settings" hidden>
  <div class="top"><h1 data-t="settings"></h1></div>
  <div class="settings">
    <div class="card">
      <div class="setting">
        <div><div class="label" data-t="language"></div><div class="hint" data-t="languageHint"></div></div>
        <div class="segment" id="lang"><button data-lang="zh">中文</button><button data-lang="en">English</button></div>
      </div>
    </div>
    <div class="card" id="wb-settings-card" style="margin-top:14px"></div>
  </div>
</section>
</main>
</div>
<script>
'use strict';
const TOKEN = '__TOKEN__';
const BRIDGE = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.noesis;
if (BRIDGE) document.documentElement.classList.add('native');
// Interface text only; task contents and daily logs stay as written.
const TEXT = {
  zh: {
    brand: '求是', goal: '目标', todo: '待办', daily: '日报', usage: '额度消耗', settings: '设置',
    goalSub: '人生方向、当前阶段与决策记录', goalOpen: '编辑原文', goalCreate: '创建目标文件',
    goalEmpty: '还没有目标。创建后会在数据目录生成 goal.md，可用 Obsidian 或任意编辑器修改，勾选会同步回文件。',
    goalDaysLeft: '距阶段截止', goalDaysUnit: '天', goalToday: '就是今天', goalOverdue: n => '已超期 ' + n + ' 天',
    goalDeadline: d => '截止 ' + d, goalNoDeadline: '未设置截止日期', goalElapsed: '时间进度',
    goalChecks: '检查项完成', goalBadge: n => n + ' 天', goalStage: '当前阶段', goalSince: d => d + ' 立下',
    goalPlan: '计划', goalHistory: n => '修订记录 ' + n, goalNoHistory: '还没有修订记录。',
    goalSources: {first: '首次记录', create: '创建', check: '页面勾选', edit: '编辑文件'},
    goalFirst: '记下了完整计划，作为之后对比的起点。', goalMore: n => '…另有 ' + n + ' 处改动，完整快照见 goal-history.jsonl',
    goalKinds: {done: '✓ 完成 ', undone: '↺ 取消完成 ', add: '＋ ', del: '－ '},
    routine: '作息', routineSub: '每天的时间安排与打卡', rDay: '日', rWeek: '周', rThisWeek: '本周',
    rPrevWeek: '上一周', rNextWeek: '下一周', rCreate: '创建作息文件',
    rEmpty: '还没有作息规划。创建后会在数据目录生成 routine.toml，用任意编辑器修改，切回应用即刷新。',
    rError: 'routine.toml 有问题，修正后切回应用即可刷新：',
    rKinds: {side: '副业', work: '上班', move: '运动', rest: '休息', life: '生活', commute: '通勤', sleep: '睡眠', gap: '空闲'},
    rToday: '今天', rNow: '现在', rFree: '空闲', rLightsOut: '熄灯睡觉', rSleeping: '睡眠时间',
    rLeft: d => '进行中 · 还剩 ' + d, rNext: (t, title) => '接下来 ' + t + ' · ' + title,
    rWakeAt: t => t + ' 起床', rUntilWake: (t, d) => '到 ' + t + ' 起床，共 ' + d,
    rDur: (h, m) => (h ? h + ' 小时' + (m ? ' ' + m + ' 分' : '') : m + ' 分钟'),
    rTips: '当天要点', rAlloc: '时间分配', rSleepTonight: '今晚睡眠', rAvgSleep: '平均睡眠', rSideTotal: '副业时长',
    rMoveTotal: '运动时长', rWeekChecks: '打卡完成', rLowSleep: '低于 7 小时，注意补觉', rOkSleep: '每晚不少于 7 小时',
    rWeekSum: '本周合计', rChecksSub: '只统计到今天', rWeekHint: '点击某一天或某个时间块，查看当天详情',
    todoSub: '本机保存，可关联文件夹', dailySub: '每日活动日志', usageSub: '本机 AI 模型与 Token 消耗记录',
    search: '搜索任务、类别、备忘', create: '＋ 新建任务', bulk: n => '删除所选（' + n + '）',
    cols: {title: '任务名称', tag: '任务标签', status: '状态', cat: '任务类别', note: '解决办法/备忘', folder: '关联文件夹',
      dur: '任务耗时', upd: '更新时间', crt: '创建时间', parent: '父记录'},
    tags: {urgent_important: '重要紧急', important: '重要不紧急', urgent: '紧急不重要', neither: '不重要不紧急'},
    statuses: {todo: '未开始', doing: '进行中', done: '已完成'},
    doneToday: '今日完成', doneEarlier: '历史已完成', jumpToday: '跳转到今日完成',
    todayPill: count => (count ? '✓ 今日完成 ' : '今日完成 ') + count, doneAt: time => '完成于今日 ' + time,
    duration: (done, d) => (done ? '已完成' : '未完成') + '，耗时' + d + '天',
    untitled: '未命名任务', subtask: '＋ 子任务', delete: '删除', clear: '清除', records: n => n + ' 条记录',
    newIn: s => '在「' + s + '」中新建任务', emptyTodo: '还没有任务。点击右上角「新建任务」，或在分组底部点击 ＋。',
    confirmDelete: n => '删除 ' + n + ' 条记录（含子任务）？此操作不可撤销。',
    folderGone: '文件夹已不存在', project: '项目：', lastActivity: '最近活动：', openFinder: '点击在访达中打开',
    unlink: '取消关联', link: '关联文件夹', failed: '操作失败，请重试。',
    month: (y, m) => y + ' 年 ' + m + ' 月', dayLabel: (m, d) => m + ' 月 ' + d + ' 日', week: '周日 周一 周二 周三 周四 周五 周六'.split(' '),
    emptyDaily: '还没有日报。运行 noesis build-daily 或等待后台任务生成。',
    resize: '拖动调整列宽，双击恢复', language: '界面语言', languageHint: '仅切换界面文字；任务内容和日报保持原文。',
    dragHandle: '拖动排序、拖入子任务或向左/向外拖出', dragOutTop: '拖出到顶层', dragOutUp: '拖出到上一级',
    dragInto: title => '设为「' + title + '」的子任务', dragToGroup: name => '移至「' + name + '」',
    dragOutToGroup: name => '拖出到「' + name + '」', dragReorder: '调整顺序',
    srcAll: '全部', srcAntigravity: '反重力', pToday: '当天', p7d: '近 7 天', p30d: '近 30 天', pYear: '本年度', p365d: '近 365 天', pAll: '累计',
    syncUsage: '↻ 同步', syncingUsage: '同步中…',
    sourceNames: {codex: 'Codex', antigravity: '反重力', claude_code: 'Claude Code', dsh: 'DSH', magpie: 'Magpie', noesis: 'NOESIS'},
    otherModels: '其他模型',
    uTotal: '总 Token 消耗', uInput: '输入与缓存', uOutput: '输出与思考', uPace: '节奏与峰值', uTopModel: '主力模型与峰值',
    uCalls: n => n + ' 次调用',
    uModelCount: n => n + ' 个模型',
    perDay: v => v + ' / 天',
    uCacheSub: (rate, hit, miss) => '缓存命中 ' + rate + '（' + hit + '）· 新输入 ' + miss,
    uOutSub: (think, plain) => think ? ('含思考推理 ' + think + ' · 回复 ' + plain) : '模型生成输出',
    uAvgSub: (avg, active, total) => '活跃日均 ' + avg + ' · 活跃 ' + active + '/' + total + ' 天',
    uPeakDay: (label, val) => '峰值 ' + label + ' · ' + val,
    uPeakHour: (label, val) => '峰值时段 ' + label + ' · ' + val,
    uNoDataSub: '当前范围内暂无消耗',
    hmTitle: '近 365 天 AI 消耗记录',
    hmHint: '点击任意日期方格可下钻查看当日 24 小时与模型明细',
    hmAllTime: v => '总累计 ' + v,
    hmAnnual: (y, v, d) => y + ' 年度 ' + v + '（' + d + ' 天）',
    hmYearTotal: v => '近一年 ' + v, hmActive: n => '活跃 ' + n + ' 天',
    hmStreak: n => '连续 ' + n + ' 天', hmBestStreak: n => '最长 ' + n + ' 天',
    hmLess: '少', hmMore: '多',
    hmMonths: '1月 2月 3月 4月 5月 6月 7月 8月 9月 10月 11月 12月'.split(' '),
    hmWeekRows: ['', '周一', '', '周三', '', '周五', ''],
    trendDayTitle: d => d + ' 按小时消耗分布',
    trendYearTitle: y => y + ' 年度按月消耗趋势',
    trendAllTitle: s => (s ? s.slice(0, 7) + ' 至今按月消耗趋势' : '全历史按月消耗趋势'),
    trendTitles: {today: '今日 24 小时消耗分布', '7d': '近 7 天每日消耗趋势', '30d': '近 30 天每日消耗趋势', year: '本年度按月消耗趋势', '365d': '近 365 天按月消耗趋势', all: '全历史按月消耗趋势'},
    modelsTitle: '模型消耗排行',
    modelsCols: {model: '模型', calls: '调用', input: '输入', cache: '缓存命中', output: '输出', total: '总 Token / 占比'},
    thinkTag: v => '思考 ' + v,
    sourcesTitle: '客户端来源占比',
    dailyListTitle: '每日消耗明细',
    emptyUsage: '暂无 AI Token 消耗记录。使用 Codex、反重力、Claude Code、DSH 或 Magpie 后点击右上角「同步」即可更新。',
    tipInputOut: (inp, cache, out) => '输入 ' + inp + '（缓存 ' + cache + '）· 输出 ' + out,
    clearDay: d => '📅 ' + d + '  ×',
    wbSection: 'AI 工作台', dispatch: '协同派发', dispatchSub: '一条任务同时发给多个工具，原生通道不封号',
    toolAntigravity: '反重力', toolClaude: 'CC',
    wbRefresh: '↻ 刷新', wbResync: '重新贴合', wbOpenAx: '打开辅助功能设置', wbReqAx: '请求辅助功能授权',
    wbDockNativeOnly: '外壳贴合需要在 NOESIS.app 桌面应用中使用；状态监控与 CLI 协同派发在浏览器里同样可用。',
    wbDockNeedsAx: '需要授予 NOESIS macOS「辅助功能」权限，才能将官方桌面窗口精确贴合在右侧区域（纯系统窗口排版，不碰账号与网络）。',
    wbDockDocked: '已贴合到右侧工作区，拖动或缩放 NOESIS 窗口时自动同步对齐。',
    wbDockLaunching: '正在启动并等待窗口贴合…',
    wbDockNotInstalled: '本机未检测到该桌面客户端，可安装官方桌面端或改用官方 CLI。',
    wbDockWaiting: '正在等待应用主窗口出现，你也可以手动切到该应用后点「重新贴合」。',
    wbStateLabels: {idle: '空闲', running: '运行中', waiting: '待确认', done: '已完成', error: '失败', stopped: '已停止', dispatched_gui: '已辅助填入'},
    wbPromptPlaceholder: '输入一条任务，同时发给勾选的多个 AI 工具并行处理…',
    wbPickDir: '选择目录', wbDirPlaceholder: '目标工作目录（绝对路径）',
    wbWorktree: 'Git Worktree 隔离（防代码互相覆盖）', wbReadOnly: '只读模式（仅分析不改文件）',
    wbAutoSubmit: '桌面粘贴后自动回车', wbSend: '⚡ 同时派发', wbSending: '派发中…',
    wbHistory: '派发记录', wbNoRuns: '还没有协同派发记录。',
    wbChannelAuto: '自动', wbChannelCli: '官方 CLI', wbChannelGui: '桌面粘贴',
    wbWinner: '选为主体', wbWinnerOn: '✓ 已选主体', wbStop: '停止', wbViewDiff: '查看改动 Diff',
    wbCleanWt: '清理 Worktree', wbWtCleaned: '已清理 Worktree', wbNoDiff: '当前 Worktree 暂无文件改动。',
    wbGuiReady: n => '已向 ' + n + ' 个桌面应用辅助填入任务',
    wbGuiBrowserCopy: '当前为浏览器模式，已复制任务文本到剪贴板，请切到对应桌面应用粘贴。',
    wbDoneTitle: name => name + ' 任务已完成',
    wbDoneBody: '点击 NOESIS 左侧工作台标签查看结果。',
    wbNotifyLabel: '后台完成桌面通知', wbNotifyHint: '在其他工具干活时，后台工具跑完后弹出本机通知提醒。',
    wbSoundLabel: '完成提示音', wbSoundHint: '后台任务完成时播放轻提示音。',
    wbAutoSubLabel: '桌面粘贴默认自动回车', wbAutoSubHint: '关闭时仅填入目标输入框等待人工确认，更稳妥。',
    wbAxLabel: 'macOS 辅助功能权限', wbAxOk: '已授权，可精确贴合外部桌面窗口', wbAxMissing: '未授权，点击前往系统设置开启',
    wbHooksTitle: '官方 Hook 配置（可选，毫秒级精准状态）',
    wbHooksHint: '即使不配置，NOESIS 也会自动只读监听本地会话日志；配置官方 Hook 可获得即时运行/待确认/完成状态。',
    wbCopy: '复制', wbCopied: '已复制',
    wbOn: '开启', wbOff: '关闭',
  },
  en: {
    brand: 'Seek truth', goal: 'Goal', todo: 'To-do', daily: 'Daily', usage: 'AI Usage', settings: 'Settings',
    goalSub: 'Life direction, current stage and decisions', goalOpen: 'Edit source', goalCreate: 'Create goal file',
    goalEmpty: 'No goal yet. Creating one writes goal.md to the data folder; edit it in Obsidian or any editor, and ticks sync back.',
    goalDaysLeft: 'Days to stage deadline', goalDaysUnit: 'days', goalToday: 'Today', goalOverdue: n => n + ' days overdue',
    goalDeadline: d => 'Due ' + d, goalNoDeadline: 'No deadline set', goalElapsed: 'Time elapsed',
    goalChecks: 'Checks done', goalBadge: n => n + 'd', goalStage: 'Current stage', goalSince: d => 'Set on ' + d,
    goalPlan: 'Plan', goalHistory: n => 'History ' + n, goalNoHistory: 'No revisions yet.',
    goalSources: {first: 'First record', create: 'Created', check: 'Ticked', edit: 'File edit'},
    goalFirst: 'Saved the full plan as the baseline for later comparison.', goalMore: n => '…' + n + ' more changes; full snapshots in goal-history.jsonl',
    goalKinds: {done: '✓ Done ', undone: '↺ Reopened ', add: '+ ', del: '− '},
    routine: 'Routine', routineSub: 'Daily schedule and check-ins', rDay: 'Day', rWeek: 'Week', rThisWeek: 'This week',
    rPrevWeek: 'Previous week', rNextWeek: 'Next week', rCreate: 'Create routine file',
    rEmpty: 'No routine yet. Creating one writes routine.toml to the data folder; edit it anywhere and switch back to refresh.',
    rError: 'routine.toml has a problem; fix it and switch back to refresh:',
    rKinds: {side: 'Side', work: 'Work', move: 'Move', rest: 'Rest', life: 'Life', commute: 'Commute', sleep: 'Sleep', gap: 'Free'},
    rToday: 'Today', rNow: 'Now', rFree: 'Free time', rLightsOut: 'Lights out', rSleeping: 'Sleep time',
    rLeft: d => 'In progress · ' + d + ' left', rNext: (t, title) => 'Next ' + t + ' · ' + title,
    rWakeAt: t => 'Wake at ' + t, rUntilWake: (t, d) => 'Until ' + t + ', ' + d,
    rDur: (h, m) => (h ? h + 'h' + (m ? ' ' + m + 'm' : '') : m + 'm'),
    rTips: 'Notes for the day', rAlloc: 'Time allocation', rSleepTonight: 'Sleep tonight', rAvgSleep: 'Avg sleep', rSideTotal: 'Side work',
    rMoveTotal: 'Exercise', rWeekChecks: 'Check-ins', rLowSleep: 'Under 7h, catch up on sleep', rOkSleep: 'At least 7h a night',
    rWeekSum: 'This week', rChecksSub: 'Counted up to today', rWeekHint: 'Click a day or block for details',
    todoSub: 'Stored locally · link folders to tasks', dailySub: 'Daily activity logs',
    usageSub: 'Local AI model & token consumption', search: 'Search tasks, categories, notes', create: '＋ New task', bulk: n => 'Delete selected (' + n + ')',
    cols: {title: 'Task', tag: 'Priority', status: 'Status', cat: 'Category', note: 'Notes', folder: 'Folders',
      dur: 'Time spent', upd: 'Updated', crt: 'Created', parent: 'Parent'},
    tags: {urgent_important: 'Critical', important: 'Important', urgent: 'Urgent', neither: 'Low'},
    statuses: {todo: 'To do', doing: 'Doing', done: 'Done'},
    doneToday: 'Done today', doneEarlier: 'Earlier done', jumpToday: 'Jump to done today',
    todayPill: count => (count ? '✓ Done today ' : 'Done today ') + count, doneAt: time => 'Completed today at ' + time,
    duration: (done, d) => (done ? 'Done' : 'Open') + ' · ' + d + (d === 1 ? ' day' : ' days'),
    untitled: 'Untitled task', subtask: '＋ Subtask', delete: 'Delete', clear: 'Clear', records: n => n + (n === 1 ? ' record' : ' records'),
    newIn: s => 'New task in “' + s + '”', emptyTodo: 'No tasks yet. Click “New task” or the ＋ under a group.',
    confirmDelete: n => 'Delete ' + n + ' record(s), including subtasks? This cannot be undone.',
    folderGone: 'Folder no longer exists', project: 'Project: ', lastActivity: 'Last activity: ', openFinder: 'Click to open in Finder',
    unlink: 'Unlink', link: 'Link a folder', failed: 'Something went wrong. Please try again.',
    month: (y, m) => ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][m - 1] + ' ' + y,
    dayLabel: (m, d) => ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][m - 1] + ' ' + d,
    week: 'Sun Mon Tue Wed Thu Fri Sat'.split(' '),
    emptyDaily: 'No daily logs yet. Run noesis build-daily or wait for the background job.',
    resize: 'Drag to resize, double-click to reset', language: 'Language', languageHint: 'Changes interface text only; tasks and daily logs keep their original wording.',
    dragHandle: 'Drag to reorder, nest, or pull out', dragOutTop: 'Move out to top level', dragOutUp: 'Move up one level',
    dragInto: title => 'Subtask of “' + title + '”', dragToGroup: name => 'Move to “' + name + '”',
    dragOutToGroup: name => 'Move out to “' + name + '”', dragReorder: 'Reorder',
    srcAll: 'All', srcAntigravity: 'Antigravity', pToday: 'Today', p7d: '7D', p30d: '30D', pYear: 'YTD', p365d: '365D', pAll: 'All',
    syncUsage: '↻ Sync', syncingUsage: 'Syncing…',
    sourceNames: {codex: 'Codex', antigravity: 'Antigravity', claude_code: 'Claude Code', dsh: 'DSH', magpie: 'Magpie', noesis: 'NOESIS'},
    otherModels: 'Other models',
    uTotal: 'Total Tokens', uInput: 'Input & Cache', uOutput: 'Output & Thinking', uPace: 'Daily Pace & Peak', uTopModel: 'Top Model & Peak',
    uCalls: n => n + (n === 1 ? ' call' : ' calls'),
    uModelCount: n => n + (n === 1 ? ' model' : ' models'),
    perDay: v => v + ' / day',
    uCacheSub: (rate, hit, miss) => 'Cache hit ' + rate + ' (' + hit + ') · Miss ' + miss,
    uOutSub: (think, plain) => think ? ('Thinking ' + think + ' · Reply ' + plain) : 'Generated output tokens',
    uAvgSub: (avg, active, total) => 'Active avg ' + avg + ' · ' + active + '/' + total + ' days',
    uPeakDay: (label, val) => 'Peak ' + label + ' · ' + val,
    uPeakHour: (label, val) => 'Peak hour ' + label + ' · ' + val,
    uNoDataSub: 'No usage in selected window',
    hmTitle: '365-Day AI Activity',
    hmHint: 'Click any square to inspect hourly & per-model usage for that day',
    hmAllTime: v => 'All-Time ' + v,
    hmAnnual: (y, v, d) => y + ' YTD ' + v + ' (' + d + 'd)',
    hmYearTotal: v => '365D ' + v, hmActive: n => n + ' active days',
    hmStreak: n => n + 'd streak', hmBestStreak: n => 'Best ' + n + 'd',
    hmLess: 'Less', hmMore: 'More',
    hmMonths: 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' '),
    hmWeekRows: ['', 'Mon', '', 'Wed', '', 'Fri', ''],
    trendDayTitle: d => d + ' Hourly Usage',
    trendYearTitle: y => y + ' Monthly Usage Trend',
    trendAllTitle: s => (s ? s.slice(0, 7) + ' – Present Monthly Trend' : 'All-Time Monthly Trend'),
    trendTitles: {today: "Today's Hourly Usage", '7d': 'Last 7 Days Trend', '30d': 'Last 30 Days Trend', year: 'This Year Monthly Trend', '365d': 'Last 365 Days Monthly Trend', all: 'All-Time Monthly Trend'},
    modelsTitle: 'Usage by Model',
    modelsCols: {model: 'Model', calls: 'Calls', input: 'Input', cache: 'Cached', output: 'Output', total: 'Total / Share'},
    thinkTag: v => 'think ' + v,
    sourcesTitle: 'Usage by Client',
    dailyListTitle: 'Daily Ledger',
    emptyUsage: 'No AI token usage recorded yet. Click “Sync” after using Codex, Antigravity, Claude Code, DSH, or Magpie.',
    tipInputOut: (inp, cache, out) => 'In ' + inp + ' (cache ' + cache + ') · Out ' + out,
    clearDay: d => '📅 ' + d + '  ×',
    wbSection: 'AI Workbench', dispatch: 'Multi Dispatch', dispatchSub: 'Send one task to multiple official tools safely in parallel',
    toolAntigravity: 'Antigravity', toolClaude: 'Claude Code',
    wbRefresh: '↻ Refresh', wbResync: 'Re-align', wbOpenAx: 'Open Accessibility Settings', wbReqAx: 'Request Accessibility',
    wbDockNativeOnly: 'Window docking runs inside NOESIS.app; status monitoring and CLI multi-dispatch also work in the browser.',
    wbDockNeedsAx: 'Grant NOESIS macOS Accessibility permission to align official desktop apps beside the sidebar (OS layout only, zero account/network touch).',
    wbDockDocked: 'Docked to the right pane; moving or resizing NOESIS keeps it aligned automatically.',
    wbDockLaunching: 'Launching app and waiting for its window…',
    wbDockNotInstalled: 'Desktop app not found locally; install the official app or use its official CLI.',
    wbDockWaiting: 'Waiting for the app window; you can open a window and click Re-align.',
    wbStateLabels: {idle: 'Idle', running: 'Running', waiting: 'Waiting', done: 'Done', error: 'Error', stopped: 'Stopped', dispatched_gui: 'Pasted to GUI'},
    wbPromptPlaceholder: 'Write one task to dispatch to multiple AI tools in parallel…',
    wbPickDir: 'Choose folder', wbDirPlaceholder: 'Target working directory (absolute path)',
    wbWorktree: 'Git Worktree isolation (prevent file conflicts)', wbReadOnly: 'Read-only mode (analyze only)',
    wbAutoSubmit: 'Auto-press Enter after GUI paste', wbSend: '⚡ Dispatch', wbSending: 'Dispatching…',
    wbHistory: 'Dispatch History', wbNoRuns: 'No multi-dispatch runs yet.',
    wbChannelAuto: 'Auto', wbChannelCli: 'Official CLI', wbChannelGui: 'GUI Paste',
    wbWinner: 'Pick winner', wbWinnerOn: '✓ Winner', wbStop: 'Stop', wbViewDiff: 'View Diff',
    wbCleanWt: 'Clean Worktrees', wbWtCleaned: 'Worktrees cleaned', wbNoDiff: 'No file changes in this worktree yet.',
    wbGuiReady: n => 'Prepared paste handoff for ' + n + ' desktop app(s)',
    wbGuiBrowserCopy: 'Browser mode: copied task text to clipboard for manual paste.',
    wbDoneTitle: name => name + ' finished',
    wbDoneBody: 'Switch to its workbench tab in NOESIS to inspect the result.',
    wbNotifyLabel: 'Desktop completion alerts', wbNotifyHint: 'Notify locally when a background tool finishes while you work elsewhere.',
    wbSoundLabel: 'Completion sound', wbSoundHint: 'Play a subtle chime when a background task completes.',
    wbAutoSubLabel: 'Auto-submit GUI paste', wbAutoSubHint: 'When off, NOESIS only pastes into the input box so you can review before hitting Enter.',
    wbAxLabel: 'macOS Accessibility', wbAxOk: 'Granted · desktop docking enabled', wbAxMissing: 'Not granted · open System Settings to enable',
    wbHooksTitle: 'Official Hook Snippets (Optional, instant status)',
    wbHooksHint: 'NOESIS already reads local session logs automatically; adding official hooks enables instant running/waiting/done updates.',
    wbCopy: 'Copy', wbCopied: 'Copied',
    wbOn: 'On', wbOff: 'Off',
  },
};
let prefs = {lang: 'zh', view: 'todo', folded: ['done'], expanded: [], widths: {}, usage_period: '30d',
  workbench_notify: true, workbench_sound: false, workbench_auto_submit: false};
const T = () => TEXT[prefs.lang] || TEXT.zh;
const TAG_ICON = {urgent_important: '🔥', important: '🚀', urgent: '⚡', neither: '🍃'};
const ORDER = ['todo', 'doing', 'done'];
// One stroke style for every column type: text, single select, folder, duration, date, parent.
const ICONS = {
  text: '<path d="M3 4h10M3 8h10M3 12h6"/>',
  select: '<circle cx="8" cy="8" r="5.5"/><path d="M5.8 7.2L8 9.4l2.2-2.2"/>',
  folder: '<path d="M2.5 4.5a1 1 0 0 1 1-1h2.8l1.5 1.5h4.7a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1z"/>',
  timer: '<circle cx="8" cy="9" r="5"/><path d="M8 6.5V9l1.6 1.2M6.5 2h3"/>',
  date: '<rect x="2.5" y="3.5" width="11" height="10" rx="1.5"/><path d="M2.5 6.5h11M5.5 2v2.5M10.5 2v2.5"/>',
  parent: '<path d="M13 12H8.5A3.5 3.5 0 0 1 5 8.5V3.5M2.5 6L5 3.5 7.5 6"/>',
};
const COLS = [['tag', 'select'], ['status', 'select'], ['cat', 'select'], ['note', 'text'], ['folder', 'folder'],
  ['dur', 'timer'], ['upd', 'date'], ['crt', 'date'], ['parent', 'parent']];
// Default widths match the stylesheet minimums; a dragged column becomes fixed and the grid grows with it.
const BASE_WIDTH = {title: 300, tag: 116, status: 82, cat: 100, note: 120, folder: 140, dur: 146, upd: 100, crt: 100};
const MIN_WIDTH = 60, MAX_WIDTH = 1200;
function applyWidths() {
  const widths = prefs.widths || {};
  const total = Object.entries(BASE_WIDTH).reduce((sum, [key, base]) => sum + (widths[key] || base), 0)
    + (widths.parent || 0);
  document.getElementById('colw').textContent = Object.entries(widths)
    .map(([key, px]) => `.c-${key} { flex: 0 0 ${px}px; min-width: 0; }`).join('\n')
    + `\n.grid { min-width: ${Math.max(1150, total)}px; }`;
}
function grip(key, cell) {
  const handle = el('div', 'grip');
  handle.title = T().resize;
  handle.onmousedown = event => {
    event.preventDefault(); event.stopPropagation();
    const start = event.clientX, from = cell.getBoundingClientRect().width;
    let moved = false;
    handle.classList.add('on'); document.body.classList.add('resizing');
    const move = e => {
      const px = Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, from + e.clientX - start)));
      prefs.widths = {...prefs.widths, [key]: px}; moved = true; applyWidths();
    };
    const up = () => {
      document.removeEventListener('mousemove', move); document.removeEventListener('mouseup', up);
      handle.classList.remove('on'); document.body.classList.remove('resizing');
      if (moved) savePrefs({widths: prefs.widths});  // A bare click (or half of a double-click) saves nothing.
    };
    document.addEventListener('mousemove', move); document.addEventListener('mouseup', up);
  };
  handle.ondblclick = event => {
    event.stopPropagation();
    const widths = {...prefs.widths}; delete widths[key];
    savePrefs({widths}); applyWidths();
  };
  cell.append(handle);
}
function icon(name) {
  const node = el('span', 'icon');
  node.innerHTML = '<svg viewBox="0 0 16 16">' + ICONS[name] + '</svg>';  // Static markup only.
  return node;
}
let state = {todos: [], folders: {}, now: null};
const selected = new Set();
let expanded = new Set();
let folded = new Set();

async function api(method, path, body) {
  const response = await fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-Noesis-Token': TOKEN},
    body: body === undefined ? undefined : JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  // Server validation messages are Chinese; English mode shows a generic message instead.
  if (!response.ok) throw new Error(prefs.lang === 'zh' && data.error ? data.error : T().failed);
  return data;
}
function savePrefs(changes) {
  Object.assign(prefs, changes);
  api('PUT', '/api/prefs', changes).catch(error => toast(error.message));
}
function saveExpanded() { savePrefs({expanded: [...expanded]}); }
function saveFolded() { savePrefs({folded: [...folded]}); }
function toast(text) {
  const node = el('div', 'toast', text); document.body.append(node); setTimeout(() => node.remove(), 2600);
}
async function act(method, path, body) {
  try { const result = await api(method, path, body); await load(); return result; }
  catch (error) { toast(error.message); return null; }
}
async function load() {
  try { state = await api('GET', '/api/todos'); render(); } catch (error) { toast(error.message); }
}
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function shortDate(iso) {
  if (!iso) return '';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return (state.now && state.now.startsWith(y) ? '' : y + '/') + m + '/' + d;
}
function shortTime(iso) {
  return iso && iso.length >= 16 ? iso.slice(11, 16) : shortDate(iso);
}
function isDoneToday(item) {
  const today = (state.now || '').slice(0, 10);
  return Boolean(today && item.status === 'done' && (item.done_at || '').slice(0, 10) === today);
}
function hasDoneTodayAncestor(item, byId) {
  for (let parent = byId.get(item.parent); parent; parent = byId.get(parent.parent)) {
    if (isDoneToday(parent)) return true;
  }
  return false;
}
function duration(item) {
  const end = item.status === 'done' && item.done_at ? item.done_at : state.now;
  const days = Math.max(0, (new Date(end) - new Date(item.created_at)) / 86400000);
  const value = Math.floor(days * 10) / 10;
  return T().duration(item.status === 'done', Number.isInteger(value) ? value : Number(value.toFixed(1)));
}
function children(id) { return state.todos.filter(item => item.parent === id); }
function descendants(id) { return children(id).reduce((n, child) => n + 1 + descendants(child.id), 0); }
function matches(item, query) {
  if (!query) return true;
  const hay = [item.title, item.category, item.note, ...item.folders].join('\n').toLowerCase();
  return hay.includes(query) || children(item.id).some(child => matches(child, query));
}
function applyText() {
  document.documentElement.lang = prefs.lang === 'en' ? 'en' : 'zh-CN';
  document.querySelectorAll('[data-t]').forEach(node => { node.textContent = T()[node.dataset.t]; });
  document.querySelectorAll('[data-t-placeholder]').forEach(node => { node.placeholder = T()[node.dataset.tPlaceholder]; });
  document.querySelectorAll('#lang button').forEach(node => node.classList.toggle('on', node.dataset.lang === prefs.lang));
  if (BRIDGE) BRIDGE.postMessage({action: 'language', lang: prefs.lang});  // Native menus follow the page.
}
// The window drags by the header strip up to its first control, so search and buttons stay clickable.
function reportDragArea() {
  if (!BRIDGE) return;
  const top = document.querySelector('.view:not([hidden]) .top');
  if (!top) return;
  const controls = [...top.querySelectorAll('input, button')].filter(node => node.offsetWidth);
  const end = controls.length ? Math.min(...controls.map(node => node.getBoundingClientRect().left)) - 8 : innerWidth;
  BRIDGE.postMessage({action: 'dragArea', width: Math.max(0, Math.round(end)), height: Math.round(top.getBoundingClientRect().bottom)});
}

function headRow() {
  const row = el('div', 'row head');
  const first = el('div', 'cell frozen c-title');
  const idx = el('span', 'idx');
  const all = el('input'); all.type = 'checkbox';
  all.checked = state.todos.length > 0 && selected.size === state.todos.length;
  all.onchange = () => { selected.clear(); if (all.checked) state.todos.forEach(t => selected.add(t.id)); render(); };
  idx.append(all);
  first.append(el('span', 'drag'), idx, icon('text'), el('span', 'clip', T().cols.title));
  grip('title', first);
  row.append(first);
  for (const [key, kind] of COLS) {
    const cell = el('div', 'cell c-' + key); cell.append(icon(kind), el('span', 'clip', T().cols[key])); row.append(cell);
    grip(key, cell);
  }
  return row;
}

function dataRow(item, depth, number, options = {}) {
  const inToday = Boolean(options.today && isDoneToday(item));
  const row = el('div', 'row data' + (selected.has(item.id) ? ' selected' : ''));
  row.dataset.id = item.id;
  row.dataset.depth = String(depth);
  row.dataset.group = options.group || item.status;
  const first = el('div', 'cell frozen c-title editable');
  const handle = el('span', 'drag');
  handle.title = T().dragHandle;
  handle.onclick = event => event.stopPropagation();
  handle.innerHTML = '<svg viewBox="0 0 12 12"><circle cx="4" cy="2.5" r="1"/><circle cx="8" cy="2.5" r="1"/><circle cx="4" cy="6" r="1"/><circle cx="8" cy="6" r="1"/><circle cx="4" cy="9.5" r="1"/><circle cx="8" cy="9.5" r="1"/></svg>';
  const idx = el('span', 'idx');
  const box = el('input'); box.type = 'checkbox'; box.checked = selected.has(item.id);
  box.onclick = event => event.stopPropagation();
  box.onchange = () => { box.checked ? selected.add(item.id) : selected.delete(item.id); render(); };
  idx.append(el('span', 'num', String(number)), box);
  first.append(handle, idx);
  const indent = el('span'); indent.style.width = (depth * 20) + 'px'; indent.style.flex = 'none'; first.append(indent);
  const caret = el('span', 'caret');
  const kids = children(item.id);
  if (kids.length) {
    const toggle = el('button', '', expanded.has(item.id) ? '▼' : '▶');
    toggle.onclick = event => { event.stopPropagation(); expanded.has(item.id) ? expanded.delete(item.id) : expanded.add(item.id);
      saveExpanded(); render(); };
    caret.append(toggle);
  }
  first.append(caret);
  const parent = state.todos.find(other => other.id === item.parent);
  if (inToday) first.append(el('span', 'done-mark', '✓'));
  if (options.today && depth === 0 && parent) {
    const ref = el('span', 'parent-ref', (parent.title || T().untitled) + ' /');
    ref.title = parent.title || T().untitled;
    first.append(ref);
  }
  first.append(el('span', 'title' + (item.title ? '' : ' empty'), item.title || T().untitled));
  const tools = el('span', 'rowtools');
  const sub = el('button', 'tool', T().subtask);
  sub.onclick = async event => { event.stopPropagation(); expanded.add(item.id); saveExpanded();
    const made = await act('POST', '/api/todos', {parent: item.id, status: item.status === 'done' ? 'todo' : item.status});
    if (made) editTextById(made.id, 'title'); };
  const del = el('button', 'tool', T().delete);
  del.onclick = event => { event.stopPropagation(); remove([item.id]); };
  tools.append(sub, del);
  first.append(tools);
  if (kids.length) first.append(el('span', 'subcount', '↳ ' + descendants(item.id)));
  first.onmousedown = event => startDrag(event, item, row);
  first.onclick = () => { if (!justDragged) editText(first, item, 'title', 200); };
  first.dataset.id = item.id; first.dataset.field = 'title';
  row.append(first);

  const tag = el('div', 'cell c-tag editable');
  if (item.tag) tag.append(el('span', 'pill tag-' + item.tag, TAG_ICON[item.tag] + ' ' + T().tags[item.tag]));
  tag.onclick = () => choose(tag, Object.keys(TAG_ICON).map(key => [key, TAG_ICON[key] + ' ' + T().tags[key], 'tag-' + key]),
    value => act('PATCH', '/api/todos/' + item.id, {tag: value}), true);
  const status = el('div', 'cell c-status editable');
  status.append(el('span', 'pill st-' + item.status, T().statuses[item.status]));
  status.onclick = () => choose(status, ORDER.map(key => [key, T().statuses[key], 'st-' + key]),
    value => act('PATCH', '/api/todos/' + item.id, {status: value}), false);
  const cat = el('div', 'cell c-cat editable');
  if (item.category) cat.append(el('span', 'pill st-todo', item.category));
  cat.onclick = () => editText(cat, item, 'category', 40);
  const note = el('div', 'cell c-note editable'); note.append(el('span', 'clip', item.note.replaceAll('\n', ' ')));
  note.title = item.note;
  note.onclick = () => editText(note, item, 'note', 2000, true);
  row.append(tag, status, cat, note, folderCell(item));
  const doneTime = inToday ? shortTime(item.done_at) : '';
  const updCell = el('div', 'cell c-upd', doneTime || shortDate(item.updated_at));
  if (doneTime) updCell.title = T().doneAt(doneTime);
  row.append(el('div', 'cell c-dur', duration(item)), updCell,
    el('div', 'cell c-crt', shortDate(item.created_at)));
  const pc = el('div', 'cell c-parent'); if (parent) pc.append(el('span', 'clip', parent.title || T().untitled));
  row.append(pc);
  return row;
}

function folderCell(item) {
  const cell = el('div', 'cell c-folder');
  const list = el('span', 'folders');
  item.folders.forEach((path, index) => {
    const info = state.folders[path] || {};
    const chip = el('button', 'chip' + (info.exists === false ? ' missing' : ''));
    chip.append(el('span', '', '📁'), el('span', 'clip', path.split('/').filter(Boolean).pop() || '/'));
    chip.title = [path, info.exists === false ? T().folderGone : '', info.project ? T().project + info.project : '',
      info.last_activity ? T().lastActivity + info.last_activity.slice(0, 16).replace('T', ' ') : '', T().openFinder]
      .filter(Boolean).join('\n');
    const x = el('span', 'x', '×'); x.title = T().unlink;
    x.onclick = event => { event.stopPropagation();
      act('PATCH', '/api/todos/' + item.id, {folders: item.folders.filter((_, i) => i !== index)}); };
    chip.append(x);
    chip.onclick = () => act('POST', '/api/open-folder', {id: item.id, index});
    list.append(chip);
  });
  const add = el('button', 'add-folder', '＋'); add.title = T().link;
  add.onclick = async () => {
    const picked = await pickFolder();
    if (picked && picked.status === 'picked') act('PATCH', '/api/todos/' + item.id, {folders: [...item.folders, picked.path]});
  };
  cell.append(list, add);
  return cell;
}

function render() {
  const grid = document.getElementById('grid');
  const query = document.getElementById('search').value.trim().toLowerCase();
  for (const id of [...selected]) if (!state.todos.some(t => t.id === id)) selected.delete(id);
  const bulk = document.getElementById('bulk');
  bulk.hidden = selected.size === 0; bulk.textContent = T().bulk(selected.size);
  grid.replaceChildren(headRow());
  const byId = new Map(state.todos.map(item => [item.id, item]));
  const roots = state.todos.filter(item => !item.parent || !byId.has(item.parent));
  const todayAll = state.todos.filter(isDoneToday);
  const todayCount = todayAll.length;
  const todayPill = document.getElementById('today-pill');
  todayPill.textContent = T().todayPill(todayCount);
  todayPill.classList.toggle('has-done', todayCount > 0);
  todayPill.title = todayCount > 0 ? T().jumpToday : '';
  todayPill.disabled = todayCount === 0;
  reportDragArea();
  const renderGroup = ({key, pillClass, label, count, items, addStatus, today, id}) => {
    const group = el('div', 'group' + (folded.has(key) ? ' collapsed' : ''));
    group.dataset.group = key;
    if (id) group.id = id;
    const head = el('div', 'ghead');
    head.dataset.group = key;
    const left = el('div', 'cell frozen c-title');
    left.append(el('button', 'fold', folded.has(key) ? '▶' : '▼'), el('span', 'pill ' + pillClass, label),
      el('span', 'count', T().records(count)));
    left.onclick = () => { if (justDragged) return; folded.has(key) ? folded.delete(key) : folded.add(key); saveFolded(); render(); };
    head.append(left, el('div', 'cell rest'));
    const rows = el('div', 'rows');
    let number = 0;
    const walk = (item, depth) => {
      rows.append(dataRow(item, depth, ++number, {today, group: key}));
      if (expanded.has(item.id)) children(item.id).filter(c => matches(c, query)).forEach(child => walk(child, depth + 1));
    };
    items.forEach(item => walk(item, 0));
    if (addStatus) {
      const addRow = el('div', 'row addrow');
      addRow.dataset.group = addStatus;
      const plus = el('div', 'cell frozen c-title', '＋'); plus.title = T().newIn(T().statuses[addStatus]);
      plus.onclick = () => { if (!justDragged) createIn(addStatus); };
      addRow.append(plus, el('div', 'cell rest'));
      rows.append(addRow);
    }
    group.append(head, rows);
    return group;
  };
  for (const key of ['todo', 'doing']) {
    const top = roots.filter(item => item.status === key && matches(item, query));
    const count = top.reduce((sum, item) => sum + 1 + descendants(item.id), 0);
    grid.append(renderGroup({key, pillClass: 'st-' + key, label: T().statuses[key], count, items: top, addStatus: key}));
  }
  if (todayCount > 0) {
    const todayTop = todayAll
      .filter(item => !hasDoneTodayAncestor(item, byId) && matches(item, query))
      .sort((left, right) => (right.done_at || '').localeCompare(left.done_at || ''));
    const countDoneToday = item => (isDoneToday(item) ? 1 : 0)
      + children(item.id).reduce((sum, child) => sum + countDoneToday(child), 0);
    const count = todayTop.reduce((sum, item) => sum + countDoneToday(item), 0);
    grid.append(renderGroup({key: 'done_today', id: 'group-done-today', pillClass: 'st-done-today',
      label: T().doneToday, count, items: todayTop, addStatus: null, today: true}));
  }
  const earlier = roots.filter(item => item.status === 'done' && !isDoneToday(item) && matches(item, query));
  const earlierCount = earlier.reduce((sum, item) => sum + 1 + descendants(item.id), 0);
  grid.append(renderGroup({key: 'done', pillClass: 'st-done',
    label: todayCount > 0 ? T().doneEarlier : T().statuses.done, count: earlierCount, items: earlier, addStatus: 'done'}));
  document.getElementById('todo-count').textContent = state.todos.filter(t => t.status !== 'done').length || '';
  if (!state.todos.length) grid.append(el('div', 'empty-board', T().emptyTodo));
}

let justDragged = false;
function subtreeIds(rootId) {
  const found = new Set([rootId]);
  const stack = [rootId];
  while (stack.length) {
    const current = stack.pop();
    for (const child of children(current)) {
      if (!found.has(child.id)) { found.add(child.id); stack.push(child.id); }
    }
  }
  return found;
}
function groupLabel(groupKey) {
  if (groupKey === 'done_today') return T().doneToday;
  if (groupKey === 'done' && state.todos.some(isDoneToday)) return T().doneEarlier;
  return T().statuses[groupKey] || groupKey;
}
function baseLeftOf(row, depth) {
  const caret = row.querySelector('.caret');
  if (caret) return caret.getBoundingClientRect().left - depth * 20;
  return row.querySelector('.c-title').getBoundingClientRect().left + 68;
}
function ancestorAt(item, steps, byId) {
  let node = item;
  for (let step = 0; step < steps && node; step++) node = byId.get(node.parent);
  return node || null;
}
function lastRowOfSubtree(anchorId, groupKey) {
  const rows = [...document.querySelectorAll(`.group[data-group="${groupKey}"] .data`)];
  const start = rows.findIndex(node => node.dataset.id === anchorId);
  if (start < 0) return null;
  const baseDepth = Number(rows[start].dataset.depth);
  let last = rows[start];
  for (let index = start + 1; index < rows.length; index++) {
    if (Number(rows[index].dataset.depth) <= baseDepth) break;
    last = rows[index];
  }
  return last;
}
function sameOrder(dragId, plan) {
  const item = state.todos.find(todo => todo.id === dragId);
  if (!item) return true;
  const nextParent = plan.parent ?? null;
  if ((item.parent || null) !== nextParent) return false;
  if (plan.status && item.status !== plan.status) return false;
  const list = state.todos.filter(todo => todo.id !== dragId);
  let pos = list.length;
  if (plan.before) pos = list.findIndex(todo => todo.id === plan.before);
  else if (plan.after) pos = list.findIndex(todo => todo.id === plan.after) + 1;
  else if (plan.position === 'start') pos = 0;
  if (pos < 0) return false;
  list.splice(pos, 0, item);
  const pick = arr => nextParent
    ? arr.filter(todo => todo.parent === nextParent).map(todo => todo.id)
    : arr.filter(todo => !todo.parent && todo.status === item.status
      && (item.status !== 'done' || isDoneToday(todo) === isDoneToday(item))).map(todo => todo.id);
  const beforeIds = pick(state.todos), afterIds = pick(list);
  return beforeIds.length === afterIds.length && beforeIds.every((id, index) => id === afterIds[index]);
}
function lineLabel(ctx, groupKey, parent, depth) {
  const outdent = Boolean(ctx.item.parent) && (!parent || depth < ctx.sourceDepth);
  if (!parent && ctx.item.parent) {
    return {outdent: true, label: groupKey === ctx.sourceGroup ? T().dragOutTop : T().dragOutToGroup(groupLabel(groupKey))};
  }
  if (outdent) return {outdent: true, label: T().dragOutUp};
  if (!parent && groupKey !== ctx.sourceGroup) return {outdent: false, label: T().dragToGroup(groupLabel(groupKey))};
  return {outdent: false, label: T().dragReorder};
}
function groupPlan(ctx, groupKey, headEl) {
  if (groupKey === 'done_today' && ctx.item.status === 'done' && !(ctx.item.parent && isDoneToday(ctx.item))) return null;
  const label = groupLabel(groupKey);
  return {kind: 'group', groupKey, parent: null, status: groupKey === 'done_today' ? 'done' : groupKey, position: 'start',
    targetEl: headEl, outdent: Boolean(ctx.item.parent),
    label: ctx.item.parent ? T().dragOutToGroup(label) : T().dragToGroup(label)};
}
function resolveDrop(clientX, clientY, ctx) {
  const wrap = document.getElementById('wrap');
  const wrapRect = wrap.getBoundingClientRect();
  if (clientY < wrapRect.top + 36 || clientY > wrapRect.bottom + 24
      || clientX < wrapRect.left - 180 || clientX > wrapRect.right + 40) return null;
  const nodes = [...document.querySelectorAll('#grid .ghead, #grid .data, #grid .addrow')];
  let hit = null, hitRect = null, bestGap = 16;
  for (const node of nodes) {
    const rect = node.getBoundingClientRect();
    if (rect.height === 0) continue;
    if (clientY >= rect.top && clientY <= rect.bottom) { hit = node; hitRect = rect; break; }
    const gap = Math.min(Math.abs(clientY - rect.top), Math.abs(clientY - rect.bottom));
    if (gap < bestGap) { bestGap = gap; hit = node; hitRect = rect; }
  }
  if (!hit) return null;
  let plan = null;
  if (hit.classList.contains('ghead')) {
    plan = groupPlan(ctx, hit.dataset.group, hit);
  } else if (hit.classList.contains('addrow')) {
    const groupKey = hit.dataset.group;
    const outdent = Boolean(ctx.item.parent);
    const label = outdent
      ? (groupKey === ctx.sourceGroup ? T().dragOutTop : T().dragOutToGroup(groupLabel(groupKey)))
      : T().dragToGroup(groupLabel(groupKey));
    plan = {kind: 'line', groupKey, parent: null, status: groupKey, position: 'end',
      anchorEl: hit, edge: 'top', depth: 0, outdent, label, highlightAdd: hit};
  } else {
    const groupKey = hit.dataset.group;
    const targetId = hit.dataset.id;
    const targetDepth = Number(hit.dataset.depth);
    const targetItem = ctx.byId.get(targetId);
    if (!targetItem) return null;
    if (groupKey === 'done_today') {
      plan = groupPlan(ctx, groupKey, hit.closest('.group')?.querySelector('.ghead'));
    } else if (ctx.blocked.has(targetId)) {
      if (ctx.item.parent && ctx.sourceGroup !== 'done_today' && ctx.sourceDepth > 0) {
        const depth0Left = baseLeftOf(hit, targetDepth);
        if (ctx.startX - clientX >= 28 || clientX <= depth0Left + (ctx.sourceDepth - 1) * 20 + 6) {
          const want = Math.max(0, Math.min(ctx.sourceDepth - 1, Math.floor((clientX - depth0Left + 6) / 20)));
          const anchor = ancestorAt(ctx.item, ctx.sourceDepth - want, ctx.byId);
          const tail = anchor && lastRowOfSubtree(anchor.id, ctx.sourceGroup);
          if (anchor && tail) {
            const nextParent = anchor.parent || null;
            plan = {kind: 'line', groupKey: ctx.sourceGroup, parent: nextParent,
              status: nextParent ? undefined : ctx.sourceGroup, after: anchor.id, anchorEl: tail,
              edge: 'bottom', depth: want, outdent: true, label: want === 0 ? T().dragOutTop : T().dragOutUp};
          }
        }
      }
    } else {
      const ratio = (clientY - hitRect.top) / Math.max(1, hitRect.height);
      if (ratio < 0.28) {
        const parent = targetItem.parent || null;
        const meta = lineLabel(ctx, groupKey, parent, targetDepth);
        plan = {kind: 'line', groupKey, parent, status: parent ? undefined : groupKey, before: targetId,
          anchorEl: hit, edge: 'top', depth: targetDepth, ...meta};
      } else if (ratio <= 0.72) {
        plan = {kind: 'inside', groupKey, parent: targetId, position: 'end', targetEl: hit,
          outdent: false, label: T().dragInto(targetItem.title || T().untitled)};
      } else {
        const nextRow = hit.nextElementSibling;
        const nextIsData = Boolean(nextRow && nextRow.classList.contains('data'));
        const nextDepth = nextIsData ? Number(nextRow.dataset.depth) : 0;
        if (nextIsData && nextDepth > targetDepth) {
          plan = {kind: 'line', groupKey, parent: targetId, before: nextRow.dataset.id,
            anchorEl: hit, edge: 'bottom', depth: targetDepth + 1,
            outdent: false, label: T().dragInto(targetItem.title || T().untitled)};
        } else {
          const depth0Left = baseLeftOf(hit, targetDepth);
          const rawDepth = Math.floor((clientX - depth0Left + 6) / 20);
          const want = Math.max(nextDepth, Math.min(targetDepth, rawDepth));
          const anchor = want < targetDepth ? ancestorAt(targetItem, targetDepth - want, ctx.byId) : targetItem;
          if (anchor) {
            const parent = anchor.parent || null;
            const meta = lineLabel(ctx, groupKey, parent, want);
            plan = {kind: 'line', groupKey, parent, status: parent ? undefined : groupKey, after: anchor.id,
              anchorEl: hit, edge: 'bottom', depth: want, ...meta};
          }
        }
      }
    }
  }
  return plan && !sameOrder(ctx.id, plan) ? plan : null;
}
function startDrag(event, item, row) {
  if (event.button !== 0 || event.target.closest('button, input, textarea, a')) return;
  const onHandle = Boolean(event.target.closest('.drag'));
  if (onHandle) event.preventDefault();
  const threshold = onHandle ? 3 : 6;
  const startX = event.clientX, startY = event.clientY;
  let active = false, currentPlan = null, lastX = startX, lastY = startY, raf = 0;
  let ghost = null, hint = null, line = null, ctx = null;
  const clearMarks = () => {
    document.querySelectorAll('.drop-inside, .drop-group, .drop-out').forEach(node =>
      node.classList.remove('drop-inside', 'drop-group', 'drop-out'));
    if (line) line.hidden = true;
  };
  const showPlan = plan => {
    clearMarks();
    if (!plan) { hint.textContent = ''; hint.hidden = true; return; }
    hint.textContent = plan.label; hint.hidden = false; hint.classList.toggle('out', Boolean(plan.outdent));
    if (plan.kind === 'inside' && plan.targetEl) {
      plan.targetEl.classList.add('drop-inside');
    } else if (plan.kind === 'group' && plan.targetEl) {
      plan.targetEl.classList.add('drop-group');
    } else if (plan.kind === 'line' && plan.anchorEl) {
      if (plan.highlightAdd) plan.highlightAdd.classList.add('drop-out');
      const wrapRect = document.getElementById('wrap').getBoundingClientRect();
      const rect = plan.anchorEl.getBoundingClientRect();
      const anchorDepth = plan.anchorEl.classList.contains('data') ? Number(plan.anchorEl.dataset.depth) : 0;
      const base = plan.anchorEl.classList.contains('data')
        ? baseLeftOf(plan.anchorEl, anchorDepth)
        : plan.anchorEl.querySelector('.c-title').getBoundingClientRect().left + 12;
      const left = Math.max(wrapRect.left + 8, base + plan.depth * 20);
      const top = Math.max(wrapRect.top + 40, Math.min(wrapRect.bottom - 2, plan.edge === 'top' ? rect.top : rect.bottom));
      line.style.left = left + 'px';
      line.style.top = (top - 1) + 'px';
      line.style.width = Math.max(60, wrapRect.right - left - 12) + 'px';
      line.hidden = false;
    }
  };
  const update = () => {
    ghost.style.left = Math.min(innerWidth - 180, Math.max(8, lastX + 14)) + 'px';
    ghost.style.top = Math.min(innerHeight - 44, Math.max(8, lastY + 14)) + 'px';
    currentPlan = resolveDrop(lastX, lastY, ctx);
    showPlan(currentPlan);
  };
  const tickScroll = () => {
    raf = 0;
    if (!active) return;
    const wrap = document.getElementById('wrap');
    const rect = wrap.getBoundingClientRect();
    let delta = 0;
    if (lastY < rect.top + 56) delta = -10;
    else if (lastY > rect.bottom - 44) delta = 10;
    if (delta) {
      const prev = wrap.scrollTop;
      wrap.scrollTop += delta;
      if (wrap.scrollTop !== prev) { update(); raf = requestAnimationFrame(tickScroll); }
    }
  };
  const cleanup = () => {
    document.removeEventListener('mousemove', onMove);
    document.removeEventListener('mouseup', onUp);
    document.removeEventListener('keydown', onKey);
    window.removeEventListener('blur', cleanup);
    if (raf) cancelAnimationFrame(raf);
    if (!active) return;
    clearMarks();
    document.body.classList.remove('dragging');
    document.querySelectorAll('.data.dragging').forEach(node => node.classList.remove('dragging'));
    ghost?.remove(); line?.remove();
    active = false;
    justDragged = true;
    setTimeout(() => { justDragged = false; }, 0);
  };
  const onKey = keyEvent => { if (keyEvent.key === 'Escape') cleanup(); };
  const onMove = moveEvent => {
    lastX = moveEvent.clientX; lastY = moveEvent.clientY;
    if (!active) {
      if (Math.hypot(lastX - startX, lastY - startY) < threshold) return;
      active = true;
      closeFloating();
      document.body.classList.add('dragging');
      ctx = {id: item.id, item, startX, startY, sourceGroup: row.dataset.group,
        sourceDepth: Number(row.dataset.depth), blocked: subtreeIds(item.id),
        byId: new Map(state.todos.map(todo => [todo.id, todo]))};
      document.querySelectorAll('.data').forEach(node => {
        if (ctx.blocked.has(node.dataset.id)) node.classList.add('dragging');
      });
      ghost = el('div', 'drag-ghost');
      ghost.append(el('span', 'g-title', item.title || T().untitled));
      const subTotal = ctx.blocked.size - 1;
      if (subTotal) ghost.append(el('span', 'g-sub', '+' + subTotal));
      hint = el('span', 'g-hint'); hint.hidden = true;
      ghost.append(hint);
      line = el('div', 'drop-line'); line.hidden = true;
      document.body.append(line, ghost);
    }
    update();
    if (!raf) raf = requestAnimationFrame(tickScroll);
  };
  const onUp = () => {
    const plan = active ? currentPlan : null;
    const saved = ctx;
    cleanup();
    if (plan && saved) commitDrop(saved, plan);
  };
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
  document.addEventListener('keydown', onKey);
  window.addEventListener('blur', cleanup);
}
async function commitDrop(ctx, plan) {
  const payload = {id: ctx.id, parent: plan.parent ?? null};
  if (plan.before) payload.before = plan.before;
  else if (plan.after) payload.after = plan.after;
  else if (plan.position) payload.position = plan.position;
  if (plan.status) payload.status = plan.status;
  if (plan.parent && !expanded.has(plan.parent)) { expanded.add(plan.parent); saveExpanded(); }
  const openGroup = plan.groupKey === 'done' && (ctx.item.status !== 'done' || isDoneToday(ctx.item)) ? 'done_today' : plan.groupKey;
  if (openGroup && folded.delete(openGroup)) saveFolded();
  await act('POST', '/api/move', payload);
}

function pickFolder() {
  // Inside the NOESIS app the native panel answers; a plain browser falls back to the server's chooser.
  const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.noesis;
  if (!bridge) return act('POST', '/api/pick-folder', {});
  return new Promise(resolve => { window.noesisPicked = resolve; bridge.postMessage({action: 'pickFolder'}); });
}
async function createIn(status) {
  const target = status === 'done' ? 'done_today' : status;
  if (folded.delete(target)) saveFolded();
  const made = await act('POST', '/api/todos', {status});
  if (made) editTextById(made.id, 'title');
}
function editTextById(id, field) {
  const cell = document.querySelector('[data-id="' + id + '"][data-field="' + field + '"]');
  const item = state.todos.find(t => t.id === id);
  if (cell && item) { cell.scrollIntoView({block: 'nearest'}); editText(cell, item, field, 200); }
}
function closeFloating() {
  document.querySelector('.editor')?.blur();  // Saves through the editor's blur handler.
  hideUsageTip();
  document.querySelectorAll('.editor, .menu, .u-tip').forEach(node => node.remove());
}
function editText(cell, item, field, limit, multiline) {
  closeFloating();
  const input = el(multiline ? 'textarea' : 'input', 'editor');
  input.value = item[field] || ''; input.maxLength = limit;
  if (field === 'category') {
    const list = el('datalist'); list.id = 'cats';
    [...new Set(state.todos.map(t => t.category).filter(Boolean))].forEach(c => { const o = el('option'); o.value = c; list.append(o); });
    document.body.append(list); input.setAttribute('list', 'cats');
  }
  const box = cell.getBoundingClientRect();
  // Keep the row number visible: the title editor starts right after the index column.
  const left = field === 'title' ? (cell.querySelector('.idx')?.getBoundingClientRect().right ?? box.left) : box.left;
  const width = Math.min(Math.max(box.right - left, multiline ? 360 : 160), innerWidth - 16);
  input.style.left = Math.min(left, innerWidth - width - 8) + 'px'; input.style.top = box.top + 'px';
  input.style.width = width + 'px'; input.style.minHeight = (multiline ? 120 : box.height) + 'px';
  document.body.append(input); input.focus(); input.select();
  let done = false;
  const finish = save => {
    if (done) return; done = true; input.remove(); document.getElementById('cats')?.remove();
    if (save && input.value.trim() !== (item[field] || '')) act('PATCH', '/api/todos/' + item.id, {[field]: input.value});
  };
  input.onblur = () => finish(true);
  // WebKit fires compositionend before the IME-confirming Enter keydown, so isComposing alone is not enough.
  let composing = false, composedAt = 0;
  input.addEventListener('compositionstart', () => { composing = true; });
  input.addEventListener('compositionend', () => { composing = false; composedAt = performance.now(); });
  input.onkeydown = event => {
    const ime = composing || event.isComposing || event.keyCode === 229 || performance.now() - composedAt < 100;
    if (event.key === 'Escape' && !ime) finish(false);
    if (event.key === 'Enter' && !ime && (!multiline || event.metaKey || event.ctrlKey)) { event.preventDefault(); finish(true); }
  };
}
function choose(cell, options, onPick, clearable) {
  closeFloating();
  const menu = el('div', 'menu');
  for (const [value, label, cls] of options) {
    const button = el('button'); button.append(el('span', 'pill ' + cls, label));
    button.onclick = () => { menu.remove(); onPick(value); }; menu.append(button);
  }
  if (clearable) { const clear = el('button', 'clear', T().clear); clear.onclick = () => { menu.remove(); onPick(null); }; menu.append(clear); }
  const box = cell.getBoundingClientRect();
  menu.style.left = box.left + 'px'; menu.style.top = (box.bottom + 4) + 'px';
  document.body.append(menu);
  const below = menu.getBoundingClientRect();
  if (below.bottom > innerHeight) menu.style.top = Math.max(8, box.top - below.height - 4) + 'px';
  if (below.right > innerWidth) menu.style.left = Math.max(8, innerWidth - below.width - 8) + 'px';
  setTimeout(() => document.addEventListener('mousedown', function away(event) {
    if (!menu.contains(event.target)) { menu.remove(); document.removeEventListener('mousedown', away); }
  }), 0);
}
async function remove(ids) {
  const total = ids.reduce((n, id) => n + 1 + descendants(id), 0);
  // Blank rows (no content, no subtasks) go without asking; anything holding data still confirms.
  const blank = item => item && !(item.title || '').trim() && !item.tag && !(item.category || '').trim()
    && !(item.note || '').trim() && !(item.folders || []).length && !children(item.id).length;
  const allBlank = ids.every(id => blank(state.todos.find(t => t.id === id)));
  if (!allBlank && !confirm(T().confirmDelete(total))) return;
  ids.forEach(id => selected.delete(id));
  await act('POST', '/api/delete', {ids});
}

let days = [];
let currentDay = null;
async function loadDays() {
  try { days = (await api('GET', '/api/daily')).days; } catch (error) { toast(error.message); return; }
  document.getElementById('daily-count').textContent = days.length || '';
  const list = document.getElementById('days');
  list.replaceChildren();
  let month = '';
  for (const value of days) {
    const [y, m, d] = value.split('-').map(Number);
    if (y * 100 + m !== month) { month = y * 100 + m; list.append(el('div', 'month', T().month(y, m))); }
    const button = el('button', 'day' + (value === currentDay ? ' active' : ''));
    button.append(el('span', '', T().dayLabel(m, d)), el('span', 'week', T().week[new Date(y, m - 1, d).getDay()]));
    button.onclick = () => { location.hash = 'daily/' + value; };
    list.append(button);
  }
}
async function openDay(value) {
  const doc = document.getElementById('doc');
  if (!value) { doc.replaceChildren(el('div', 'empty-board', T().emptyDaily)); return; }
  currentDay = value;
  try {
    const result = await api('GET', '/api/daily/' + value);
    // Server output is escaped Markdown that only keeps http(s) links.
    const article = el('article'); article.innerHTML = result.html;
    article.querySelectorAll('a[href^="http"]').forEach(a => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
    doc.replaceChildren(article); doc.scrollTop = 0;
  } catch (error) { doc.replaceChildren(el('div', 'empty-board', error.message)); }
  await loadDays();
}
const MODEL_COLORS = ['#3370ff', '#00b42a', '#ff7d00', '#722ed1', '#14c9c9', '#f53f3f', '#eb0aa4', '#0fc6c2'];
let goalData = null;
let goalTab = 'plan';
async function loadGoal() {
  try { goalData = await api('GET', '/api/goal'); } catch (error) { toast(error.message); return; }
  renderGoalBadge();
  if (!document.getElementById('view-goal').hidden) renderGoal();
}
function renderGoalBadge() {
  const left = goalData ? goalData.days_left : null;
  document.getElementById('goal-badge').textContent = left == null ? '' : left >= 0 ? T().goalBadge(left) : '!';
}
function goalTrack(ratio, done) {
  const track = el('div', 'g-track');
  const fill = el('div', 'g-fill' + (done ? ' done' : ''));
  fill.style.width = Math.round(ratio * 1000) / 10 + '%';
  track.append(fill);
  return track;
}
function goalStat(label, value, unit, sub, ratio, done) {
  const card = el('div', 'g-stat');
  const num = el('div', 'g-num', value);
  if (unit) num.append(el('small', '', unit));
  card.append(el('span', 'g-label', label), num);
  if (ratio != null) card.append(goalTrack(ratio, done));
  if (sub) card.append(el('span', 'g-label', sub));
  return card;
}
// goal.md is the user's own file; the server renders it escaped and maps each checkbox to its source line.
function renderGoal() {
  const root = document.getElementById('goal-doc');
  const goal = goalData;
  document.getElementById('goal-open').hidden = !(goal && goal.exists);
  const tabs = document.getElementById('goal-tab');
  tabs.hidden = !(goal && goal.exists);
  tabs.querySelector('[data-tab="history"]').textContent = T().goalHistory(goal && goal.history ? goal.history.length : 0);
  tabs.querySelectorAll('button').forEach(node => node.classList.toggle('on', node.dataset.tab === goalTab));
  reportDragArea();
  if (!goal) return;
  if (!goal.exists) {
    const create = el('button', 'btn primary', T().goalCreate);
    create.onclick = async () => {
      try { goalData = await api('POST', '/api/goal/create'); } catch (error) { toast(error.message); return; }
      renderGoalBadge(); renderGoal();
    };
    const box = el('div', 'empty-board');
    box.append(el('p', '', T().goalEmpty), create);
    root.replaceChildren(box);
    return;
  }
  if (goalTab === 'history') { renderGoalHistory(root, goal.history); return; }
  const hero = el('div', 'g-hero');
  if (goal.title) hero.append(el('h1', 'g-title', goal.title));
  if (goal.motto) hero.append(el('p', 'g-motto', goal.motto));
  if (goal.stage) {
    const stage = el('div', 'g-stage');
    stage.append(el('span', 'g-stage-label', T().goalStage), el('span', 'g-stage-name', goal.stage));
    if (goal.start) stage.append(el('span', 'g-stage-date', T().goalSince(goal.start)));
    hero.append(stage);
  }
  const stats = el('div', 'g-stats');
  const left = goal.days_left;
  if (left == null) stats.append(goalStat(T().goalDaysLeft, '—', '', T().goalNoDeadline));
  else if (left > 0) stats.append(goalStat(T().goalDaysLeft, String(left), T().goalDaysUnit, T().goalDeadline(goal.deadline)));
  else stats.append(goalStat(T().goalDaysLeft, left === 0 ? T().goalToday : T().goalOverdue(-left), '', T().goalDeadline(goal.deadline)));
  if (goal.elapsed != null) {
    stats.append(goalStat(T().goalElapsed, Math.round(goal.elapsed * 100) + '%', '', goal.start + ' → ' + goal.deadline, goal.elapsed));
  }
  stats.append(goalStat(T().goalChecks, goal.done + ' / ' + goal.total, '', '',
    goal.total ? goal.done / goal.total : 0, goal.total > 0 && goal.done === goal.total));
  hero.append(stats);
  if (goal.sections.length) {
    const sections = el('div', 'g-secs');
    for (const section of goal.sections) {
      const row = el('div', 'g-sec');
      row.append(el('span', 'g-sec-name', section.title), goalTrack(section.done / section.total, section.done === section.total),
        el('span', 'g-sec-n', section.done + '/' + section.total));
      sections.append(row);
    }
    hero.append(sections);
  }
  const article = el('article');
  article.innerHTML = goal.html;
  article.querySelectorAll('a[href^="http"]').forEach(a => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  article.querySelectorAll('.task-list-item-checkbox').forEach((box, index) => {
    const line = goal.tasks[index];
    if (line === undefined) return;
    box.disabled = false;
    box.onchange = async () => {
      try {
        goalData = await api('POST', '/api/goal/check', {line, done: box.checked, version: goal.version});
      } catch (error) { toast(error.message); await loadGoal(); return; }
      renderGoalBadge(); renderGoal();
    };
  });
  const scroll = root.scrollTop;
  root.replaceChildren(hero, article);
  root.scrollTop = scroll;
}
// Revisions come from goal-history.jsonl: every change to goal.md, from the page or any editor, newest first.
function renderGoalHistory(root, history) {
  const box = el('div', 'g-hist');
  if (!history.length) box.append(el('div', 'empty-board', T().goalNoHistory));
  let day = null;
  for (const entry of history) {
    if (entry.ts.slice(0, 10) !== day) {
      day = entry.ts.slice(0, 10);
      box.append(el('div', 'g-hist-day', day));
    }
    const row = el('div', 'g-rev');
    const list = el('div', 'g-rev-list');
    if (entry.source === 'first') list.append(el('span', 'g-chg-note', T().goalFirst));
    for (const change of entry.changes) list.append(el('span', 'g-chg-' + change.kind, T().goalKinds[change.kind] + change.text));
    if (entry.more) list.append(el('span', 'g-chg-note', T().goalMore(entry.more)));
    row.append(el('span', 'g-rev-time', entry.ts.slice(11, 16)),
      el('span', 'g-rev-src', T().goalSources[entry.source] || entry.source), list);
    box.append(row);
  }
  root.replaceChildren(box);
  root.scrollTop = 0;
}
const KIND_COLORS = {side: '#3370ff', work: '#8f959e', move: '#00b42a', rest: '#14b8a6', life: '#f0a020',
  commute: '#9b6bdf', sleep: '#8b8fd8', gap: '#c9cdd4'};
const ROUTINE_PX = 0.9;
let routineData = null;
let routineMode = 'day';
let routineDate = null;
let routineAnchor = null;
const rPad = n => String(n).padStart(2, '0');
const rIso = d => d.getFullYear() + '-' + rPad(d.getMonth() + 1) + '-' + rPad(d.getDate());
function rShift(iso, days) { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + days); return rIso(d); }
function rClock(minutes) { return rPad(Math.floor(minutes / 60) % 24) + ':' + rPad(minutes % 60); }
function rDur(minutes) { return T().rDur(Math.floor(minutes / 60), Math.round(minutes % 60)); }
function rWeekday(iso) { return T().week[new Date(iso + 'T12:00:00').getDay()]; }
function rMonthDay(iso) { return Number(iso.slice(5, 7)) + '/' + Number(iso.slice(8)); }
// A routine day runs from 04:00 to 28:00, so 01:30 is minute 1530 of the previous day.
function routineNow() {
  const start = routineData ? routineData.day_start : 240;
  const shifted = new Date(Date.now() - start * 60000);
  return {date: rIso(shifted), minutes: shifted.getHours() * 60 + shifted.getMinutes() + start};
}
function routineLocate(blocks, minutes) {
  for (let i = 0; i < blocks.length; i++) {
    if (minutes < blocks[i].start) return i ? {state: 'gap', from: blocks[i - 1].end, next: blocks[i]} : {state: 'before', next: blocks[i]};
    if (minutes < blocks[i].end) return {state: 'block', block: blocks[i], next: blocks[i + 1] || null};
  }
  return {state: 'after'};
}
function routineSpotKind(spot) { return spot.state === 'block' ? spot.block.kind : spot.state === 'gap' ? 'gap' : 'sleep'; }
async function loadRoutine() {
  try { routineData = await api('GET', '/api/routine' + (routineAnchor ? '?date=' + routineAnchor : '')); } catch (error) { toast(error.message); return; }
  renderRoutineBadge();
  if (!document.getElementById('view-routine').hidden) renderRoutine();
}
function renderRoutineBadge() {
  const badge = document.getElementById('routine-badge');
  const data = routineData;
  if (!data || !data.templates) { badge.textContent = ''; return; }
  badge.textContent = T().rKinds[routineSpotKind(routineLocate(data.templates[data.today_template].blocks, routineNow().minutes))];
}
function renderRoutine() {
  const root = document.getElementById('routine-inner');
  const data = routineData;
  const ready = !!(data && data.templates);
  document.getElementById('routine-open').hidden = !(data && data.exists);
  document.getElementById('routine-mode').hidden = !ready;
  document.getElementById('routine-weeknav').hidden = !ready;
  document.querySelectorAll('#routine-mode button').forEach(node => node.classList.toggle('on', node.dataset.mode === routineMode));
  if (ready) {
    const thisWeek = data.days.some(day => day.date === data.today);
    const label = document.getElementById('routine-this');
    label.textContent = thisWeek ? T().rThisWeek : rMonthDay(data.days[0].date) + ' – ' + rMonthDay(data.days[6].date);
    label.classList.toggle('primary', !thisWeek);
    document.getElementById('routine-prev').title = T().rPrevWeek;
    document.getElementById('routine-next').title = T().rNextWeek;
  }
  reportDragArea();
  if (!data) return;
  if (!data.exists) {
    const create = el('button', 'btn primary', T().rCreate);
    create.onclick = async () => {
      try { routineData = await api('POST', '/api/routine/create'); } catch (error) { toast(error.message); return; }
      renderRoutineBadge(); renderRoutine();
    };
    const box = el('div', 'empty-board');
    box.append(el('p', '', T().rEmpty), create);
    root.replaceChildren(box);
    return;
  }
  if (data.error) {
    const box = el('div', 'r-error');
    box.append(el('div', 'u-ptitle', T().rError), el('div', '', data.error));
    root.replaceChildren(box);
    return;
  }
  if (!data.days.some(day => day.date === routineDate)) routineDate = (data.days.find(day => day.date === data.today) || data.days[0]).date;
  root.replaceChildren(...(routineMode === 'week' ? routineWeek(data) : routineDay(data)));
}
function openRoutineDay(date) {
  routineDate = date;
  routineMode = 'day';
  renderRoutine();
  document.getElementById('routine-wrap').scrollTop = 0;
}
function routineCheckable(data, day) { return data.templates[day.template].blocks.filter(block => block.check).length; }
function routineDayHead(node, data, day) {
  const checkable = routineCheckable(data, day);
  node.classList.toggle('today', day.date === data.today);
  node.append(el('span', 'r-dw', rWeekday(day.date) + (day.date === data.today ? ' · ' + T().rToday : '')),
    el('span', 'r-dd', rMonthDay(day.date)),
    el('span', 'r-dn', data.templates[day.template].name + (checkable && day.date <= data.today ? ' · ' + day.checked.length + '/' + checkable : '')));
  node.onclick = () => openRoutineDay(day.date);
  return node;
}
function routineRow(kind, start, end, minutes, title) {
  const row = el('div', 'r-row' + (kind === 'gap' ? ' gap' : '') + (minutes >= end ? ' past' : minutes >= start ? ' now' : ''));
  row.style.setProperty('--k', KIND_COLORS[kind]);
  const time = el('div', 'r-time');
  time.append(el('b', '', rClock(start)), el('span', '', rClock(end)));
  const rail = el('div', 'r-rail');
  rail.append(el('span', 'r-dot'));
  const body = el('div', 'r-body');
  const meta = el('div', 'r-meta');
  meta.append(el('span', 'r-kind', T().rKinds[kind]), el('span', '', rDur(end - start)));
  body.append(el('div', 'r-title', title), meta);
  if (row.classList.contains('now')) {
    const prog = el('div', 'r-prog');
    prog.append(goalTrack((minutes - start) / (end - start)), el('div', 'r-prog-text', T().rLeft(rDur(end - minutes))));
    body.append(prog);
  }
  row.append(time, rail, body);
  return {row, body};
}
async function toggleRoutineCheck(day, title, box) {
  try {
    routineData = await api('POST', '/api/routine/check', {date: day.date, title, done: box.checked});
  } catch (error) { toast(error.message); await loadRoutine(); return; }
  renderRoutineBadge(); renderRoutine();
}
function routineDay(data) {
  const day = data.days.find(item => item.date === routineDate);
  const template = data.templates[day.template];
  const blocks = template.blocks;
  const isToday = day.date === data.today;
  const minutes = isToday ? routineNow().minutes : day.date < data.today ? Infinity : -Infinity;
  const strip = el('div', 'r-strip');
  for (const item of data.days) strip.append(routineDayHead(el('button', 'r-dbtn' + (item.date === routineDate ? ' on' : '')), data, item));

  const line = el('div', 'u-panel');
  blocks.forEach((block, index) => {
    if (index && block.start > blocks[index - 1].end) {
      line.append(routineRow('gap', blocks[index - 1].end, block.start, minutes, T().rFree).row);
    }
    const {row, body} = routineRow(block.kind, block.start, block.end, minutes, block.title);
    if (block.note) body.append(el('div', 'r-note', block.note));
    if (block.check) {
      const box = el('input', 'r-check');
      box.type = 'checkbox';
      box.checked = day.checked.includes(block.title);
      box.disabled = day.date > data.today;
      box.onchange = () => toggleRoutineCheck(day, block.title, box);
      row.append(box);
    }
    line.append(row);
  });
  const bed = blocks[blocks.length - 1].end;
  const sleepRow = routineRow('sleep', bed, bed + day.sleep, minutes, T().rLightsOut);
  sleepRow.body.append(el('div', 'r-note', T().rUntilWake(rClock(bed + day.sleep), rDur(day.sleep))));
  line.append(sleepRow.row);

  const side = el('div', 'r-side');
  if (isToday) side.append(routineNowCard(data, day, blocks, minutes));
  if (template.note) {
    const tips = el('div', 'u-panel');
    const head = el('div', 'u-phead');
    head.append(el('span', 'u-ptitle', T().rTips), el('span', 'u-psub', template.name));
    tips.append(head, el('div', 'r-tip', template.note));
    side.append(tips);
  }
  side.append(routineAlloc(blocks, day.sleep));
  const split = el('div', 'r-split');
  split.append(line, side);
  return [strip, split];
}
function routineNowCard(data, day, blocks, minutes) {
  const card = el('div', 'u-panel');
  const spot = routineLocate(blocks, minutes);
  const kind = routineSpotKind(spot);
  const wake = blocks[blocks.length - 1].end + day.sleep;
  const head = el('div', 'r-meta');
  head.style.setProperty('--k', KIND_COLORS[kind]);
  head.append(el('span', 'u-ptitle', T().rNow), el('span', 'r-kind', T().rKinds[kind]));
  card.append(head);
  if (spot.state === 'block') {
    card.append(el('div', 'r-now-title', spot.block.title),
      el('div', 'r-now-sub', rClock(spot.block.start) + ' – ' + rClock(spot.block.end) + ' · ' + T().rLeft(rDur(spot.block.end - minutes))));
    const bar = el('div', 'r-prog');
    bar.append(goalTrack((minutes - spot.block.start) / (spot.block.end - spot.block.start)));
    card.append(bar);
  } else if (spot.state === 'gap') {
    card.append(el('div', 'r-now-title', T().rFree), el('div', 'r-now-sub', rClock(spot.from) + ' – ' + rClock(spot.next.start)));
  } else {
    const until = spot.state === 'before' ? blocks[0].start : wake;
    card.append(el('div', 'r-now-title', T().rSleeping), el('div', 'r-now-sub', T().rWakeAt(rClock(until))));
  }
  const next = spot.state === 'after' ? null : spot.next || {start: blocks[blocks.length - 1].end, title: T().rLightsOut};
  if (next) card.append(el('div', 'r-next', T().rNext(rClock(next.start), next.title)));
  return card;
}
function routineAlloc(blocks, sleep) {
  const panel = el('div', 'u-panel');
  const head = el('div', 'u-phead');
  head.append(el('span', 'u-ptitle', T().rAlloc));
  const list = el('div', 'r-alloc');
  const totals = {};
  for (const block of blocks) totals[block.kind] = (totals[block.kind] || 0) + block.end - block.start;
  const rows = [['sleep', sleep, T().rSleepTonight], ...['side', 'work', 'move', 'commute', 'life', 'rest']
    .filter(kind => totals[kind]).map(kind => [kind, totals[kind], T().rKinds[kind]])];
  for (const [kind, value, label] of rows) {
    const row = el('div', 'r-arow');
    row.style.setProperty('--k', KIND_COLORS[kind]);
    row.append(el('span', '', label), goalTrack(Math.min(1, value / (10 * 60))), el('span', 'r-aval', rDur(value)));
    list.append(row);
  }
  panel.append(head, list);
  return panel;
}
function routineStat(label, value, sub) {
  const card = el('div', 'u-card');
  card.append(el('div', 'k-label', label), el('div', 'k-val', value), el('div', 'k-sub', sub));
  return card;
}
function routineWeek(data) {
  const days = data.days;
  const total = kind => days.reduce((sum, day) => sum + data.templates[day.template].blocks
    .filter(block => block.kind === kind).reduce((acc, block) => acc + block.end - block.start, 0), 0);
  const avgSleep = Math.round(days.reduce((sum, day) => sum + day.sleep, 0) / days.length);
  const past = days.filter(day => day.date <= data.today);
  const checkable = past.reduce((sum, day) => sum + routineCheckable(data, day), 0);
  const checked = past.reduce((sum, day) => sum + day.checked.length, 0);
  const cards = el('div', 'u-cards');
  cards.append(routineStat(T().rAvgSleep, rDur(avgSleep), avgSleep < 420 ? T().rLowSleep : T().rOkSleep),
    routineStat(T().rSideTotal, rDur(total('side')), T().rWeekSum),
    routineStat(T().rMoveTotal, rDur(total('move')), T().rWeekSum),
    routineStat(T().rWeekChecks, checkable ? checked + ' / ' + checkable : '—', T().rChecksSub));

  const first = Math.min(...data.templates.map(template => template.blocks[0].start));
  const last = Math.max(...data.templates.map(template => template.blocks[template.blocks.length - 1].end));
  const axisStart = Math.max(data.day_start, Math.floor(first / 60) * 60 - 60);
  const axisEnd = Math.min(28 * 60, Math.ceil(last / 60) * 60 + 60);
  const height = (axisEnd - axisStart) * ROUTINE_PX + 'px';
  const y = minutes => (minutes - axisStart) * ROUTINE_PX;
  const grid = el('div', 'r-week');
  grid.append(el('div'));
  for (const day of days) grid.append(routineDayHead(el('button', 'r-wh'), data, day));
  const axis = el('div', 'r-axis');
  axis.style.height = height;
  for (let m = axisStart; m <= axisEnd; m += 60) {
    const tick = el('span', '', rClock(m));
    tick.style.top = y(m) + 'px';
    axis.append(tick);
  }
  grid.append(axis);
  const now = routineNow();
  for (const day of days) {
    const blocks = data.templates[day.template].blocks;
    const col = el('div', 'r-col' + (day.date === data.today ? ' today' : ''));
    col.style.height = height;
    col.style.setProperty('--hour', 60 * ROUTINE_PX + 'px');
    const place = (node, start, end) => {
      node.style.top = y(start) + 1 + 'px';
      node.style.height = Math.max(4, (end - start) * ROUTINE_PX - 2) + 'px';
      col.append(node);
    };
    if (blocks[0].start > axisStart) place(el('div', 'r-blk sleep'), axisStart, blocks[0].start);
    for (const block of blocks) {
      const node = el('button', 'r-blk' + (block.check && day.checked.includes(block.title) ? ' done' : ''));
      node.style.setProperty('--k', KIND_COLORS[block.kind]);
      node.title = rClock(block.start) + '–' + rClock(block.end) + ' ' + block.title + (block.note ? '\n' + block.note : '');
      if ((block.end - block.start) * ROUTINE_PX >= 16) node.append(el('b', '', block.title));
      if ((block.end - block.start) * ROUTINE_PX >= 32) node.append(el('small', '', rClock(block.start) + '–' + rClock(block.end)));
      node.onclick = () => openRoutineDay(day.date);
      place(node, block.start, block.end);
    }
    const bed = blocks[blocks.length - 1].end;
    if (bed < axisEnd) {
      const sleep = el('div', 'r-blk sleep');
      if ((axisEnd - bed) * ROUTINE_PX >= 16) sleep.append(el('b', '', '🌙 ' + rDur(day.sleep)));
      place(sleep, bed, axisEnd);
    }
    if (day.date === now.date && now.minutes >= axisStart && now.minutes <= axisEnd) {
      const line = el('div', 'r-nowline');
      line.style.top = y(now.minutes) + 'px';
      col.append(line);
    }
    grid.append(col);
  }
  const panel = el('div', 'u-panel');
  const head = el('div', 'u-phead');
  head.append(el('span', 'u-ptitle', rMonthDay(days[0].date) + ' – ' + rMonthDay(days[6].date)), el('span', 'u-psub', T().rWeekHint));
  panel.append(head, grid);
  return [cards, panel];
}
let usageData = null;
let usagePeriod = '30d';
let usageDay = null;
let usageSource = 'all';
let usageTip = null;
let usageReqSeq = 0;
let usageSyncCount = 0;

function fmtTokens(num) {
  const val = Number(num || 0);
  const trim = text => text.replace(/\.0+$|(\.\d*[1-9])0+$/, '$1');
  if (prefs.lang === 'zh') {
    if (val >= 1e8) return trim((val / 1e8).toFixed(val >= 1e10 ? 1 : 2)) + '亿';
    if (val >= 1e4) return trim((val / 1e4).toFixed(val >= 1e6 ? 1 : 2)) + '万';
    return val.toLocaleString('en-US');
  }
  if (val >= 1e9) return trim((val / 1e9).toFixed(2)) + 'B';
  if (val >= 1e6) return trim((val / 1e6).toFixed(val >= 1e8 ? 1 : 2)) + 'M';
  if (val >= 1e3) return trim((val / 1e3).toFixed(val >= 1e5 ? 0 : 1)) + 'K';
  return String(val);
}
function fmtExact(num) { return Number(num || 0).toLocaleString('en-US'); }
function fmtPct(rate) { return (Math.round(Number(rate || 0) * 1000) / 10) + '%'; }
function modelLabel(name) { return name === '__other__' ? T().otherModels : name; }

function makeColorMap(data) {
  const map = new Map([['__other__', '#aeb5c0']]);
  (data.models || []).forEach((item, idx) => {
    map.set(item.model, MODEL_COLORS[idx % MODEL_COLORS.length]);
  });
  return map;
}
function hideUsageTip() {
  if (usageTip) { usageTip.remove(); usageTip = null; }
}
function showUsageTip(event, title, subLines, modelRows, colorMap) {
  hideUsageTip();
  const tip = el('div', 'u-tip');
  tip.append(el('div', 'u-tip-head', title));
  for (const line of subLines) tip.append(el('div', 'u-tip-sub', line));
  if (modelRows && modelRows.length) {
    const list = el('div', 'u-tip-models');
    for (const row of modelRows) {
      const item = el('div', 'u-tip-mrow');
      const left = el('span', 'u-tip-mname');
      const dot = el('span', 'u-dot');
      dot.style.background = (colorMap && colorMap.get(row.model)) || '#3370ff';
      left.append(dot, el('span', 'clip', modelLabel(row.model)));
      item.append(left, el('span', '', fmtTokens(row.total_tokens)));
      list.append(item);
    }
    tip.append(list);
  }
  document.body.append(tip);
  usageTip = tip;
  moveUsageTip(event);
}
function moveUsageTip(event) {
  if (!usageTip) return;
  const rect = usageTip.getBoundingClientRect();
  let left = event.clientX + 14;
  let top = event.clientY - rect.height - 12;
  if (left + rect.width > innerWidth - 8) left = Math.max(8, event.clientX - rect.width - 14);
  if (top < 8) top = Math.min(innerHeight - rect.height - 8, event.clientY + 16);
  usageTip.style.left = left + 'px';
  usageTip.style.top = top + 'px';
}
function bindUsageTip(node, title, stats, models, colorMap) {
  const lines = stats.total_tokens
    ? [fmtExact(stats.total_tokens) + ' tokens · ' + T().uCalls(stats.calls),
       T().tipInputOut(fmtTokens(stats.input_tokens), fmtTokens(stats.cache_read_tokens), fmtTokens(stats.output_tokens))]
    : [T().uNoDataSub];
  node.onmouseenter = event => showUsageTip(event, title, lines, models, colorMap);
  node.onmousemove = moveUsageTip;
  node.onmouseleave = hideUsageTip;
}
function toggleUsageDay(day) {
  usageDay = usageDay === day ? null : day;
  loadUsage(false);
}

function selectUsagePeriod(period) {
  usageDay = null;
  usagePeriod = period;
  savePrefs({usage_period: usagePeriod});
  loadUsage(false);
}

function updateUsageControls() {
  document.querySelectorAll('#usage-period button').forEach(btn => {
    btn.classList.toggle('on', !usageDay && btn.dataset.period === usagePeriod);
  });
  document.querySelectorAll('#usage-source button').forEach(btn => {
    btn.classList.toggle('on', btn.dataset.src === usageSource);
  });
  const chip = document.getElementById('usage-day-chip');
  chip.hidden = !usageDay;
  if (usageDay) chip.textContent = T().clearDay(usageDay);
  const btn = document.getElementById('usage-sync');
  btn.disabled = usageSyncCount > 0;
  btn.textContent = usageSyncCount > 0 ? T().syncingUsage : T().syncUsage;
  if (!document.getElementById('view-usage').hidden) reportDragArea();
}

async function loadUsage(forceSync = false) {
  const reqId = ++usageReqSeq;
  if (forceSync) usageSyncCount++;
  updateUsageControls();
  const qs = new URLSearchParams({period: usagePeriod, source: usageSource});
  if (usageDay) qs.set('day', usageDay);
  if (forceSync) qs.set('sync', '1');
  try {
    const method = forceSync ? 'POST' : 'GET';
    const path = (forceSync ? '/api/usage/sync?' : '/api/usage?') + qs.toString();
    const data = await api(method, path, forceSync ? {} : undefined);
    if (data.summary) {
      document.getElementById('usage-badge').textContent = data.summary.today_tokens > 0 ? fmtTokens(data.summary.today_tokens) : '';
    }
    if (reqId !== usageReqSeq) {
      if (forceSync) loadUsage(false);
      return;
    }
    usageData = data;
    renderUsage();
  } catch (error) {
    if (reqId === usageReqSeq || forceSync) toast(error.message);
  } finally {
    if (forceSync) {
      usageSyncCount = Math.max(0, usageSyncCount - 1);
      updateUsageControls();
    }
  }
}

function renderUsage() {
  hideUsageTip();
  updateUsageControls();
  const root = document.getElementById('usage-inner');
  root.replaceChildren();
  if (!usageData) return;
  const summary = usageData.summary;
  const colorMap = makeColorMap(usageData);
  const singleDay = Boolean(usageData.selected_day || usageData.period === 'today');

  const cards = el('div', 'u-cards');
  const makeCard = (label, badge, value, sub, valCls = '') => {
    const card = el('div', 'u-card');
    const head = el('div', 'k-label');
    head.append(el('span', '', label));
    if (badge) head.append(el('span', 'muted', badge));
    const valNode = el('div', 'k-val' + (valCls ? ' ' + valCls : ''), value);
    valNode.title = value;
    card.append(head, valNode, el('div', 'k-sub', sub));
    return card;
  };
  cards.append(
    makeCard(T().uTotal, T().uCalls(summary.calls), fmtTokens(summary.total_tokens),
      summary.total_tokens ? fmtExact(summary.total_tokens) + ' tokens' : T().uNoDataSub),
    makeCard(T().uInput, summary.input_tokens ? fmtPct(summary.cache_hit_rate) : '', fmtTokens(summary.input_tokens),
      summary.input_tokens
        ? T().uCacheSub(fmtPct(summary.cache_hit_rate), fmtTokens(summary.cache_read_tokens), fmtTokens(summary.uncached_input_tokens))
        : T().uNoDataSub),
    makeCard(T().uOutput, '', fmtTokens(summary.output_tokens),
      summary.output_tokens
        ? T().uOutSub(summary.reasoning_tokens ? fmtTokens(summary.reasoning_tokens) : '',
                      fmtTokens(Math.max(0, summary.output_tokens - summary.reasoning_tokens)))
        : T().uNoDataSub),
    singleDay
      ? makeCard(T().uTopModel, summary.top_model ? fmtPct(summary.top_model.share) : '',
          summary.top_model ? summary.top_model.model : '—',
          summary.peak ? T().uPeakHour(summary.peak.label, fmtTokens(summary.peak.total_tokens)) : T().uNoDataSub, 'model-val')
      : makeCard(T().uPace, summary.peak ? T().uPeakDay(summary.peak.label, fmtTokens(summary.peak.total_tokens)) : '',
          T().perDay(fmtTokens(summary.daily_average)),
          summary.active_days ? T().uAvgSub(fmtTokens(summary.active_day_average), summary.active_days, summary.window_days) : T().uNoDataSub),
  );
  root.append(cards);

  const hm = usageData.heatmap;
  const annual = usageData.annual;
  const allTime = usageData.all_time;
  const hmPanel = el('div', 'u-panel');
  const hmHead = el('div', 'u-phead');
  hmHead.append(el('span', 'u-ptitle', T().hmTitle), el('span', 'u-psub', T().hmHint));
  const hmPills = el('div', 'u-stats-pills');
  if (allTime && allTime.total_tokens > 0) {
    const allBtn = el('button', 'u-stat-pill accent', T().hmAllTime(fmtTokens(allTime.total_tokens)));
    allBtn.type = 'button';
    allBtn.title = fmtExact(allTime.total_tokens) + ' tokens'
      + (allTime.start ? ' · ' + allTime.start + ' – ' + allTime.end : '');
    allBtn.onclick = () => selectUsagePeriod('all');
    hmPills.append(allBtn);
  }
  if (annual) {
    const annualBtn = el('button', 'u-stat-pill accent',
      T().hmAnnual(annual.year, fmtTokens(annual.total_tokens), annual.active_days));
    annualBtn.type = 'button';
    annualBtn.title = fmtExact(annual.total_tokens) + ' tokens · ' + T().perDay(fmtTokens(annual.daily_average));
    annualBtn.onclick = () => selectUsagePeriod('year');
    hmPills.append(annualBtn);
  }
  for (const text of [T().hmYearTotal(fmtTokens(hm.total_tokens)), T().hmActive(hm.active_days),
                      T().hmStreak(hm.current_streak), T().hmBestStreak(hm.longest_streak)]) {
    hmPills.append(el('span', 'u-stat-pill', text));
  }
  hmHead.append(hmPills);
  hmPanel.append(hmHead);

  const hmScroll = el('div', 'hm-scroll');
  const hmWrap = el('div', 'hm-grid-wrap');
  const hmMonths = el('div', 'hm-months');
  const hmBody = el('div', 'hm-body');
  const hmWlabels = el('div', 'hm-wlabels');
  for (const label of T().hmWeekRows) hmWlabels.append(el('span', '', label));
  const hmWeeks = el('div', 'hm-weeks');

  const totalCols = Math.ceil(hm.days.length / 7);
  hmWrap.style.setProperty('--hm-cols', String(totalCols));
  let lastMonth = -1;
  let lastLabelCol = -10;
  for (let col = 0; col < totalCols; col++) {
    const weekCol = el('div', 'hm-col');
    for (let row = 0; row < 7; row++) {
      const idx = col * 7 + row;
      if (idx >= hm.days.length) {
        weekCol.append(el('span', 'hm-cell future'));
        continue;
      }
      const cellData = hm.days[idx];
      const [cy, cm, cd] = cellData.date.split('-').map(Number);
      if (cellData.in_year && cm !== lastMonth) {
        lastMonth = cm;
        if (col - lastLabelCol >= 3) {
          const span = Math.max(1, Math.min(3, totalCols - col));
          const mSpan = el('span', '', T().hmMonths[cm - 1]);
          mSpan.style.gridColumn = (col + 1) + ' / span ' + span;
          if (span === 1) mSpan.style.justifySelf = 'end';
          hmMonths.append(mSpan);
          lastLabelCol = col;
        }
      }
      const cls = ['hm-cell', 'lv-' + cellData.level];
      if (!cellData.in_year) cls.push('out');
      if (usageData.selected_day === cellData.date) cls.push('sel');
      const cell = el('span', cls.join(' '));
      if (cellData.in_year) {
        const wname = T().week[new Date(cy, cm - 1, cd).getDay()];
        bindUsageTip(cell, cellData.date + ' · ' + wname, cellData, cellData.top_models, colorMap);
        cell.onclick = () => toggleUsageDay(cellData.date);
      }
      weekCol.append(cell);
    }
    hmWeeks.append(weekCol);
  }
  hmBody.append(hmWlabels, hmWeeks);
  hmWrap.append(hmMonths, hmBody);
  hmScroll.append(hmWrap);

  const hmFoot = el('div', 'hm-foot');
  hmFoot.append(el('span', '', hm.year_start + ' — ' + hm.end));
  const hmLegend = el('div', 'hm-legend');
  hmLegend.append(el('span', '', T().hmLess));
  for (const bg of ['#ebedf0', '#9be9a8', '#40c463', '#30a14e', '#216e39']) {
    const swatch = el('i'); swatch.style.background = bg; hmLegend.append(swatch);
  }
  hmLegend.append(el('span', '', T().hmMore));
  hmFoot.append(hmLegend);
  hmPanel.append(hmScroll, hmFoot);
  root.append(hmPanel);

  const ser = usageData.series;
  const chartPanel = el('div', 'u-panel');
  const chartHead = el('div', 'u-phead');
  const chartTitle = usageData.selected_day
    ? T().trendDayTitle(usageData.selected_day)
    : (usageData.period === 'year' && annual
        ? T().trendYearTitle(annual.year)
        : (usageData.period === 'all' && allTime
            ? T().trendAllTitle(allTime.start)
            : T().trendTitles[usageData.period]));
  chartHead.append(el('span', 'u-ptitle', chartTitle));
  if (ser.models.length) {
    const leg = el('div', 'u-legend');
    for (const mdl of ser.models) {
      const item = el('span', 'u-leg-item');
      const dot = el('span', 'u-dot');
      dot.style.background = colorMap.get(mdl) || '#3370ff';
      item.append(dot, el('span', 'clip', modelLabel(mdl)));
      leg.append(item);
    }
    chartHead.append(leg);
  }
  chartPanel.append(chartHead);

  const maxBucket = Math.max(0, ...ser.buckets.map(bucket => bucket.total_tokens));
  if (maxBucket <= 0) {
    chartPanel.append(el('div', 'u-empty', T().emptyUsage));
  } else {
    const chart = el('div', 'u-chart');
    const plot = el('div', 'u-plot');
    const ylines = el('div', 'u-ylines');
    for (const ratio of [1, 0.66, 0.33, 0]) {
      const line = el('div', 'u-yline');
      line.append(el('span', '', ratio === 0 ? '0' : fmtTokens(Math.round(maxBucket * ratio))), el('i'));
      ylines.append(line);
    }
    const bars = el('div', 'u-bars');
    const xlabels = el('div', 'u-xlabels');
    const count = ser.buckets.length;
    const step = count > 24 ? 4 : (count > 14 ? 3 : 1);
    ser.buckets.forEach((bucket, idx) => {
      const colCls = 'u-bcol' + (ser.granularity === 'day' ? ' clickable' : '')
        + (usageData.selected_day === bucket.key ? ' active' : '');
      const col = el('div', colCls);
      const stack = el('div', 'u-bstack');
      if (bucket.total_tokens > 0) {
        const totalPct = Math.max(2, (bucket.total_tokens / maxBucket) * 100);
        stack.style.height = totalPct.toFixed(2) + '%';
        for (const mdl of ser.models) {
          const val = bucket.by_model[mdl] || 0;
          if (val <= 0) continue;
          const seg = el('div', 'u-bseg');
          seg.style.height = ((val / bucket.total_tokens) * 100).toFixed(2) + '%';
          seg.style.background = colorMap.get(mdl) || '#3370ff';
          stack.append(seg);
        }
      }
      const breakdown = ser.models
        .filter(mdl => (bucket.by_model[mdl] || 0) > 0)
        .map(mdl => ({model: mdl, total_tokens: bucket.by_model[mdl]}))
        .sort((left, right) => right.total_tokens - left.total_tokens);
      const tipTitle = ser.granularity === 'hour'
        ? ((usageData.selected_day || usageData.today) + ' ' + bucket.label)
        : bucket.key;
      bindUsageTip(col, tipTitle, bucket, breakdown, colorMap);
      if (ser.granularity === 'day') col.onclick = () => toggleUsageDay(bucket.key);
      col.append(stack);
      bars.append(col);
      const showLabel = (idx % step === 0 && count - 1 - idx >= Math.ceil(step / 2)) || idx === count - 1;
      xlabels.append(el('span', 'u-xlabel', showLabel ? (ser.granularity === 'hour' ? bucket.key + 'h' : bucket.label) : ''));
    });
    plot.append(ylines, bars);
    chart.append(plot, xlabels);
    chartPanel.append(chart);
  }
  root.append(chartPanel);

  const split = el('div', 'u-split');
  const modelPanel = el('div', 'u-panel');
  const mHead = el('div', 'u-phead');
  mHead.append(el('span', 'u-ptitle', T().modelsTitle),
               el('span', 'u-psub', usageData.models.length ? T().uModelCount(usageData.models.length) : ''));
  modelPanel.append(mHead);

  if (!usageData.models.length) {
    modelPanel.append(el('div', 'u-empty', T().uNoDataSub));
  } else {
    const shareBar = el('div', 'u-share-bar');
    for (const item of usageData.models) {
      if (item.share <= 0) continue;
      const seg = el('i');
      seg.style.flex = String(Math.max(0.01, item.share));
      seg.style.background = colorMap.get(item.model) || '#3370ff';
      seg.title = item.model + ' · ' + fmtTokens(item.total_tokens) + ' (' + fmtPct(item.share) + ')';
      shareBar.append(seg);
    }
    modelPanel.append(shareBar);

    const table = el('table', 'u-table');
    const thead = el('thead');
    const htr = el('tr');
    for (const key of ['model', 'calls', 'input', 'cache', 'output', 'total']) {
      htr.append(el('th', '', T().modelsCols[key]));
    }
    thead.append(htr);
    const tbody = el('tbody');
    for (const item of usageData.models) {
      const tr = el('tr');
      const tdModel = el('td');
      const mWrap = el('div', 'u-mcell');
      const dot = el('span', 'u-dot');
      dot.style.background = colorMap.get(item.model) || '#3370ff';
      const mBody = el('div', 'u-mbody');
      const nameNode = el('span', 'u-mname', item.model);
      nameNode.title = item.model;
      mBody.append(nameNode);
      if (item.sources.length) {
        const tags = el('div', 'u-mtags');
        for (const src of item.sources) {
          tags.append(el('span', 'u-src-tag', T().sourceNames[src] || src));
        }
        mBody.append(tags);
      }
      mWrap.append(dot, mBody);
      tdModel.append(mWrap);

      const tdCalls = el('td', '', fmtExact(item.calls));
      const tdIn = el('td', '', fmtTokens(item.input_tokens));
      tdIn.title = fmtExact(item.input_tokens) + ' tokens';
      const tdCache = el('td');
      tdCache.append(el('span', '', fmtTokens(item.cache_read_tokens)));
      if (item.cache_read_tokens > 0) tdCache.append(el('span', 'u-subnum', fmtPct(item.cache_hit_rate)));
      tdCache.title = fmtExact(item.cache_read_tokens) + ' tokens';

      const tdOut = el('td');
      tdOut.append(el('span', '', fmtTokens(item.output_tokens)));
      if (item.reasoning_tokens > 0) tdOut.append(el('span', 'u-subnum', T().thinkTag(fmtTokens(item.reasoning_tokens))));
      tdOut.title = fmtExact(item.output_tokens) + ' tokens';

      const tdTot = el('td');
      tdTot.append(el('strong', 'u-tot-val', fmtTokens(item.total_tokens)));
      const totSub = el('div', 'u-tot-sub');
      const track = el('span', 'u-mini-track');
      const fill = el('div', 'u-mini-fill');
      fill.style.width = Math.max(3, Math.round(item.share * 100)) + '%';
      fill.style.background = colorMap.get(item.model) || '#3370ff';
      track.append(fill);
      totSub.append(track, el('span', 'u-tot-pct', fmtPct(item.share)));
      tdTot.append(totSub);
      tdTot.title = fmtExact(item.total_tokens) + ' tokens';

      tr.append(tdModel, tdCalls, tdIn, tdCache, tdOut, tdTot);
      tbody.append(tr);
    }
    table.append(thead, tbody);
    const tableWrap = el('div', 'u-table-wrap');
    tableWrap.append(table);
    modelPanel.append(tableWrap);
  }

  const sideStack = el('div', 'u-side-stack');
  const srcPanel = el('div', 'u-panel');
  const sHead = el('div', 'u-phead');
  sHead.append(el('span', 'u-ptitle', T().sourcesTitle));
  srcPanel.append(sHead);
  if (!usageData.sources.length) {
    srcPanel.append(el('div', 'u-empty', T().uNoDataSub));
  } else {
    for (const item of usageData.sources) {
      const row = el('div', 'u-src-row' + (usageSource === item.source ? ' on' : ''));
      const top = el('div', 'u-src-top');
      const name = el('span', 'u-src-name', T().sourceNames[item.source] || item.source);
      name.append(el('span', 'muted', T().uCalls(item.calls)));
      top.append(name, el('span', '', fmtTokens(item.total_tokens) + ' · ' + fmtPct(item.share)));
      const track = el('div', 'u-src-track');
      const fill = el('div', 'u-src-fill');
      fill.style.width = Math.max(2, Math.round(item.share * 100)) + '%';
      track.append(fill);
      row.onclick = () => {
        usageSource = usageSource === item.source ? 'all' : item.source;
        loadUsage(false);
      };
      row.append(top, track);
      srcPanel.append(row);
    }
  }

  const dayPanel = el('div', 'u-panel');
  const dHead = el('div', 'u-phead');
  dHead.append(el('span', 'u-ptitle', T().dailyListTitle));
  dayPanel.append(dHead);
  if (!usageData.daily.length) {
    dayPanel.append(el('div', 'u-empty', T().uNoDataSub));
  } else {
    const list = el('div', 'u-days-list');
    for (const item of usageData.daily) {
      const row = el('div', 'u-day-row' + (usageData.selected_day === item.date ? ' on' : ''));
      const mText = item.top_models.map(entry => entry.model + ' (' + fmtTokens(entry.total_tokens) + ')').join(' · ');
      row.append(
        el('span', 'u-day-date', item.date),
        el('span', 'u-day-models', mText),
        el('span', 'u-day-tot', fmtTokens(item.total_tokens)),
      );
      row.title = fmtExact(item.total_tokens) + ' tokens · ' + T().uCalls(item.calls);
      row.onclick = () => toggleUsageDay(item.date);
      list.append(row);
    }
    dayPanel.append(list);
  }
  sideStack.append(srcPanel, dayPanel);
  split.append(modelPanel, sideStack);
  root.append(split);
}

const WB_TOOL_IDS = ['antigravity', 'codex', 'claude_code', 'dsh'];
let wbData = {tools: [], statuses: {}, hooks: {}};
let wbDockState = {accessible: false, activeTool: null, docked: false, appRunning: false, launching: false, message: ''};
let wbRuns = [];
let wbCurrentRun = null;
let wbCurrentTab = null;
let wbCurrentDiff = null;
let wbPollTimer = null;
let wbComposer = {prompt: '', cwd: '', selected: new Set(['codex', 'antigravity']), channels: {}, isolate: true, readOnly: false, sending: false};
const wbNotifiedStamp = {};
const wbPasteWaiters = new Map();
let wbPasteSeq = 0;

function wbTool(id) { return (wbData.tools || []).find(item => item.id === id); }
function wbToolName(id) {
  const item = wbTool(id);
  if (!item) return id;
  return prefs.lang === 'en' ? item.name_en : item.name_zh;
}
function wbActiveToolView() {
  const raw = location.hash.slice(1);
  return raw.startsWith('tool:') ? raw.slice(5) : null;
}

function renderWorkbenchDots() {
  const statuses = wbData.statuses || {};
  for (const id of WB_TOOL_IDS) {
    const dot = document.getElementById('wb-dot-' + id);
    if (!dot) continue;
    const st = statuses[id] || {state: 'idle', unread_done: false};
    let cls = '';
    if (st.state === 'running') cls = 'running';
    else if (st.state === 'waiting') cls = 'waiting';
    else if (st.state === 'done' && st.unread_done) cls = 'done';
    dot.className = 'wb-dot' + (cls ? ' ' + cls : '');
    dot.title = (T().wbStateLabels[st.state] || st.state) + (st.summary ? ' · ' + st.summary : '');
  }
}

async function loadWorkbench() {
  try {
    wbData = await api('GET', '/api/workbench');
    renderWorkbenchDots();
    if (BRIDGE && wbData.tools && wbData.tools.length) {
      const bundleIds = wbData.tools.flatMap(t => t.bundle_ids || []);
      const appNames = wbData.tools.flatMap(t => t.app_names || []);
      BRIDGE.postMessage({action: 'registerManaged', bundleIds, appNames});
    }
    if (!document.getElementById('view-settings').hidden) renderWorkbenchSettings();
    if (!document.getElementById('view-tool').hidden) renderToolView(wbActiveToolView());
    if (!document.getElementById('view-dispatch').hidden) renderDispatchView();
  } catch {}
}

async function pollWorkbenchStatuses() {
  try {
    const res = await api('GET', '/api/workbench/status');
    const prev = wbData.statuses || {};
    wbData.statuses = res.statuses || {};
    renderWorkbenchDots();
    const activeTool = wbActiveToolView();
    for (const id of WB_TOOL_IDS) {
      const cur = wbData.statuses[id];
      if (!cur || !cur.unread_done || activeTool === id) continue;
      const key = cur.updated_at || 'done';
      if (wbNotifiedStamp[id] === key) continue;
      // Only fire notifications on transition (or after first baseline load).
      if (Object.keys(prev).length && prefs.workbench_notify && BRIDGE) {
        BRIDGE.postMessage({
          action: 'notifyDone',
          title: T().wbDoneTitle(wbToolName(id)),
          body: cur.summary || T().wbDoneBody,
          sound: Boolean(prefs.workbench_sound),
        });
      }
      wbNotifiedStamp[id] = key;
    }
    if (!document.getElementById('view-tool').hidden && activeTool) renderToolView(activeTool);
  } catch {}
}

function dockToolInNative(toolId, launch) {
  if (!BRIDGE) return;
  const item = wbTool(toolId);
  if (!item) return;
  const side = document.querySelector('.side');
  const sideWidth = side ? Math.round(side.getBoundingClientRect().width) : 208;
  BRIDGE.postMessage({
    action: 'dockTool',
    tool: toolId,
    bundleIds: item.bundle_ids || [],
    appNames: item.app_names || [],
    sidebarWidth: sideWidth,
    launch: Boolean(launch),
  });
}

function renderToolView(toolId) {
  if (!toolId) return;
  const item = wbTool(toolId) || {id: toolId, name_zh: toolId, name_en: toolId, short: toolId.slice(0, 2).toUpperCase(), accent: '#3370ff'};
  const st = (wbData.statuses || {})[toolId] || {state: 'idle'};
  document.getElementById('wb-tool-title').textContent = wbToolName(toolId);
  document.getElementById('wb-tool-sub').textContent = (T().wbStateLabels[st.state] || st.state)
    + (st.summary ? ' · ' + st.summary : '');
  const axBtn = document.getElementById('wb-tool-open-ax');
  axBtn.hidden = !BRIDGE || Boolean(wbDockState.accessible);
  const wrap = document.getElementById('wb-dock-wrap');
  wrap.textContent = '';
  const card = el('div', 'wb-dock-card');
  const head = el('div', 'wb-dock-head');
  const badge = el('div', 'wb-dock-badge', item.short || 'AI');
  badge.style.background = item.accent || 'var(--blue)';
  const headText = el('div');
  headText.append(el('div', 'wb-dock-title', wbToolName(toolId)));
  let desc = T().wbDockNativeOnly;
  if (BRIDGE) {
    if (!wbDockState.accessible) desc = T().wbDockNeedsAx;
    else if (wbDockState.activeTool === toolId && wbDockState.docked) desc = T().wbDockDocked;
    else if (wbDockState.activeTool === toolId && wbDockState.launching) desc = T().wbDockLaunching;
    else if (!item.app_installed) desc = T().wbDockNotInstalled;
    else desc = T().wbDockWaiting;
  }
  headText.append(el('div', 'wb-dock-sub', desc));
  head.append(badge, headText);

  const meta = el('div', 'wb-dock-meta');
  const stPill = el('span', 'wb-pill ' + (st.state === 'running' ? 'run' : st.state === 'done' ? 'ok' : st.state === 'waiting' ? 'warn' : ''),
    T().wbStateLabels[st.state] || st.state);
  meta.append(stPill);
  meta.append(el('span', 'wb-pill ' + (item.app_installed ? 'ok' : ''),
    (item.app_installed ? '✓ ' : '× ') + (prefs.lang === 'en' ? 'Desktop App' : '桌面客户端')));
  meta.append(el('span', 'wb-pill ' + (item.cli_available ? 'ok' : ''),
    (item.cli_available ? '✓ ' : '× ') + (prefs.lang === 'en' ? 'Official CLI' : '官方 CLI')));

  const actions = el('div', 'wb-dock-actions');
  if (BRIDGE) {
    const syncBtn = el('button', 'btn primary', T().wbResync);
    syncBtn.onclick = () => dockToolInNative(toolId, true);
    actions.append(syncBtn);
    if (!wbDockState.accessible) {
      const reqBtn = el('button', 'btn', T().wbReqAx);
      reqBtn.onclick = () => BRIDGE.postMessage({action: 'checkAccessibility', prompt: true});
      const openBtn = el('button', 'btn', T().wbOpenAx);
      openBtn.onclick = () => BRIDGE.postMessage({action: 'openAccessibility'});
      actions.append(reqBtn, openBtn);
    }
  }
  const goDispatch = el('button', 'btn', T().dispatch);
  goDispatch.onclick = () => { location.hash = 'dispatch'; };
  actions.append(goDispatch);

  card.append(head, meta, actions);
  wrap.append(card);
}

async function loadWorkbenchRuns() {
  try {
    const res = await api('GET', '/api/workbench/runs');
    wbRuns = res.runs || [];
    if (!wbCurrentRun && wbRuns.length) await openWorkbenchRun(wbRuns[0].id);
    else if (!document.getElementById('view-dispatch').hidden) renderDispatchHistory();
  } catch {}
}

async function openWorkbenchRun(runId) {
  try {
    wbCurrentRun = await api('GET', '/api/workbench/runs/' + encodeURIComponent(runId));
    wbCurrentDiff = null;
    const keys = Object.keys(wbCurrentRun.targets || {});
    if (!wbCurrentTab || !keys.includes(wbCurrentTab)) wbCurrentTab = keys[0] || null;
    renderDispatchHistory();
    renderDispatchRun();
    scheduleRunPoll();
  } catch (error) { toast(error.message); }
}

function scheduleRunPoll() {
  if (wbPollTimer) { clearTimeout(wbPollTimer); wbPollTimer = null; }
  if (!wbCurrentRun) return;
  const anyRunning = Object.values(wbCurrentRun.targets || {}).some(t => t.state === 'running');
  if (!anyRunning) return;
  wbPollTimer = setTimeout(async () => {
    try {
      wbCurrentRun = await api('GET', '/api/workbench/runs/' + encodeURIComponent(wbCurrentRun.id));
      renderDispatchRun();
      pollWorkbenchStatuses();
      if (Object.values(wbCurrentRun.targets || {}).some(t => t.state === 'running')) scheduleRunPoll();
      else loadWorkbenchRuns();
    } catch {}
  }, 1200);
}

function sendPasteToNative(item) {
  return new Promise(resolve => {
    const reqId = 'p-' + (++wbPasteSeq);
    wbPasteWaiters.set(reqId, resolve);
    BRIDGE.postMessage({
      action: 'pasteToApp',
      requestId: reqId,
      bundleIds: item.bundle_ids || [],
      appNames: item.app_names || [],
      text: item.text || '',
      autoSubmit: Boolean(item.auto_submit),
    });
    setTimeout(() => {
      if (wbPasteWaiters.has(reqId)) { wbPasteWaiters.delete(reqId); resolve({ok: false, error: 'timeout'}); }
    }, 5000);
  });
}

async function submitDispatch() {
  const tools = [...wbComposer.selected];
  if (!wbComposer.prompt.trim() || !wbComposer.cwd.trim() || !tools.length) {
    toast(T().failed);
    return;
  }
  wbComposer.sending = true;
  renderDispatchView();
  try {
    const channels = {};
    for (const id of tools) channels[id] = wbComposer.channels[id] || 'auto';
    const created = await api('POST', '/api/workbench/dispatch', {
      prompt: wbComposer.prompt,
      cwd: wbComposer.cwd,
      tools,
      channels,
      isolate_worktree: wbComposer.isolate,
      read_only: wbComposer.readOnly,
      auto_submit: Boolean(prefs.workbench_auto_submit),
    });
    wbCurrentRun = created;
    wbCurrentDiff = null;
    wbCurrentTab = Object.keys(created.targets || {})[0] || null;
    wbComposer.prompt = '';
    await loadWorkbenchRuns();
    renderDispatchView();
    scheduleRunPoll();
    pollWorkbenchStatuses();

    const guiItems = created.gui_dispatches || [];
    if (guiItems.length) {
      if (BRIDGE) {
        let okCount = 0;
        for (const g of guiItems) {
          const res = await sendPasteToNative(g);
          if (res && res.ok) okCount += 1;
        }
        toast(okCount ? T().wbGuiReady(okCount) : T().wbDockNeedsAx);
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(guiItems[0].text || '').catch(() => {});
        toast(T().wbGuiBrowserCopy);
      }
    }
  } catch (error) {
    toast(error.message);
  } finally {
    wbComposer.sending = false;
    renderDispatchView();
  }
}

function renderDispatchHistory() {
  const hist = document.getElementById('wb-history');
  if (!hist) return;
  hist.textContent = '';
  hist.append(el('div', 'wb-hist-head', T().wbHistory));
  if (!wbRuns.length) {
    hist.append(el('div', 'empty', T().wbNoRuns));
    return;
  }
  for (const run of wbRuns) {
    const btn = el('button', 'wb-hist-item' + (wbCurrentRun && wbCurrentRun.id === run.id ? ' active' : ''));
    btn.append(el('div', 'wb-hist-prompt', run.prompt || run.id));
    const names = Object.keys(run.targets || {}).map(wbToolName).join(' + ');
    const meta = el('div', 'wb-hist-meta');
    meta.append(el('span', '', names), el('span', '', shortTime(run.created_at)));
    btn.append(meta);
    btn.onclick = () => openWorkbenchRun(run.id);
    hist.append(btn);
  }
}

function renderDispatchComposer() {
  const slot = document.getElementById('wb-composer-slot');
  if (!slot) return;
  slot.textContent = '';

  const composer = el('div', 'wb-composer');
  const ta = el('textarea', 'wb-textarea');
  ta.placeholder = T().wbPromptPlaceholder;
  ta.value = wbComposer.prompt;
  ta.oninput = () => { wbComposer.prompt = ta.value; };
  composer.append(ta);

  const dirRow = el('div', 'wb-row');
  const dirInput = el('input', 'wb-dir');
  dirInput.placeholder = T().wbDirPlaceholder;
  dirInput.value = wbComposer.cwd;
  dirInput.oninput = () => { wbComposer.cwd = dirInput.value; };
  const pickBtn = el('button', 'btn', T().wbPickDir);
  pickBtn.onclick = async () => {
    const picked = await pickFolder();
    if (picked && picked.status === 'picked' && picked.path) {
      wbComposer.cwd = picked.path;
      renderDispatchComposer();
    }
  };
  dirRow.append(dirInput, pickBtn);
  composer.append(dirRow);

  const todoDirs = [...new Set((state.todos || []).flatMap(item => item.folders || []))].slice(0, 6);
  if (todoDirs.length) {
    const quick = el('div', 'wb-quick-dirs');
    for (const folder of todoDirs) {
      const chip = el('button', 'wb-qdir', folder.split('/').filter(Boolean).pop() || folder);
      chip.title = folder;
      chip.onclick = () => { wbComposer.cwd = folder; renderDispatchComposer(); };
      quick.append(chip);
    }
    composer.append(quick);
  }

  const toolsRow = el('div', 'wb-tools');
  for (const id of WB_TOOL_IDS) {
    const info = wbTool(id) || {id, cli_available: false};
    const on = wbComposer.selected.has(id);
    const chip = el('div', 'wb-tool-chip' + (on ? ' on' : ''));
    const cb = el('input'); cb.type = 'checkbox'; cb.checked = on;
    cb.onchange = () => { if (cb.checked) wbComposer.selected.add(id); else wbComposer.selected.delete(id); renderDispatchComposer(); };
    const nameSpan = el('span', '', wbToolName(id));
    const sel = el('select');
    const opts = [
      ['auto', T().wbChannelAuto + (info.cli_available ? ' (CLI)' : ' (GUI)')],
      ['cli', T().wbChannelCli],
      ['gui', T().wbChannelGui],
    ];
    for (const [val, label] of opts) {
      const o = el('option', '', label); o.value = val;
      if (val === 'cli' && !info.cli_available) o.disabled = true;
      sel.append(o);
    }
    sel.value = wbComposer.channels[id] || 'auto';
    sel.onchange = () => { wbComposer.channels[id] = sel.value; };
    chip.append(cb, nameSpan, sel);
    toolsRow.append(chip);
  }
  composer.append(toolsRow);

  const optRow = el('div', 'wb-row');
  const mkCheck = (checked, label, onChange) => {
    const l = el('label', 'wb-check');
    const c = el('input'); c.type = 'checkbox'; c.checked = checked; c.onchange = () => onChange(c.checked);
    l.append(c, el('span', '', label));
    return l;
  };
  optRow.append(
    mkCheck(wbComposer.isolate, T().wbWorktree, v => { wbComposer.isolate = v; }),
    mkCheck(wbComposer.readOnly, T().wbReadOnly, v => { wbComposer.readOnly = v; }),
    mkCheck(Boolean(prefs.workbench_auto_submit), T().wbAutoSubmit, v => { savePrefs({workbench_auto_submit: v}); }),
    el('span', 'spacer'),
  );
  const sendBtn = el('button', 'btn primary', wbComposer.sending ? T().wbSending : T().wbSend);
  sendBtn.disabled = wbComposer.sending;
  sendBtn.onclick = submitDispatch;
  optRow.append(sendBtn);
  composer.append(optRow);
  slot.append(composer);
}

function renderDispatchRun() {
  const slot = document.getElementById('wb-run-slot');
  if (!slot) return;
  slot.textContent = '';
  if (!wbCurrentRun) return;
  const card = el('div', 'wb-run-card');
  const bar = el('div', 'wb-run-bar');
  const tabs = el('div', 'wb-tabs');
  const targetIds = Object.keys(wbCurrentRun.targets || {});
  for (const tid of targetIds) {
    const t = wbCurrentRun.targets[tid];
    const isWin = wbCurrentRun.winner === tid;
    const btn = el('button', 'wb-tab' + (wbCurrentTab === tid ? ' active' : '') + (isWin ? ' winner' : ''));
    const label = (isWin ? '✓ ' : '') + wbToolName(tid) + ' · ' + (T().wbStateLabels[t.state] || t.state)
      + (typeof t.duration_ms === 'number' && t.duration_ms > 0 ? ' (' + (t.duration_ms / 1000).toFixed(1) + 's)' : '');
    btn.textContent = label;
    btn.onclick = () => { wbCurrentTab = tid; wbCurrentDiff = null; renderDispatchRun(); };
    tabs.append(btn);
  }
  bar.append(tabs, el('span', 'spacer'));

  const cur = wbCurrentTab ? wbCurrentRun.targets[wbCurrentTab] : null;
  if (cur) {
    if (cur.state === 'running') {
      const stopBtn = el('button', 'btn danger', T().wbStop);
      stopBtn.onclick = async () => {
        wbCurrentRun = await api('POST', '/api/workbench/runs/' + encodeURIComponent(wbCurrentRun.id) + '/stop', {tool: wbCurrentTab});
        renderDispatchRun();
      };
      bar.append(stopBtn);
    }
    const winBtn = el('button', 'btn', wbCurrentRun.winner === wbCurrentTab ? T().wbWinnerOn : T().wbWinner);
    winBtn.onclick = async () => {
      const next = wbCurrentRun.winner === wbCurrentTab ? null : wbCurrentTab;
      wbCurrentRun = await api('POST', '/api/workbench/runs/' + encodeURIComponent(wbCurrentRun.id) + '/select', {tool: next});
      renderDispatchRun();
    };
    bar.append(winBtn);
    if (cur.worktree_path && !cur.worktree_cleaned) {
      const diffBtn = el('button', 'btn', T().wbViewDiff);
      diffBtn.onclick = async () => {
        try {
          wbCurrentDiff = await api('GET', '/api/workbench/runs/' + encodeURIComponent(wbCurrentRun.id) + '/diff?tool=' + encodeURIComponent(wbCurrentTab));
          renderDispatchRun();
        } catch (error) { toast(error.message); }
      };
      bar.append(diffBtn);
    }
  }
  const hasAnyWt = Object.values(wbCurrentRun.targets || {}).some(t => t.worktree_path && !t.worktree_cleaned);
  if (hasAnyWt) {
    const cleanBtn = el('button', 'btn', T().wbCleanWt);
    cleanBtn.onclick = async () => {
      try {
        await api('POST', '/api/workbench/runs/' + encodeURIComponent(wbCurrentRun.id) + '/cleanup', {});
        toast(T().wbWtCleaned);
        await openWorkbenchRun(wbCurrentRun.id);
      } catch (error) { toast(error.message); }
    };
    bar.append(cleanBtn);
  }
  card.append(bar);

  if (cur) {
    const meta = el('div', 'wb-run-bar');
    meta.style.background = '#fff';
    meta.append(el('span', 'wb-pill', (cur.channel === 'cli' ? T().wbChannelCli : T().wbChannelGui)));
    if (cur.branch) meta.append(el('span', 'wb-pill ok', '🌿 ' + cur.branch));
    if (cur.workdir) meta.append(el('span', 'wb-pill', cur.workdir));
    if (cur.error) meta.append(el('span', 'wb-pill warn', cur.error));
    card.append(meta);

    const out = el('pre', 'wb-output', cur.output || (cur.state === 'running' ? '…' : cur.state === 'dispatched_gui' ? wbCurrentRun.prompt : ''));
    card.append(out);
    if (wbCurrentDiff && wbCurrentDiff.tool === wbCurrentTab) {
      const box = el('div', 'wb-diff-box');
      box.append(el('strong', '', 'Git Diff · ' + (wbCurrentDiff.branch || '')));
      const text = [wbCurrentDiff.status, wbCurrentDiff.stat, wbCurrentDiff.diff].filter(Boolean).join('\n\n') || T().wbNoDiff;
      box.append(el('pre', '', text));
      card.append(box);
    }
  }
  slot.append(card);
}

function renderDispatchView() {
  renderDispatchHistory();
  renderDispatchComposer();
  renderDispatchRun();
}

function renderWorkbenchSettings() {
  const card = document.getElementById('wb-settings-card');
  if (!card) return;
  card.textContent = '';
  const mkToggle = (label, hint, value, key) => {
    const row = el('div', 'setting');
    row.style.padding = '10px 0';
    row.style.borderBottom = '1px solid var(--line-2)';
    const left = el('div');
    left.append(el('div', 'label', label), el('div', 'hint', hint));
    const seg = el('div', 'segment');
    const bOn = el('button', value ? 'on' : '', T().wbOn);
    const bOff = el('button', !value ? 'on' : '', T().wbOff);
    bOn.onclick = () => { savePrefs({[key]: true}); renderWorkbenchSettings(); };
    bOff.onclick = () => { savePrefs({[key]: false}); renderWorkbenchSettings(); };
    seg.append(bOn, bOff);
    row.append(left, seg);
    return row;
  };
  card.append(
    mkToggle(T().wbNotifyLabel, T().wbNotifyHint, Boolean(prefs.workbench_notify), 'workbench_notify'),
    mkToggle(T().wbSoundLabel, T().wbSoundHint, Boolean(prefs.workbench_sound), 'workbench_sound'),
    mkToggle(T().wbAutoSubLabel, T().wbAutoSubHint, Boolean(prefs.workbench_auto_submit), 'workbench_auto_submit'),
  );
  if (BRIDGE) {
    const axRow = el('div', 'setting');
    axRow.style.padding = '10px 0';
    axRow.style.borderBottom = '1px solid var(--line-2)';
    const left = el('div');
    left.append(el('div', 'label', T().wbAxLabel), el('div', 'hint', wbDockState.accessible ? T().wbAxOk : T().wbAxMissing));
    const btn = el('button', 'btn', T().wbOpenAx);
    btn.onclick = () => BRIDGE.postMessage({action: 'openAccessibility'});
    axRow.append(left, btn);
    card.append(axRow);
  }
  const hookWrap = el('div');
  hookWrap.style.paddingTop = '12px';
  hookWrap.append(el('div', 'label', T().wbHooksTitle), el('div', 'hint', T().wbHooksHint));
  const hooks = wbData.hooks || {};
  for (const [title, snippet] of [['Claude Code (~/.claude/settings.json)', hooks.claude_code], ['Codex (~/.codex/config.toml)', hooks.codex]]) {
    if (!snippet) continue;
    const head = el('div', 'wb-row');
    head.style.marginTop = '10px';
    const copyBtn = el('button', 'btn', T().wbCopy);
    copyBtn.onclick = () => {
      navigator.clipboard?.writeText(snippet).then(() => toast(T().wbCopied)).catch(() => {});
    };
    head.append(el('strong', '', title), el('span', 'spacer'), copyBtn);
    hookWrap.append(head, el('pre', 'wb-hook-pre', snippet));
  }
  card.append(hookWrap);
}

window.noesisDockState = payload => {
  wbDockState = payload || {};
  const activeTool = wbActiveToolView();
  if (activeTool && !document.getElementById('view-tool').hidden) renderToolView(activeTool);
  if (!document.getElementById('view-settings').hidden) renderWorkbenchSettings();
};
window.noesisDockedMode = payload => {
  document.body.classList.toggle('docked-side', Boolean(payload && payload.collapsed));
};
window.noesisShortcut = payload => {
  if (payload && payload.target) location.hash = payload.target;
};
window.noesisPasteResult = payload => {
  const reqId = payload && payload.requestId;
  if (reqId && wbPasteWaiters.has(reqId)) {
    const fn = wbPasteWaiters.get(reqId);
    wbPasteWaiters.delete(reqId);
    fn(payload);
  }
};

async function route() {
  const rawHash = location.hash.slice(1);
  if (rawHash.startsWith('tool:') && WB_TOOL_IDS.includes(rawHash.slice(5))) {
    const toolId = rawHash.slice(5);
    closeFloating();
    for (const key of ['goal', 'routine', 'todo', 'daily', 'usage', 'dispatch', 'settings']) {
      document.getElementById('view-' + key).hidden = true;
    }
    document.getElementById('view-tool').hidden = false;
    document.querySelectorAll('.nav').forEach(node => node.classList.toggle('active', node.dataset.view === rawHash));
    document.title = 'NOESIS · ' + wbToolName(toolId);
    reportDragArea();
    if (prefs.view !== rawHash) savePrefs({view: rawHash});
    renderToolView(toolId);
    api('POST', '/api/workbench/ack', {tool: toolId}).then(() => pollWorkbenchStatuses()).catch(() => {});
    dockToolInNative(toolId, true);
    return;
  }
  if (BRIDGE) BRIDGE.postMessage({action: 'undock', hideActive: true});
  const [view, day] = rawHash.split('/');
  const name = ['goal', 'routine', 'daily', 'usage', 'dispatch', 'settings'].includes(view) ? view : 'todo';
  closeFloating();
  for (const key of ['goal', 'routine', 'todo', 'daily', 'usage', 'dispatch', 'tool', 'settings']) {
    document.getElementById('view-' + key).hidden = name !== key;
  }
  document.querySelectorAll('.nav').forEach(node => node.classList.toggle('active', node.dataset.view === name));
  document.title = 'NOESIS · ' + T()[name];
  reportDragArea();
  if (prefs.view !== name) savePrefs({view: name});
  if (name === 'daily') {
    if (!days.length) await loadDays();
    const wanted = /^\d{4}-\d{2}-\d{2}$/.test(day || '') ? day : (currentDay || days[0]);
    if (wanted && wanted !== day) history.replaceState(null, '', '#daily/' + wanted);
    await openDay(wanted);
  } else if (name === 'usage') {
    await loadUsage(false);
  } else if (name === 'goal') {
    await loadGoal();
  } else if (name === 'routine') {
    await loadRoutine();
  } else if (name === 'dispatch') {
    await loadWorkbenchRuns();
    renderDispatchView();
  } else if (name === 'settings') {
    renderWorkbenchSettings();
  }
}
function setLanguage(lang) {
  if (lang === prefs.lang) return;
  savePrefs({lang});
  applyText(); render(); if (usageData) renderUsage(); renderGoalBadge(); renderRoutineBadge(); renderWorkbenchDots(); renderWorkbenchSettings(); loadDays(); route();
}

document.getElementById('create').onclick = () => createIn('todo');
document.getElementById('bulk').onclick = () => remove([...selected]);
document.getElementById('today-pill').onclick = () => {
  if (folded.delete('done_today')) { saveFolded(); render(); }
  document.getElementById('group-done-today')?.scrollIntoView({behavior: 'smooth', block: 'start'});
};
document.getElementById('search').oninput = render;
document.getElementById('wrap').addEventListener('scroll', closeFloating);
document.getElementById('usage-wrap').addEventListener('scroll', hideUsageTip, {capture: true, passive: true});
document.getElementById('usage-sync').onclick = () => loadUsage(true);
document.getElementById('goal-open').onclick = () => api('POST', '/api/goal/open').catch(error => toast(error.message));
document.querySelectorAll('#goal-tab button').forEach(node => node.onclick = () => {
  goalTab = node.dataset.tab;
  renderGoal();
});
document.getElementById('routine-open').onclick = () => api('POST', '/api/routine/open').catch(error => toast(error.message));
document.querySelectorAll('#routine-mode button').forEach(node => node.onclick = () => {
  routineMode = node.dataset.mode;
  renderRoutine();
});
document.getElementById('routine-prev').onclick = () => {
  routineAnchor = rShift(routineData.days[0].date, -7);
  routineDate = rShift(routineDate, -7);
  loadRoutine();
};
document.getElementById('routine-next').onclick = () => {
  routineAnchor = rShift(routineData.days[0].date, 7);
  routineDate = rShift(routineDate, 7);
  loadRoutine();
};
document.getElementById('routine-this').onclick = () => {
  routineAnchor = null;
  routineDate = null;
  loadRoutine();
};
// Keep the badge, timeline and now-line current; reload when the routine day rolls over at 04:00.
setInterval(() => {
  if (!routineData || !routineData.templates) return;
  if (routineNow().date !== routineData.today) { loadRoutine(); return; }
  renderRoutineBadge();
  if (!document.getElementById('view-routine').hidden) renderRoutine();
}, 30000);
document.getElementById('usage-day-chip').onclick = () => { usageDay = null; loadUsage(false); };
document.querySelectorAll('#usage-period button').forEach(node => node.onclick = () => selectUsagePeriod(node.dataset.period));
document.querySelectorAll('#usage-source button').forEach(node => node.onclick = () => {
  usageSource = node.dataset.src;
  loadUsage(false);
});
document.querySelectorAll('#lang button').forEach(node => node.onclick = () => setLanguage(node.dataset.lang));
document.getElementById('wb-refresh').onclick = () => { loadWorkbench(); loadWorkbenchRuns(); };
document.getElementById('wb-tool-resync').onclick = () => { const t = wbActiveToolView(); if (t) dockToolInNative(t, true); };
document.getElementById('wb-tool-open-ax').onclick = () => { if (BRIDGE) BRIDGE.postMessage({action: 'openAccessibility'}); };
window.addEventListener('keydown', event => {
  if (!event.altKey || event.metaKey || event.ctrlKey) return;
  const map = {'0': 'dispatch', '1': 'tool:antigravity', '2': 'tool:codex', '3': 'tool:claude_code', '4': 'tool:dsh'};
  if (map[event.key]) { event.preventDefault(); location.hash = map[event.key]; }
});
setInterval(pollWorkbenchStatuses, 3000);
document.querySelectorAll('.nav').forEach(node => node.onclick = () => {
  const view = node.dataset.view;
  location.hash = view === 'daily' && currentDay ? 'daily/' + currentDay : view;
});
window.addEventListener('hashchange', route);
window.addEventListener('resize', () => { closeFloating(); reportDragArea(); });
window.addEventListener('blur', hideUsageTip);
window.addEventListener('focus', () => {
  if (!document.querySelector('.editor, .menu') && !document.body.classList.contains('dragging')) load();
  loadDays();
  loadGoal();
  loadRoutine();
  if (!document.getElementById('view-usage').hidden) loadUsage(false);
});
(async () => {
  try { prefs = await api('GET', '/api/prefs'); } catch (error) { toast(error.message); }
  expanded = new Set(prefs.expanded);
  folded = new Set(prefs.folded);
  if (prefs.usage_period) usagePeriod = prefs.usage_period;
  applyWidths();
  if (!location.hash && prefs.view !== 'todo') history.replaceState(null, '', '#' + prefs.view);
  applyText();
  await Promise.all([load(), loadDays(), loadGoal(), loadRoutine(), loadWorkbench(), ...(location.hash.startsWith('#usage') ? [] : [loadUsage(false)])]);
  route();
})();
</script>
</body>
</html>
'''
