"""What is on a web page, as text, and using things on it by their name.

Names work wherever a thing is on the page, so no step is spent on scrolling or on asking for a position. The way of choosing
(exact name first, one match only, bring it into view) follows what Playwright does with its locators. No code was copied.
The scripts are fixed: names and values are handed over as data and never run.
"""

from __future__ import annotations

import json
import os
import time

from . import calm
from .browser import BrowserProblem, LinkLost, NoAnswer, same_site
from .control import GIVE, OTHER_SITE, SECRET

# Icons often have no name. What the page says about them is used, or else a number that stays with that one thing
MOST_NAME, MOST_STATE = 400, 320        # letters of a name, and of what is in it or chosen
HINT = r"""const hint = e => {
    const tidy = s => (s ?? '').replace(/\s+/g, ' ').trim(), root = e.getRootNode(), by = (e.getAttribute('aria-labelledby') || '').split(' ').map(i => i && root.getElementById?.(i)).filter(Boolean);
    const picture = e.querySelector('img[alt]:not([alt=""])'), title = e.querySelector('svg title');
    const said = tidy(by.map(b => b.textContent).join(' ')) || tidy(picture && picture.alt) || tidy(title && title.textContent) || tidy(e.getAttribute('data-testid'));
    const mark = Symbol.for('changeview'); return said || 'unnamed ' + (e[mark] ??= window[mark] = (window[mark] ?? 0) + 1); };"""

# Parts of many sites are web components: a page inside an element, which the usual ways of searching a page do not enter
DEEP = r"""const up = e => e.assignedSlot || e.parentElement || e.getRootNode().host || null;
  const within = (a, b) => { for (let p = b; p; p = up(p)) if (p === a) return true; return false; };
  const topAt = (x, y) => { let t = document.elementFromPoint(x, y); while (t && t.shadowRoot) { const n = t.shadowRoot.elementFromPoint(x, y); if (!n || n === t) break; t = n; } return t; };
  const roots = [document], hosts = new Set(); for (let k = 0; k < roots.length; k++) for (const e of roots[k].querySelectorAll('*')) if (e.shadowRoot) { roots.push(e.shadowRoot); for (let p = e; p && !hosts.has(p); p = up(p)) hosts.add(p); }
  const every = css => roots.length === 1 ? [...document.querySelectorAll(css)] : roots.flatMap(r => [...r.querySelectorAll(css)]);
  const kids = e => e.shadowRoot ? [...e.shadowRoot.childNodes] : e.tagName.toUpperCase() === 'SLOT' && e.assignedNodes().length ? e.assignedNodes() : [...e.childNodes];
  const flat = e => e.nodeType === 3 ? e.data : e.nodeType !== 1 || /^(STYLE|SCRIPT|TEMPLATE)$/.test(e.tagName.toUpperCase()) || getComputedStyle(e).display === 'none' ? '' : kids(e).map(flat).join(' ');
  const said = e => hosts.has(e) || roots.length > 1 && (e.tagName.toUpperCase() === 'SLOT' || e.querySelector('slot')) ? flat(e) : e.innerText ?? '';
  const drawn = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility === 'visible' && +s.opacity > 0.05; };
  const stand = e => { const own = e.getBoundingClientRect(), choice = e.type === 'checkbox' || e.type === 'radio';
    if (drawn(e) && !(choice && (own.right < 1 || own.left > innerWidth))) return e; if (e.labels && e.labels[0] && drawn(e.labels[0])) return e.labels[0];      // a site that draws its own box or dot hides the real one
    if (choice) for (let p = up(e), k = 0; p && k < 3; p = up(p), k++) if (drawn(p)) return p.getBoundingClientRect().height < 200 ? p : null; return null; };"""

CONTROLS = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=""],[contenteditable=true],[role=button],[role=link],[role=option],[role=tab],[role=checkbox],[role=radio],[role=switch],[role=combobox],[role=textbox],[role=menuitem],[onclick]'

READ = r"""(() => {
  DEEP
  SECRET
  const book = window[Symbol.for('changeview numbers')] ??= [], own = Symbol.for('changeview number');
  const number = e => { if (e[own] === undefined) { e[own] = book.length + 1; book.push(new WeakRef(e)); } return e[own]; };
  const out = [], W = innerWidth, H = innerHeight, CONTROL = '[contenteditable=""],[contenteditable=true],a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=option],[role=tab],[role=checkbox],[role=menuitem],[role=link],[role=radio],[role=switch],[role=combobox],[role=textbox],[onclick]';
  const words = e => said(e).replace(/\s+/g, ' ').trim();
  HINT
  const visible = e => { let {left, top, right, bottom} = e.getBoundingClientRect();        // a drawing can be larger than the window it slides behind
    for (let p = up(e); p && p !== document.body && p !== document.documentElement; p = up(p)) { if (getComputedStyle(p).overflowX === 'visible') continue;
      const r = p.getBoundingClientRect(); left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom); }
    return {left, top, right, bottom, width: right - left, height: bottom - top}; };
  let most = 400; let still = false;         // inside something that stays in place while the page scrolls
  const add = (e, kind, name, extra = '', box = null, wide = null) => {
    const boxed = e.tagName.toUpperCase() === 'TR' && e.cells[0] || e; if (boxed.checkVisibility && !boxed.checkVisibility()) return;        // inside something that is folded up
    const b = box || e.getBoundingClientRect(); if (b.width < 2 || b.height < 2 || b.right < 1 || b.left > W - 1) return;
    let off = b.bottom < 1 || b.top > H - 1; const mx = b.left + b.width / 2, my = b.top + b.height / 2;
    for (let p = up(e); p && !off && p !== document.body; p = up(p)) { if (!/auto|scroll/.test(getComputedStyle(p).overflowY)) continue; const q = p.getBoundingClientRect(); if (my < q.top || my > q.bottom) off = true; }
    if (out.length > 4000) return;
    const s = getComputedStyle(e); if (s.visibility !== 'visible' || +s.opacity < 0.05) return;
    // The box of a link that goes on in the next line has other things in it: look at its largest piece that is in view
    const parts = box ? [] : [...e.getClientRects()].filter(r => r.width > 1 && r.height > 1 && r.bottom > 0 && r.top < H && r.right > 0 && r.left < W), c = parts.length > 1 ? parts.reduce((a, r) => r.width * r.height > a.width * a.height ? r : a) : b;
    const x = Math.min(W - 1, Math.max(0, c.left + c.width / 2)), y = Math.min(H - 1, Math.max(0, c.top + c.height / 2)), top = topAt(x, y);
    if (!off && top && !within(e, top) && !within(top, e) && !(e.labels && [...e.labels].some(l => within(l, top)))) return;
    const w = wide || b; out.push({off, kind, name: name.length > most ? name.slice(0, 398) + ' \u2026' : name, extra, x, y, still, box: [w.left, w.top, w.width ?? w.right - w.left, w.height ?? w.bottom - w.top]}); };
  const labelled = l => { const c = l.cloneNode(true); for (const x of c.querySelectorAll('select,textarea')) x.remove(); return c.textContent.replace(/\s+/g, ' ').trim(); };
  const state = e => { const s = []; const t = e.type; if (e.isContentEditable) s.push(secretly(e) ? '= (hidden)' : '= "' + words(e).slice(0, 200) + '"');
    if (t === 'checkbox' || t === 'radio') s.push(e.checked ? 'checked' : 'not checked'); else if (e.tagName.toUpperCase() === 'SELECT') s.push('= ' + (e.selectedOptions[0]?.text ?? '')); else if ('value' in e && e.tagName.toUpperCase() !== 'BUTTON' && e.tagName.toUpperCase() !== 'LI' && t !== 'submit' && t !== 'button') s.push(secretly(e) ? (e.value ? '= (hidden)' : '= empty') : e.value ? '= "' + e.value.slice(0, 200) + '"' : '= empty');
    for (const a of ['pressed', 'expanded', 'selected', 'checked', 'current']) { const v = e.getAttribute('aria-' + a); if (v !== null && v !== 'false') s.push(a); }
    if (e.tagName.toUpperCase() === 'SUMMARY' && e.parentElement?.open) s.push('expanded'); if (e.disabled) s.push('disabled'); if (e === e.getRootNode().activeElement && 'value' in e && !['checkbox', 'radio'].includes(t) && e.tagName.toUpperCase() !== 'BUTTON') s.push('has the cursor'); return s.join(', '); };
  // A row in one line. A link or button in it is put in [ ], and is not listed again
  const row = e => { const listed = [], mark = NUMBER_ROWS ? a => ' #' + number(a) : () => ''; const cells = [...e.cells].map(c => { const inside = [...c.querySelectorAll(CONTROL)]; let w = words(c);
      if (inside.some(i => !/^(A|BUTTON)$/.test(i.tagName.toUpperCase()) || i.getAttribute('aria-label') || state(i))) { listed.push(...inside); return inside.length === 1 && words(inside[0]) === w ? '' : inside.some(i => /^(INPUT|SELECT|TEXTAREA)$/.test(i.tagName.toUpperCase())) ? '' : w; }
      let from = 0; for (const a of inside) { const l = words(a), k = l ? w.indexOf(l, from) : -1; if (k < 0) { listed.push(a); continue; } if (l[0] === '[') { from = k + l.length; continue; }
        const m = mark(a); w = w.slice(0, k) + '[' + l + m + ']' + w.slice(k + l.length); from = k + l.length + m.length + 2; } return w; }); while (cells.length && !cells[cells.length - 1]) cells.pop(); return [cells, listed]; };
  // Words and plain links that run on in a sentence stay in it, a link in [ ] as in a row. null: this has to stand on a line of its own
  const inline = e => { const t = e.tagName.toUpperCase(), s = getComputedStyle(e); if (t === 'BR' || s.display === 'none') return ' '; if (!/^(inline|contents)$/.test(s.display) || hosts.has(e) || t === 'SLOT' || s.visibility !== 'visible' || /fixed|sticky|absolute/.test(s.position)) return null;
    if (e.matches(CONTROL)) { const w = words(e); return t !== 'A' || !w || w.length > 110 || e.getAttribute('role') || e.getAttribute('aria-label') || state(e) || e.querySelector(CONTROL + ',canvas,img,video,svg') ? null : w[0] === '[' ? w : '[' + w + (NUMBER_ROWS ? ' #' + number(e) : '') + ']'; }
    if (/^(CANVAS|IMG|VIDEO|SVG|IFRAME|LABEL|STYLE|SCRIPT)$/.test(t)) return null; let w = ''; for (const n of kids(e)) { const p = n.nodeType === 3 ? n.data : n.nodeType === 1 ? inline(n) : ''; if (p === null) return null; w += p; } return w; };
  const walk = e => { const was = still, s = getComputedStyle(e); if (s.display === 'none') return; if (/fixed|sticky/.test(s.position)) still = true; step(e); still = was; };
  const step = e => {
    if (e.matches(CONTROL) && !(e.getAttribute('role') === 'combobox' && e.querySelector('input'))) { const t = e.tagName.toUpperCase(), k = e.getAttribute('role') || (e.isContentEditable ? 'field' : t === 'A' ? 'link' : t === 'INPUT' ? ({checkbox: 'checkbox', radio: 'radio', submit: 'button', button: 'button'}[e.type] || 'field') : t === 'TEXTAREA' ? 'field' : t === 'SELECT' ? 'menu' : t === 'BUTTON' ? 'button' : 'clickable');
      const label = e.labels && e.labels[0], on = stand(e) || e, box = on !== e ? on.getBoundingClientRect() : null, own = e.getBoundingClientRect(), wide = box && own.width > 1 && own.right > 0 && own.left < W ? {left: Math.min(own.left, box.left), top: Math.min(own.top, box.top), right: Math.max(own.right, box.right), bottom: Math.max(own.bottom, box.bottom)} : null;
      const had = out.length; add(on, k, e.getAttribute('aria-label') || (label && labelled(label)) || (e.isContentEditable ? e.title || hint(e) : '') || (['INPUT', 'TEXTAREA', 'SELECT'].includes(t) ? e.placeholder || (['submit', 'button'].includes(e.type) ? e.value : '') || e.name || '' : words(e)) || (on !== e ? words(on) : '') || e.title || hint(e), state(e), box, wide); if (out.length > had) out[had].n = number(e); return; }
    if (['CANVAS', 'IMG', 'VIDEO', 'SVG', 'svg', 'IFRAME'].includes(e.tagName.toUpperCase())) { const b = e.getBoundingClientRect(); if (b.width * b.height > 1500) add(e, 'drawing', e.getAttribute('aria-label') || e.alt || '', '', visible(e)); return; }
    if (e.tagName.toUpperCase() === 'TR' && !e.querySelector('table')) { const [cells, listed] = row(e), first = e.cells[0]; if (cells.length) { let box = null; if (first && e.getBoundingClientRect().height < 2) { const a = first.getBoundingClientRect(), z = [...e.cells].map(c => c.getBoundingClientRect()).filter(r => r.width > 1).pop() || a;      // laid out as a grid, a row has no size of its own
        box = {left: a.left, top: a.top, right: z.right, bottom: a.bottom, width: z.right - a.left, height: a.height}; }
      add(e, 'row', cells.join(' | '), '', box); } for (const c of listed) walk(c); return; }
    if (/^H[1-6]$/.test(e.tagName.toUpperCase()) && words(e)) { const all = words(e), inside = [...e.querySelectorAll(CONTROL)], self = inside.find(i => words(i) === all);      // one heading, not a link that looks like all others
      add(e, 'heading', all, self && self.tagName.toUpperCase() === 'A' && !(self.getAttribute('href') || '').startsWith('#') ? 'link' : ''); for (const c of inside) if (c !== self) walk(c); return; }
    if (e.tagName.toUpperCase() === 'LABEL' && e.control) { for (const c of e.querySelectorAll(CONTROL)) walk(c); return; }
    const inside = hosts.has(e) || e.tagName.toUpperCase() === 'SLOT' || e.querySelector(CONTROL + ',canvas,img,video,svg,table,tr,div,p,li,section,h1,h2,h3' + (roots.length > 1 ? ',slot' : ''));
    if (!inside) { const w = words(e); if (w) add(e, /^H\d$/.test(e.tagName.toUpperCase()) ? 'heading' : 'text', w); return; }
    const all = kids(e), own = all.filter(n => n.nodeType === 3 && n.data.trim()), put = new Set(); if (own.length) { const r = document.createRange(); r.selectNode(own[0]);
      let line = '', plain = 0; for (const n of all) { if (plain >= 400) { line += ' \u2026'; break; }        // only the page's own words count for the limit, so links take no room from them
        const w = (n.nodeType === 3 ? n.data : n.nodeType === 1 ? inline(n) : '')?.replace(/\s+/g, ' '); if (w == null || n.nodeType === 1 && (w.length > 400 || line.length + w.length > 1100)) { line += ' '; continue; }
        if (n.nodeType === 1) { line += w; put.add(n); continue; } line += w.length > 400 - plain ? w.slice(0, 400 - plain) : w; plain += w.length; if (plain > 400 && n === own[own.length - 1]) line += ' \u2026'; }
      const had = out.length; most = 1590; add(e, 'text', line.replace(/\s+/g, ' ').trim(), '', r.getBoundingClientRect()); most = 400; if (out.length === had) put.clear(); }
    for (const c of all) if (c.nodeType === 1 && !put.has(c)) walk(c); };
  walk(document.body);
  let on = document.activeElement; while (on?.shadowRoot?.activeElement) on = on.shadowRoot.activeElement;
  const ring = on && on !== document.body && /^(BUTTON|A|SUMMARY)$/.test(on.tagName.toUpperCase()) ? on.getBoundingClientRect() : null;      // browsers draw an outline around it
  return {items: out, focus: ring && [ring.left, ring.top, ring.width, ring.height], width: W, below: Math.round(document.documentElement.scrollHeight - H - scrollY), status: (performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0, loaded: performance.timeOrigin, above: Math.round(scrollY)};
})()""".replace("DEEP", DEEP).replace("HINT", HINT).replace("SECRET", SECRET)

FIND = r"""((name, near, value, which, number) => {
  DEEP
  // The marks that the list puts in a row, [ ] and |, may be copied along with a name
  const n = s => (s ?? '').replace(/[\[\]|]/g, ' ').replace(/["“”]/g, "'").replace(/\s+/g, ' ').trim().toLowerCase(), wanted = n(name).replace(/(\.\.\.|…)$/, '').trim() || n(name), by = n(near), W = innerWidth, H = innerHeight;
  const CONTROL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=""],[contenteditable=true],[role=button],[role=link],[role=option],[role=tab],[role=checkbox],[role=radio],[role=switch],[role=combobox],[role=textbox],[role=menuitem],[onclick]';
  const FIELD = 'input:not([type=submit]):not([type=button]):not([type=hidden]),select,textarea,[contenteditable=""],[contenteditable=true],[role=combobox],[role=textbox],[role=checkbox],[role=radio],[role=switch]';
  const label = e => e.labels && e.labels[0], tag = e => e.tagName.toUpperCase(), typed = e => ['INPUT', 'TEXTAREA', 'SELECT'].includes(tag(e));
  HINT
  const names = e => { const all = [e.getAttribute('aria-label'), label(e) && label(e).innerText, typed(e) ? e.placeholder : e.isContentEditable ? '' : said(e), ['submit', 'button'].includes(e.type) ? e.value : '', e.title, e.name, e.alt].map(n).filter(Boolean); return all.length || !e.matches(CONTROL) ? all : [n(hint(e))]; };
  const part = new RegExp('(^|[^\\p{L}\\p{N}])' + wanted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'u');      // from the start of a word: "search" is not in "research"
  const score = list => Math.max(0, ...list.map(s => s === wanted ? 3 : /^unnamed \d+$/.test(wanted) ? 0 : s.startsWith(wanted) ? 2 : part.test(s) ? 1 : 0));
  const pick = all => { const s = all.map(e => [e, score(names(e))]).filter(p => p[1] && stand(p[0])), best = Math.max(0, ...s.map(p => p[1])); return s.filter(p => p[1] === best).map(p => p[0]); };
  let found = value !== null ? pick(every(FIELD)) : which === -1 ? pick(every('h1,h2,h3,h4,h5,h6,[role=heading]')).slice(0, 1) : [];      // -1: a place to read
  if (number) { const e = window[Symbol.for('changeview numbers')]?.[number - 1]?.deref(); if (!e || !e.isConnected || !stand(e)) return {problem: `#${number} is no longer on the page`, retry: true}; found = [e]; name = '#' + number; }
  if (!found.length) found = pick(every(CONTROL));
  if (!found.length && value === null) found = pick(every('*').filter(e => !/^(HEAD|TITLE|STYLE|SCRIPT|NOSCRIPT|TEMPLATE)$/.test(e.tagName.toUpperCase()) && [...e.childNodes].some(c => c.nodeType === 3 && c.data.trim())));
  found = found.filter(e => !found.some(o => o !== e && within(e, o)));
  if (by && found.length) {
    const size = e => { for (let p = up(e); p; p = up(p)) { const t = n(said(p)); if (t.includes(by)) return t.length; } return Infinity; };
    const s = found.map(e => [e, size(e)]), least = Math.min(...s.map(p => p[1]));
    if (least === Infinity) return {problem: `nothing called "${name}" is near "${near}"`};
    found = s.filter(p => p[1] === least).map(p => p[0]); }
  if (!found.length) { const parts = wanted.split(/[^\p{L}\p{N}]+/u).filter(w => w.length > 3), like = [];
    for (const e of every(value !== null ? FIELD : CONTROL)) { if (like.length > 4) break; const own = names(e)[0]; if (own && own.length < 80 && parts.some(w => own.includes(w)) && stand(e) && !like.includes(own)) like.push(own); }
    return {problem: `nothing on the page is called "${name}"` + (like.length ? '. There is: ' + like.map(s => `"${s}"`).join(', ') : ''), retry: true}; }
  if (found.length > 1 && value === null && found.every(e => e.tagName.toUpperCase() === 'A' && e.href && e.href === found[0].href)) found = [found[0]];      // the picture and the title of one card
  if (found.length > 1 && which >= 1 && which <= found.length) found = [found[which - 1]];
  if (found.length > 1) { const around = e => { let p = up(e); while (p && n(said(p)).length <= n(said(e)).length + 2) p = up(p); return (p ? said(p) : '').replace(/\s+/g, ' ').trim().slice(0, 50); };
    const where = e => { const r = stand(e).getBoundingClientRect(); return r.bottom < 1 ? 'above what is in view' : r.top > H - 1 ? 'below what is in view' : 'in view'; };
    return {problem: `${found.length} things are called "${name}". Give "near" as well, a text next to the right one, or "which", its number: ` + found.slice(0, 8).map((e, k) => `${k + 1} ${where(e)}, near "${around(e)}"`).join('; ')}; }
  const e = found[0], target = stand(e), type = (e.type || '').toLowerCase(), role = e.getAttribute('role');
  // A link that goes on in the next line has a box with other things in it: its largest piece is where to click
  const spot = () => { const all = [...target.getClientRects()].filter(r => r.width > 1 && r.height > 1); return all.length > 1 ? all.reduce((a, b) => b.width * b.height > a.width * a.height ? b : a) : target.getBoundingClientRect(); };
  const hit = () => { const r = spot(), x = r.left + r.width / 2, y = r.top + r.height / 2, t = topAt(x, y); return r.top >= 0 && r.bottom <= H && x >= 0 && x <= W && t && (within(target, t) || within(t, target)); };
  const scrolled = !hit(); if (scrolled) target.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
  if (!hit() && e.focus) { const b = target.getBoundingClientRect(); if (b.right < 1 || b.bottom < 1 || b.left > W || b.top > H) e.focus({preventScroll: true}); }      // a link that shows only once it is reached
  const r = spot(), at = {x: Math.min(W - 1, Math.max(0, r.left + r.width / 2)), y: Math.min(H - 1, Math.max(0, r.top + r.height / 2)), scrolled}; { const t = topAt(at.x, at.y); at.covered = r.right < 1 || r.bottom < 1 || r.left > W - 1 || r.top > H - 1 || !(t && (within(target, t) || within(t, target))); }
  if (e.disabled) return {problem: `"${name}" is disabled`};
  if (value === null) return at;
  GIVE
  const given = give(e, value); if (given) return given.problem ? {problem: `"${name}" ${given.problem}`} : given;
  if (['checkbox', 'radio'].includes(type) || ['checkbox', 'radio', 'switch'].includes(role)) { const on = !/^(off|no|false|unchecked|not checked|0)$/.test(n(value)), is = 'checked' in e ? e.checked : e.getAttribute('aria-checked') === 'true';
    return on === is ? {done: true} : {...at, press: true}; }
  if (typed(e) || e.isContentEditable) { e.focus(); if (e.select) e.select(); else getSelection().selectAllChildren(e); return {type: true, scrolled, list: role === 'combobox' || !!e.getAttribute('aria-autocomplete')}; }
  return {...at, press: true, open: true};
})""".replace("DEEP", DEEP).replace("HINT", HINT).replace("GIVE", GIVE)


# Only in the checking mode. Many apps have things to click that do not say so: no address, no role, often only an icon. They show a hand
# under the pointer. Those get a mark, and are then listed and found like all other controls. Sliders are listed too
MARKED = "[data-changeview-press]"
MARK = "(() => {" + DEEP + r"""
  const CONTROL = 'CONTROLS', MORE = '[role=slider],[role=spinbutton],[role=treeitem],[role=menuitemcheckbox],[role=menuitemradio]', name = 'data-changeview-press';
  for (const e of every('body *').slice(0, 12000)) { const was = e.hasAttribute(name); let is = false;
    if (!e.matches(CONTROL) && !/^(LABEL|OPTION|HTML|BODY|IFRAME)$/.test(e.tagName.toUpperCase()) && !(e instanceof SVGElement)) { const p = up(e);
      is = e.matches(MORE) || getComputedStyle(e).cursor === 'pointer' && !(p && getComputedStyle(p).cursor === 'pointer') && !e.closest(CONTROL) && !e.closest('label') && !e.querySelector(CONTROL) && drawn(e); }
    if (is !== was) is ? e.setAttribute(name, '') : e.removeAttribute(name); } })()""".replace("CONTROLS", CONTROLS)
ASIDE = r"""const aside = (e, name) => { const role = e.getAttribute('role'), cls = c => typeof c.className === 'string' ? c.className : c.getAttribute('class') || '';
    if (role === 'slider') return '= ' + (e.getAttribute('aria-valuenow') ?? '?') + ' (' + (e.getAttribute('aria-valuemin') ?? 0) + ' to ' + (e.getAttribute('aria-valuemax') ?? 100) + ')';
    if (!/^unnamed \d+$/.test(name)) return ''; const icon = [e, ...e.querySelectorAll('*')].slice(0, 6).map(c => (cls(c).match(/(?:^|\s)(?:fa|bi|mdi|icon|glyphicon|lucide|ti|ri|ph)-(?!solid|regular|fw|lg|sm|xs|\dx)([a-z][a-z-]+)/) || [])[1] || (c.getAttribute('href') || '').split('#')[1]).find(Boolean);
    const said = [e.id, e.getAttribute('data-test'), icon].filter(Boolean)[0]; return said ? '(code: ' + said.replace(/[^\p{L}\p{N} _.:-]/gu, '').slice(0, 40) + ')' : ''; };
  // Words under something that shows nothing itself can still be read
  const hides = (t, e) => { for (let p = t; p && !within(p, e); p = up(p)) { const s = getComputedStyle(p); if (s.backgroundImage !== 'none' || !/^transparent$|, 0\)$/.test(s.backgroundColor) || /^(IMG|VIDEO|CANVAS|IFRAME)$/.test(p.tagName.toUpperCase())) return true; } return false; };
  let still = false;"""


def for_checking(script: str) -> str:
    """READ or FIND with the marked things too. What has no name is listed with what the code calls it."""
    for old, new in (("[onclick]'", f"[onclick],{MARKED}'"), ("let still = false;", ASIDE),
                     ("if (out.length > had) out[had].n = number(e);", "if (out.length > had) { out[had].n = number(e); const more = aside(e, out[had].name); "
                                                                       "if (more[0] === '=') out[had].extra = [more, out[had].extra].filter(Boolean).join(', '); else out[had].aside = more; }"),
                     ("[...e.labels].some(l => within(l, top)))) return;", "[...e.labels].some(l => within(l, top))) && (kind !== 'text' || hides(top, e))) return;"),
                     ("const e = found[0], target", "const e = window[Symbol.for('changeview found')] = found[0], target")):
        script = script.replace(old, new)
    return script


CAN_TYPE = """(() => { let e = document.activeElement; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  return !!e && (e.isContentEditable || e.tagName.toUpperCase() === 'TEXTAREA' || e.tagName.toUpperCase() === 'IFRAME' || e.tagName.toUpperCase() === 'INPUT' && !/^(button|submit|checkbox|radio|file|image|reset|range|color)$/.test(e.type) && !e.readOnly && !e.disabled); })()"""


CALM = """(() => { const b = document.body, busy = [...document.querySelectorAll('[aria-busy=true],[role=progressbar],progress:not([value])')].some(e => e.checkVisibility ? e.checkVisibility() : true);
  return [location.href, document.readyState, document.getElementsByTagName('*').length, (b?.innerText ?? '').length, scrollY, busy].join(' '); })()"""
HAS_TEXT = r"""(wanted => { const n = s => s.replace(/["“”]/g, "'").replace(/\s+/g, ' ').toLowerCase(), roots = [document.body ?? document];
  for (let k = 0; k < roots.length; k++) { if (n(roots[k].innerText ?? [...roots[k].children].map(c => c.innerText ?? '').join(' ')).includes(n(wanted).trim())) return true;
    for (const e of roots[k].querySelectorAll('*')) if (e.shadowRoot) roots.push(e.shadowRoot); } return false; })"""


def ask_again(link, script: str, whole: bool = False):
    """None while one page is being replaced by the next."""
    try:
        return link._run(script, whole=True) if whole else link._run(script)
    except (LinkLost, NoAnswer):
        raise
    except BrowserProblem:
        return None


def until_still(link, most: float, quiet: float = 0.4) -> bool:
    """Wait until the page is loaded and nothing on it has changed for a moment, but not longer than `most` seconds."""
    began = since = time.monotonic()
    last = ask_again(link, CALM, True)
    while time.monotonic() - began < most:
        if last and " complete " in last and not last.endswith("true") and calm.sure(link) and ask_again(link, CALM, True) == last:
            return True
        link.listen(0.05 if getattr(link, "signs", None) else 0.1)
        now = ask_again(link, CALM, True)
        if now is None or now != last or " complete " not in now or now.endswith("true"):
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= quiet:
            return True
    return False


# While the AI waits, messages can come and go that no later look would find. The page notes them, for at most 90 seconds.
# Only text that shows is noted, never what is typed into a field. A clock is left out: many texts that differ only in their numbers
NOTE = r"""(() => { const K = Symbol.for('changeview notes'), w = window; if (w[K]) return; const plain = t => (t || '').replace(/\s+/g, ' ').trim(), fits = t => t.length > 1 && t.length <= 160;
  const lines = () => new Set((document.body?.innerText || '').split('\n').map(plain)), st = w[K] = {was: [...lines()].filter(fits), came: new Set(), lines, began: performance.now(), spent: 0};
  const add = n => { let e = n.nodeType === 1 ? n : n.parentElement; if (!e || e.closest('input,textarea,select,script,style,noscript,[contenteditable]')) return;
    while (e.parentElement && e !== document.body && getComputedStyle(e).display.startsWith('inline')) e = e.parentElement;
    if (e === document.body || (e.textContent || '').length > 400 || !e.checkVisibility({opacityProperty: true, visibilityProperty: true})) return;
    for (const t of (e.innerText || '').split('\n').map(plain)) if (fits(t)) st.came.add(t); };
  const look = new MutationObserver(all => { const t = performance.now(); if (t - st.began > 90000 || st.spent > 500 || st.came.size > 300) return look.disconnect();
    const some = new Set(); for (const m of all) { some.add(m.target); for (const n of m.addedNodes) some.add(n); if (some.size > 60) break; } some.forEach(add); st.spent += performance.now() - t; });
  look.observe(document.documentElement, {subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['class', 'style', 'hidden']}); st.off = () => { look.disconnect(); delete w[K]; }; })()"""
NOTED = r"""(() => { const st = window[Symbol.for('changeview notes')]; if (!st) return null; const now = st.lines(), gone = t => !now.has(t); let came = [...st.came].filter(gone);
  came = came.filter((t, i) => !came.some((o, j) => j > i && o.startsWith(t)) && ![...now].some(o => o.startsWith(t)));
  const like = t => t.replace(/\d+/g, '0'), many = {}; came.forEach(t => many[like(t)] = (many[like(t)] || 0) + 1);
  const ticks = new Set([...now].map(like)), got = {came: came.filter(t => many[like(t)] < 4), was: st.was.filter(t => gone(t) && !st.came.has(t) && !(/\d/.test(t) && ticks.has(like(t))))}; st.off(); return got; })()"""


def came_and_went(link, known: set[str], go_on: bool) -> list[str]:
    """What showed while the AI waited and is gone again. `known` is what it was already told."""
    try:
        got = link._run(NOTED)
        if go_on:                              # also what comes while the AI thinks about its next step
            link._run(NOTE)
    except (LinkLost, NoAnswer):
        raise
    except BrowserProblem:                     # the next page is just coming
        return []
    if not got:
        return []
    before = [t for t in got["was"] if t not in known]
    texts = (before if len(before) <= 3 else []) + got["came"]
    if not texts:
        return []
    return ["Came and went meanwhile: " + "; ".join(f'"{t}"' for t in texts[:10]) + (f" and {len(texts) - 10} more" if len(texts) > 10 else "")]


def until_text(link, wanted: str, most: float) -> None:
    began = time.monotonic()
    while not ask_again(link, f"{HAS_TEXT}({json.dumps(wanted)})"):
        if time.monotonic() - began > most:
            raise BrowserProblem(f"{wanted!r} did not appear within {most:.0f} seconds")
        link.listen(0.2)


def marked(link, script: str) -> str:
    """The script as it is, except in the checking mode."""
    if not getattr(link, "checking", False):
        return script
    ask_again(link, MARK)
    return for_checking(script)


def number_all() -> bool:
    """A number for every control, or (the default, which was tested) only for those that their name does not tell apart."""
    return os.environ.get("CHANGEVIEW_NUMBERS") == "all"


def read_page(link, picture_width: int, scale: float) -> dict:
    """The page's text and controls from top to bottom, with positions in small-picture pixels."""
    for left in range(8, -1, -1):
        try:
            script = READ.replace("NUMBER_ROWS", "true" if number_all() else "false")
            got = link._run(marked(link, script))
            break
        except (LinkLost, NoAnswer):
            raise
        except BrowserProblem:                 # the next page is just coming and has no body yet
            if not left:
                raise
            link.listen(0.25)
    page = got or {"items": [], "width": picture_width, "below": 0, "above": 0}
    k = picture_width / page["width"] / scale
    for i in page["items"]:
        i["name"], i["extra"] = i["name"][:MOST_NAME * 4 if i["kind"] == "text" else MOST_NAME], i["extra"][:MOST_STATE]
        i["x"], i["y"], i["box"] = round(i["x"] * k), round(i["y"] * k), [v * k for v in i["box"]]
    page["focus"] = page.get("focus") and [v * k for v in page["focus"]]
    page["below"], page["above"] = round(page["below"] * k), round(page["above"] * k)
    return page


def find(link, name: str, near: str = "", value: str | None = None, which: int = 0, number: int = 0) -> dict:
    """Where a named thing is, after bringing it into view. Waits a moment for one that is only just appearing."""
    ask = f"{marked(link, FIND)}({json.dumps(name)}, {json.dumps(near)}, {json.dumps(value)}, {json.dumps(which)}, {number:d})"
    if link.home:                              # checked in the same moment as the search, because pages can change between two steps
        moved = json.dumps(OTHER_SITE.format("SITE"))
        ask = f"({json.dumps(same_site(link.home))}.includes(location.origin) ? {ask} : {{problem: {moved}.replace('SITE', location.origin)}})"
    began, tries, still = time.monotonic(), 0, False
    while True:                                # as long as the page is still coming, the thing may be too
        got, tries = link._run(ask) or {"problem": "the page did not answer"}, tries + 1
        if not got.get("retry") or still or time.monotonic() - began > 10:
            break
        link.listen(0.25)
        still = tries > 1 and until_still(link, 1.0)          # then one last look, for what came just before
    if "problem" in got:
        raise BrowserProblem(got["problem"])
    scrolled = got.get("scrolled")
    for _ in range(8 if scrolled and "x" in got and value is None else 0):      # what loads on the way can push it on, so look until it stands still
        link.listen(0.08)
        again = link._run(ask) or {}
        if "x" not in again or abs(again["x"] - got["x"]) < 2 and abs(again["y"] - got["y"]) < 2:
            break
        got = again
    got["scrolled"] = scrolled
    link.scrolled = getattr(link, "scrolled", False) or bool(got.get("scrolled"))
    return got


def fill(hands, name: str, near: str, value: str, which: int = 0, number: int = 0) -> None:
    """Put a value into a named field, whatever kind of field it is."""
    link = hands.link
    got = find(link, name, near, value, which, number)
    if got.get("press"):
        hands._click(got["x"], got["y"])
        if got.get("open"):                    # a button that opens a list
            link.listen(0.3)
            if link._run(CAN_TYPE):            # or a box to type in, such as a search
                hands._write(value)
                return
            try:
                choice = find(link, value)
            except BrowserProblem as problem:
                raise BrowserProblem(f'"{name}" was clicked, but it is not a field, and then {problem}') from problem
            hands._click(choice["x"], choice["y"])
    elif got.get("type"):
        if value:
            hands._write(value)
        else:
            hands._key("delete")
        if got.get("list"):
            link.listen(0.3)
            try:
                choice = find(link, value)
                hands._click(choice["x"], choice["y"])
            except BrowserProblem:
                pass                           # no list came up, so the typed text stands
