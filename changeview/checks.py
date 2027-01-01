"""The checking mode: for finding what is wrong with a website or app. Started with `changeview mcp --web --check`.

It is the web mode with three additions. Every step says what it did, also when that was nothing. What a program can measure for certain
is said as a fact, once, at the step where it is news. And what was noted, with what was never tried, can be asked for once more before
reporting. A program can not know what a page is meant to do, so nothing here is a verdict. A wrong fact is worse than none, so whatever
is not certain is left out. The ordinary web mode does not run any of this.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import Counter
from urllib.parse import unquote, urlsplit

import cv2
import numpy as np

from . import calm
from .browser import BrowserProblem, LinkLost, NoAnswer
from .control import CONTRAST, SECRET
from .page import CONTROLS, DEEP, MARKED, ask_again, find, read_page, until_still
from .web import NAMELESS, NOTHING, WebHands, WebStep

CHECKING = """
- Checking mode: find what does not do what it should. After "->" each step says what it did, so send many steps in one call, without "look" steps.
- "Measured" lines are facts, not verdicts. Compare each result with the words on the control: where a link leads, how a list is sorted,
  what a search (try two words too) or a filter leaves over, whether numbers add up.
- After the first look, use try_controls once on each page with a list: it tries all its choices, filters and searches for you. Read its lines
  closely, do not repeat them. Then test what it leaves out, 10 to 20 steps in one call: forms with wrong and right values, dialogs, buttons, menus.
- After saving, changing and removing an entry, compare every number, badge and list on the page. Make two entries, the later one first, and one twice, in other capitals.
- Dates in a date field look the way this browser is set up; that is no fault of the page.
- Use one of every kind of control, also "unnamed" ones, and do what "To try" says. Not what sends, pays or deletes something for real.
- When done, use findings once: it repeats what was noted and names what is left to try."""

MOST_WAIT = 5.0         # seconds for the website to answer what a step asked of it
SURE_AFTER = 1.0        # seconds without any change before saying that nothing changed
MOST_FACTS = 10         # in one answer
MOST_HOVER = 30         # controls looked at as if the mouse were over them, in one go
LEAST_CONTRAST = 3      # to 1. Below this, text of any size is too faint by the usual rules for web pages (WCAG)
SAME_SITE_TYPES = {"XHR", "Fetch", "Document"}

# ---- in the page ---------------------------------------------------------
TOOLS = DEEP + r"""
  const CONTROL = 'CONTROLS', MORE = CONTROL + ',MARKED';
  const book = window[Symbol.for('changeview numbers')] ??= [], own = Symbol.for('changeview number');
  const number = e => { if (e[own] === undefined) { e[own] = book.length + 1; book.push(new WeakRef(e)); } return e[own]; };
  const tidy = s => (s ?? '').replace(/\s+/g, ' ').trim(), tag = e => e.tagName.toUpperCase();
  const cls = e => typeof e.className === 'string' ? e.className : e.getAttribute('class') || '';
  const step = e => tag(e) + (tag(e) === 'TD' || tag(e) === 'TH' ? e.cellIndex : '.' + (e.getAttribute('data-test') || e.getAttribute('data-testid') || e.getAttribute('itemprop') || !/^H\d$/.test(tag(e)) && cls(e).trim().split(/\s+/)[0] || '').replace(/\d+/g, '0'));
  const path = (e, top, most = 9) => { const out = []; for (let p = e; p && p !== top && out.length < most; p = up(p)) out.push(step(p)); return out.reverse().join('/'); };
  const kin = (e, most = 5) => { const out = []; for (let p = e; p && out.length < most; p = up(p)) out.push(tag(p) + '.' + (cls(p).trim().split(/\s+/)[0] || '').replace(/\d+/g, '0')); return out.join('/'); };      // things of one kind stand in the same place
  const clip = e => { let {left, top, right, bottom} = e.getBoundingClientRect(); for (let p = up(e); p && p !== document.body && p !== document.documentElement; p = up(p)) { const s = getComputedStyle(p); if (s.overflowX === 'visible') continue;
    const r = p.getBoundingClientRect(); left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom); } return {left, top, right, bottom, width: right - left, height: bottom - top}; };
  const seen = e => !e.checkVisibility || e.checkVisibility({opacityProperty: true, visibilityProperty: true});
  // A label may stand around its field: the choices of a list and what is written in a text box are no part of its name
  const worded = (l, read = 'innerText') => { if (!l?.querySelector('select,textarea')) return l?.[read]; const c = l.cloneNode(true); for (const x of c.querySelectorAll('select,textarea')) x.remove(); return c.textContent; };
  const quote = s => '"' + s.replace(/"/g, '\u201d') + '"', letters = t => /[\p{L}\p{N}].*[\p{L}\p{N}]/u.test(t);
  SECRET
""".replace("CONTROLS", CONTROLS).replace("MARKED", MARKED).replace("SECRET", SECRET)

# The colors of a text and of what is behind it. Nothing is given where that is not certain: pictures, gradients, shadows, filters
INK = CONTRAST + r"""
  const pot = {}, rgba = c => pot[c] ??= parts(c) || (() => { try { const g = new OffscreenCanvas(1, 1).getContext('2d'); g.fillStyle = c; g.fillRect(0, 0, 1, 1); const d = g.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; } catch { return null; } })();
  const over = (a, b) => [0, 1, 2].map(i => a[i] * (a[3] ?? 1) + b[i] * (1 - (a[3] ?? 1)));
  const plainly = s => s.filter === 'none' && s.mixBlendMode === 'normal' && (s.backdropFilter ?? 'none') === 'none' && (s.maskImage ?? 'none') === 'none';
  const contrast = e => { const own = getComputedStyle(e); let fore = rgba(own.webkitTextFillColor || own.color), back = null; if (!fore || own.textShadow !== 'none') return null; fore = [fore[0], fore[1], fore[2], fore[3] ?? 1]; const veils = [];
    for (let p = e; p; p = up(p)) { const s = getComputedStyle(p); if (!plainly(s)) return null; if (back) { if (+s.opacity < 1) return null; continue; }
      if (s.backgroundImage !== 'none') return null; const c = rgba(s.backgroundColor), a = c ? c[3] ?? 1 : 0; if (!c) return null;
      if (+s.opacity < 1) { if (a || veils.length) return null; fore[3] *= +s.opacity; } if (a === 1) back = c; else if (a) veils.push(c); }
    if (!back) { const scheme = getComputedStyle(document.documentElement).colorScheme; if (/dark/.test(scheme) && (!/light/.test(scheme) || matchMedia('(prefers-color-scheme: dark)').matches)) return null; back = [255, 255, 255]; }
    for (const v of veils.reverse()) back = over(v, back); const [hi, lo] = [light(over(fore, back)), light(back)].sort((a, b) => b - a); return (hi + 0.05) / (lo + 0.05); };
  const off_ = e => !!e.closest('[disabled],[aria-disabled=true],[inert],[aria-hidden=true]') || !!e.closest('label')?.control?.disabled || /not-allowed/.test(getComputedStyle(e).cursor) || (() => { for (let p = e, k = 0; p && k < 4; p = up(p), k++) if (/disabled/i.test(cls(p))) return true; return false; })();
  const moving = () => document.getAnimations().filter(a => a.playState === 'running').map(a => a.effect?.target).filter(Boolean);
  // Whether the text can be seen in the picture of the tab, and if not, whether something loose could lie behind it
  const open_ = (e, b) => { if (b.left < 0 || b.top < 0 || b.right > innerWidth || b.bottom > innerHeight) return false; return [[.5, .5], [.1, .5], [.9, .5]].every(([x, y]) => { const t = topAt(b.left + b.width * x, b.top + b.height * y); return t && (within(e, t) || within(t, e)); }); };
  let loose_ = null; const loose = () => loose_ ??= every('body *').slice(0, 12000).filter(p => { if (/^(IMG|VIDEO|CANVAS|IFRAME|SVG|PICTURE|OBJECT|EMBED)$/.test(tag(p))) return true; const s = getComputedStyle(p); return /absolute|fixed/.test(s.position) || s.backgroundImage !== 'none' || s.transform !== 'none' || parseFloat(s.marginTop) < 0; });
  const extra = p => ['::before', '::after'].some(k => { const s = getComputedStyle(p, k); return s.content !== 'none' && s.content !== 'normal' && (/absolute|fixed/.test(s.position) || s.backgroundImage !== 'none'); });
  const bare = (e, b) => { for (let p = e, k = 0; p && k < 8; p = up(p), k++) if (extra(p)) return false;
    return !loose().some(p => { if (within(p, e) || within(e, p)) return false; const r = p.getBoundingClientRect(); return r.left < b.right && r.right > b.left && r.top < b.bottom && r.bottom > b.top; }); };
"""

CLEARS = re.compile(r"\b(clear|reset|start over|empty|zurücksetzen|leeren|effacer|réinitialiser|borrar|restablecer)\b", re.I)
LEFT = re.compile(r"\b(characters?|letters?|words?|left|remaining|of \d+|total|selected|chosen|zeichen|übrig|caractères|restants?|caracteres|restantes)\b|/ ?\d", re.I)
WORDS = "search|find|look ?up|filter|query|q|keywords?|suchen?|suchbegriff|finden|recherche|rechercher|chercher|buscar?|cerca|zoek|zoeken|søk|sök|szukaj"
SEARCHES = rf"/(^|[^\p{{L}}])({WORDS})(?!\p{{L}})/iu"
SEARCH_BUTTON = re.compile(rf"(?<![^\W\d_])({WORDS})(?![^\W\d_])", re.I)

# The control at a place, or the one that was found by its name last
WHO = "((x, y, named) => {" + TOOLS + r"""
  let e = typeof named === 'number' ? book[named - 1]?.deref() : named ? window[Symbol.for('changeview found')] : topAt(x, y); if (!e) return null;
  for (let p = e; p; p = up(p)) { if (p.matches(MORE)) { e = p; break; } if (tag(p) === 'LABEL' && p.control) { e = p.control; break; } }
  const around = []; for (let p = e; p; p = up(p)) if (p[own] !== undefined) around.push(p[own]);
  const got = {around, n: around[0] ?? 0, tag: tag(e), type: e.type || '', role: e.getAttribute('role') || '', control: e.matches(MORE), text: (tidy(said(e)) || tidy(e.getAttribute('aria-label')) || (/^(submit|button)$/.test(e.type) ? tidy(e.value) : '')).slice(0, 80), secret: 'value' in e && secretly(e)};
  // Only what calls itself a search is taken for one
  got.search = e.type === 'search' || got.role === 'searchbox' || !!e.closest('[role=search],search') || SEARCHES.test([e.name, e.id, e.placeholder, e.title, e.getAttribute('aria-label'), worded(e.labels?.[0])].map(s => tidy(s).replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]/g, ' ')).join(' | '));
  // What the code says of it, to tell a star that was filled from a button that only shows it was pressed
  let code = e.outerHTML.slice(0, 4000); for (let p = up(e), k = 0; p && k < 3; p = up(p), k++) code += '|' + cls(p); got.code = [...code].reduce((h, c) => (h * 31 + c.codePointAt(0)) | 0, 7) || 1; const was = document.activeElement;
  if (was && was !== document.body && was !== e) { const r = was.getBoundingClientRect(); got.lit = [r.left, r.top, r.width, r.height]; }
  got.inside = (window[Symbol.for('changeview list')] || []).filter(l => l.p.contains(e)).map(l => String(l.p[own] ?? ''));
  const head = e.closest('th,[role=columnheader]'); if (head) { got.column = head.cellIndex ?? -1; const body = head.closest('table')?.tBodies[0]; got.table = body ? String(body[own] ?? '') : ''; }
  if (tag(e) === 'A' && e.href) { got.href = e.href; got.here = e.href.replace(/[#/]+$/, '') === location.href.replace(/[#/]+$/, ''); }
  if (tag(e) === 'BUTTON' || tag(e) === 'A' || e.getAttribute('role') === 'button' || e.matches('MARKED')) for (let p = up(e), k = 0; p && k < 2; p = up(p), k++) {
    const all = [...p.querySelectorAll('input[type=number],input[inputmode=numeric],input[type=text],[role=spinbutton]')].filter(i => { const a = i.getBoundingClientRect(), b = e.getBoundingClientRect(); return !secretly(i) && /^-?\d+$/.test(i.value ?? i.getAttribute('aria-valuenow') ?? '') && Math.max(a.left - b.right, b.left - a.right) < 30 && Math.max(a.top - b.bottom, b.top - a.bottom) < 30; }); if (all.length > 1) break;
    if (all[0]) { const i = all[0]; got.beside = {value: i.value ?? i.getAttribute('aria-valuenow'), min: i.min || i.getAttribute('aria-valuemin'), max: i.max || i.getAttribute('aria-valuemax')}; break; } }
  return got; })""".replace("MARKED", MARKED).replace("SEARCHES", SEARCHES)

RINGED = "(() => { const e = document.activeElement; if (!e || e === document.body) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()"

# Everything the checking mode compares and measures, in one go
SURVEY = "(full => {" + TOOLS + INK + r"""
  const W = innerWidth, H = innerHeight, facts = [], NAV = 'nav,[role=navigation],[role=menubar],[role=menu],header';
  const near = e => { for (let p = up(e), k = 0; p && k < 4; p = up(p), k++) { const t = tidy(said(p)); if (t) return t.slice(0, 40); } return ''; };
  const label = e => (tidy(e.getAttribute('aria-label')) || tidy(said(e)) || tidy(e.title) || (/^(submit|button|reset)$/.test(e.type) ? tidy(e.value) : '') || '').slice(0, 50);
  const layer = e => { for (let p = e; p; p = up(p)) if (/fixed|sticky|absolute/.test(getComputedStyle(p).position) || /^(dialog|menu|listbox|tooltip)$/.test(p.getAttribute('role') || '') || tag(p) === 'DIALOG') return p; return null; };
  const at = b => ({x: b.left, y: b.top, w: b.width ?? b.right - b.left, h: b.height ?? b.bottom - b.top}), fact = (text, b, kind = '') => facts.push({text, kind});

  // Things that can be used: what kind they are, to say which kinds were not tried yet
  const all = every(MORE).filter(e => stand(e) && seen(stand(e))), family = new Map(), controls = {};
  for (const e of all) if (tag(e) === 'A' && !e.closest(NAV)) { const p = kin(e); family.set(p, (family.get(p) || 0) + 1); }
  for (const e of all) { const t = tag(e), role = e.getAttribute('role') || '', nav = !!e.closest(NAV), p = kin(e);
    const choice = /^(checkbox|radio)$/.test(e.type) || /^(checkbox|radio|option|switch|menuitemradio|menuitemcheckbox)$/.test(role);
    let group = ''; if (choice) { let box = e; for (let k = 0; k < 3 && up(box); k++) { box = up(box); if (box.querySelectorAll('input[type=checkbox],input[type=radio],[role=checkbox],[role=radio],[role=option],[role=switch]').length > 1) { group = 'choice ' + kin(box, 6); break; } } }
    else if (t === 'A' && !nav && family.get(p) > 3) group = 'links ' + p;
    controls[number(e)] = {group, nav, away: t === 'A' && !!e.href && /^http/.test(e.href) && new URL(e.href).host !== location.host, off: !!e.disabled || e.getAttribute('aria-disabled') === 'true', family: p, to: t === 'A' && /^http/.test(e.href) ? e.href.slice(0, 500) : '', slider: role === 'slider' || e.type === 'range' ? [e.value ?? e.getAttribute('aria-valuenow'), path(up(e), null, 4)] : null}; }

  // Where a page offers what testers forget: a way to give up a change, and fields that take only some values
  const EDIT = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=search]):not([type=reset]):not([type=image]),select,textarea,[contenteditable=""],[contenteditable=true]', GIVE_UP = /^(cancel|discard( changes)?|never ?mind|abbrechen|verwerfen|annuler|cancelar|annulla|annuleren|avbryt|annuller|anuluj|peruuta|отмена|キャンセル|取消)$/i;
  let quit = null; const limits = [];
  for (const e of all) if (!quit && !off_(e) && GIVE_UP.test(label(e).replace(/[^\p{L} ]/gu, '').trim())) for (let p = up(e), k = 0; p && p !== document.body && k < 5 && !quit; p = up(p), k++) { const box = [...p.querySelectorAll(EDIT)].filter(f => stand(f) && !f.disabled && !f.readOnly); if (box.length) quit = {n: number(e), name: label(e), fields: box.slice(0, 40).map(number)}; if (p.matches('form,dialog,[role=dialog]')) break; }
  for (const e of all) { if (!/^(INPUT|TEXTAREA)$/.test(tag(e)) || e.disabled || e.readOnly || /^(checkbox|radio|range|color|file|submit|button|reset|image|search|password)$/.test(e.type)) continue; const l = e.labels?.[0], about = (e.getAttribute('aria-describedby') || '').split(' ').map(i => i && document.getElementById(i)).filter(Boolean).map(d => tidy(d.innerText)).join(' ');
    const name = (tidy(e.getAttribute('aria-label')) || tidy(worded(l)) || tidy(e.placeholder) || tidy(e.name)).slice(0, 40), hint = (tidy(worded(l)) + ' ' + about + ' ' + tidy(e.placeholder)).slice(0, 300), dated = /^(date|time|month|week|datetime-local)$/.test(e.type);
    const said_ = hint.match(/(\d+)\s*(?:to|-|–|bis|à|a)\s*(\d+)(?![\d.,/-])/), size = hint.match(/(\d+)[ -]?(?:digits?|characters?|letters?|numbers|zeichen|ziffern|stellen|chiffres|caract)/i), sample = /^[\dXx#•_][\dXx#•_ /.-]*$/.test(e.placeholder || '') ? e.placeholder.replace(/[^\dXx#•_]/g, '').length : 0;
    const numeric = e.type === 'number' || /^(numeric|decimal|tel)$/.test(e.inputMode) || e.type === 'tel' || /^(cc-(number|csc|exp.*)|postal-code|tel.*)$/.test(e.autocomplete) || !!sample || /\bdigits?\b/i.test(hint) || !dated && e.type !== 'email' && !/address|name/i.test(name) && /(^|[^\p{L}])(number|nummer|quantity|qty|anzahl|age|amount|phone|telephone|cvc|cvv|pin|zip( code)?|plz|guests|people|persons|adults|children|seats|tickets|nights|copies)($|[^\p{L}])/iu.test(name);
    const mail = e.type === 'email' || /e-?mail/i.test(name); if (!name || !(numeric || mail || dated && (e.min || e.max) || said_ || size)) continue;
    limits.push({n: number(e), name, numeric, mail, min: dated || e.min === '' || e.min === undefined ? null : +e.min, max: dated || e.max === '' || e.max === undefined ? null : +e.max, from: !dated && !sample && said_ ? +said_[1] : null, to: !dated && !sample && said_ ? +said_[2] : null, digits: numeric ? sample || (size ? +size[1] : 0) : 0, letters: !numeric && size ? +size[1] : 0}); }

  // Lists of like things: cards, rows, search results
  const texts = item => { const out = {}, walk = document.createTreeWalker(item, 4), count = {}; let last = null, key = ''; for (let n; (n = walk.nextNode());) { const t = tidy(n.data), e = n.parentElement; if (!t || /^(STYLE|SCRIPT|OPTION)$/.test(tag(e)) || !seen(e)) continue;
      if (e !== last) { key = path(e, item) || '.'; count[key] = (count[key] || 0) + 1; if (count[key] > 1) key += '#' + count[key]; last = e; } out[key] ??= {t: '', e}; out[key].t = tidy(out[key].t + ' ' + t); } return out; };
  const members = (p, name) => [...p.children].filter(c => tag(c) === name && seen(c) && c.getBoundingClientRect().height > 8 && c.getBoundingClientRect().width > 30);
  const examine = (p, name) => { const items = members(p, name).slice(0, 100), cols = items.map(texts), count = {}; for (const c of cols) for (const k in c) count[k] = (count[k] || 0) + 1;
    const common = Object.keys(count).filter(k => count[k] >= 0.8 * items.length); return {p, name, items, cols, common}; };
  const likes = [];
  for (const p of every('body *')) { if (p.children.length < 3 || /^(SELECT|HEAD|TR|SVG|P|DATALIST)$/.test(tag(p))) continue;
    const tags = {}; for (const c of p.children) tags[tag(c)] = (tags[tag(c)] || 0) + 1; const [name, n] = Object.entries(tags).sort((a, b) => b[1] - a[1])[0];
    if (n < 3 || /^(BR|OPTION|SCRIPT|STYLE|LINK|TH|TD|PATH|G|COL|THEAD|P|LABEL|INPUT)$/.test(name) || /^H\d$/.test(name) || p.closest('nav,footer,select,[role=menu],[role=menubar],[role=navigation],[role=listbox],[role=tablist]') || !seen(p)) continue;
    const box = p.getBoundingClientRect(), size = box.width * box.height; if (size < 0.01 * W * H || likes.length > 2 && Math.min(n, 100) * 6 * Math.sqrt(size) < likes[2].score) continue;
    const got = examine(p, name); if (got.items.length < 3 || !got.common.length) continue; if (got.items.every(i => i.matches('label') || i.querySelector('input[type=checkbox],input[type=radio]') && got.common.length < 2 && !i.querySelector('button'))) continue;
    const score = got.items.length * Math.min(6, got.common.length) * Math.sqrt(size); likes.push({...got, score}); likes.sort((a, b) => b.score - a.score); likes.length = Math.min(3, likes.length); }
  const best = likes[0];
  const tell = l => { if (!l) return null; const {p, name, items, cols, common} = l; let title = '', large = 0;
    for (const k of common) { const c = cols.map(c => c[k]).filter(Boolean), size = /(^|\/)H\d/.test(k) ? 100 : parseFloat(getComputedStyle(c[0].e).fontSize); if (size > large && c.filter(v => /\p{L}{2}/u.test(v.t)).length > c.length / 2) { large = size; title = k; } }
    const heads = tag(p) === 'TBODY' && p.parentElement.tHead ? [...(p.parentElement.tHead.rows[0]?.cells || [])].map(c => tidy(c.innerText)) : [];
    return {key: path(p, null, 12) + '>' + name, title, heads, common, items: items.map((i, k) => ({text: tidy(said(i)).slice(0, 500), y: Math.round(i.getBoundingClientRect().top), x: Math.round(i.getBoundingClientRect().left), cols: Object.fromEntries(Object.entries(cols[k]).map(([a, b]) => [a, b.t.slice(0, 90)]))}))}; };
  // For a search, all that belongs to a thing counts, also what does not show; and it must be certain that the list holds whole things
  const whole = i => tidy([i.textContent, ...[i, ...i.querySelectorAll('[alt],[title],[aria-label]')].flatMap(c => ['alt', 'title', 'aria-label'].map(a => c.getAttribute(a))), ...[...i.querySelectorAll('input,select')].map(f => secretly(f) ? '' : f.value)].filter(Boolean).join(' '));
  const shape = l => [...(l.children[0]?.querySelectorAll('*') || [])].slice(0, 30).map(tag).join();
  const partly = p => { const own = step(p), like = shape(p); for (let q = p, k = 0; q && k < 5 && q !== document.body; q = up(q), k++) { const mine = step(q); for (const s of q.parentElement?.children || []) if (s !== q && step(s) === mine && !/^(TBODY|LI)$/.test(tag(p)) && [s, ...s.querySelectorAll(tag(p))].slice(0, 60).some(c => step(c) === own && c.children.length > 1 && shape(c) === like)) return true; } return false; };
  const beside = (p, items) => { const mine = new Set(items); return [...p.childNodes].filter(c => !mine.has(c)).map(c => c.textContent || '').join(' '); };
  // The lists seen last are looked at again, also when hardly anything is left in them, so that they can be compared
  const mark = Symbol.for('changeview list'), lists = {}; for (const l of [...likes, ...(window[mark] || []).filter(o => o.p.isConnected && !likes.some(l => l.p === o.p)).slice(0, 4).map(o => examine(o.p, o.name))]) { const told = lists[number(l.p)] = tell(l); if (told) { const all = l.items.map(whole), rest = tidy(beside(l.p, l.items)); told.items.forEach((i, k) => i.whole = all[k].slice(0, 900)); Object.assign(told, {partly: partly(l.p) || rest.length > 900 || all.some(t => t.length > 900), beside: rest.slice(0, 900)}); } }
  window[mark] = [...likes, ...(window[mark] || []).filter(o => o.p.isConnected && !likes.some(l => l.p === o.p))].slice(0, 6).map(({p, name}) => ({p, name}));

  let store = 0; try { store = JSON.stringify(localStorage).length * 1000 + Object.keys(sessionStorage).length + document.cookie.length; } catch { }
  const heading = every('h1,h2,h3,[role=heading]').find(h => seen(h) && !h.closest('nav,header,footer,aside') && tidy(said(h)));
  const faint = [], result = {quit, limits, url: location.href, y: Math.round(scrollY), store, controls, best: best ? String(number(best.p)) : '', lists, facts, faint, wide: W, heading: heading ? tidy(said(heading)).slice(0, 60) : '', title: document.title.slice(0, 100)};
  if (!full) return result;          // the rest measures the page itself, which is not needed before a step

  // The same text stands on different sides in things that are otherwise alike
  if (best && best.items.length > 3) for (const k of best.common) { const sides = {}; best.items.forEach((item, n) => { const c = best.cols[n][k]; if (!c) return; const s = getComputedStyle(c.e).textAlign, side = /right|end/.test(s) ? 'right' : s === 'center' || s === '-webkit-center' ? 'centre' : 'left';
      const r = document.createRange(); r.selectNodeContents(c.e); const b = r.getBoundingClientRect(), o = item.getBoundingClientRect(); (sides[side] ??= []).push({t: c.t, b, from: b.left - o.left, to: o.right - b.right, own: getComputedStyle(item).textAlign}); });
    const [main, ...rest] = Object.entries(sides).sort((a, b) => b[1].length - a[1].length); if (!rest.length || new Set(Object.values(sides).flat().map(v => v.own)).size > 1) continue;
    const off = rest.flatMap(([side, v]) => v.filter(o => main[0] === 'right' ? o.to - main[1][0].to > 8 : o.from - main[1][0].from > 8 || side === 'left').map(o => ({...o, side}))); if (!off.length) continue;
    fact(`of ${best.items.length} like things, ${main[1].length} have this text on the ${main[0]} (such as ${quote(main[1][0].t.slice(0, 40))}) and ${off.length} on the ${[...new Set(off.map(o => o.side))].join(' or ')} (${off.slice(0, 3).map(o => quote(o.t.slice(0, 40))).join(', ')}${off.length > 3 ? ', ...' : ''})`, off[0].b, 'side'); break; }

  // Pictures that did not load, and what a program leaves behind when a value is missing
  const lost = every('img').filter(i => i.complete && !i.naturalWidth && (i.getAttribute('src') || '').trim() && i.getBoundingClientRect().width >= 8 && i.getBoundingClientRect().height >= 8 && seen(i));
  for (const i of lost.slice(0, 5)) { const name = tidy(i.alt) || tidy(i.closest('[title]')?.title), by = near(i); fact('a picture did not load' + (name ? `: ${quote(name.slice(0, 50))}` : by ? `, beside ${quote(by)}` : ''), i.getBoundingClientRect(), 'at'); }
  if (lost.length > 5) fact(`${lost.length - 5} more pictures did not load`, lost[5].getBoundingClientRect());
  const written = []; for (const r of roots) { const walk = document.createTreeWalker(r === document ? document.body : r, 4); for (let n; written.length < 4000 && (n = walk.nextNode());) { const t = tidy(n.data), e = n.parentElement; if (t && e && !/^(STYLE|SCRIPT|NOSCRIPT|TEMPLATE|OPTION|TITLE|TEXTAREA)$/.test(tag(e)) && !e.isContentEditable && seen(e)) written.push([t, e, n]); } }
  // Only where a value belongs: a sentence may well be about such a word
  const odd = written.filter(([t, e]) => (/^(undefined|null|NaN|UNDEFINED)$/.test(t) || t.length < 60 && /\[object \w+\]|\{\{\s*[\w.$]+\s*\}\}|^Invalid Date$|[:=]\s*(Invalid Date|undefined|null)$|[:=$€£¥]\s*NaN|\bNaN\s*([%€£$]|$)|^(NaN|undefined)\s+\p{L}+$/u.test(t)) && !e.closest('code,pre,samp,kbd'));
  for (const [t, e] of odd.slice(0, 4)) fact(`the page shows ${quote(t)}`, e.getBoundingClientRect(), 'at');

  // Controls that lie partly over each other, or are fully under something else, on the same layer of the page
  const boxes = all.filter(e => stand(e) === e && getComputedStyle(e).display !== 'inline').slice(0, 500).map(e => ({e, b: clip(e), field: /^(INPUT|SELECT|TEXTAREA)$/.test(tag(e))})).filter(o => o.b.width > 4 && o.b.height > 4);
  let pairs = 0; boxes.sort((a, b) => a.b.top - b.b.top);
  for (let i = 0; i < boxes.length && pairs < 4; i++) for (let j = i + 1; j < boxes.length && boxes[j].b.top < boxes[i].b.bottom - 4 && pairs < 4; j++) { const a = boxes[i], b = boxes[j], ox = Math.min(a.b.right, b.b.right) - Math.max(a.b.left, b.b.left), oy = Math.min(a.b.bottom, b.b.bottom) - Math.max(a.b.top, b.b.top);
    if (ox < 4 || oy < 4 || a.field || b.field || within(a.e, b.e) || within(b.e, a.e) || !tidy(said(a.e)) && !tidy(said(b.e)) && cls(a.e) === cls(b.e)) continue; const part = ox * oy / Math.min(a.b.width * a.b.height, b.b.width * b.b.height); if (part < 0.04 || part > 0.95 || layer(a.e) !== layer(b.e)) continue;
    pairs++;
    fact(`${quote(label(a.e) || 'a control')} and ${quote(label(b.e) || 'another control')} lie partly over each other`, {left: Math.max(a.b.left, b.b.left), top: Math.max(a.b.top, b.b.top), right: 0, bottom: 0}, 'at'); }
  for (const {e, b} of boxes) { if (pairs > 5) break; if (b.left < 0 || b.top < 0 || b.right > W || b.bottom > H) continue; const spots = [[.5, .5], [.15, .2], [.85, .2], [.15, .8], [.85, .8]].map(([x, y]) => topAt(b.left + b.width * x, b.top + b.height * y)), t = spots[0];
    if (!t || !label(e) || spots.some(s => !s || within(e, s) || within(s, e)) || spots.some(s => layer(s) !== layer(t)) || e.labels && [...e.labels].some(l => within(l, t))) continue; let p = layer(t), big = t.getBoundingClientRect();
    if (p && /fixed|sticky/.test(getComputedStyle(p).position) || p && /dialog|menu|listbox/.test(p.getAttribute('role') || '') || big.width * big.height > 0.5 * W * H || t.closest('dialog,[aria-modal=true]')) continue; pairs++;
    fact(`${quote(label(e))} lies completely under ${label(t) ? quote(label(t)) : 'something else'}, so it can not be clicked`, b, 'at'); }

  // Texts that lie over each other, are cut off, or have the color of what is behind them
  const lines = written.slice(0, 1500).map(([t, e, n]) => { const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(), c = clip(e); return {t, e, b: {left: Math.max(b.left, c.left), top: Math.max(b.top, c.top), right: Math.min(b.right, c.right), bottom: Math.min(b.bottom, c.bottom)}, one: r.getClientRects().length === 1}; })
    .filter(l => l.one && l.b.right - l.b.left > 8 && l.b.bottom - l.b.top > 6 && l.b.right > 0 && l.b.left < W && l.t.length > 1).sort((a, b) => a.b.top - b.b.top);
  let heaps = 0; for (let i = 0; i < lines.length && heaps < 3; i++) for (let j = i + 1; j < lines.length && lines[j].b.top < lines[i].b.bottom && heaps < 3; j++) { const a = lines[i], b = lines[j], ox = Math.min(a.b.right, b.b.right) - Math.max(a.b.left, b.b.left), oy = Math.min(a.b.bottom, b.b.bottom) - b.b.top;
    if (ox < 8 || oy < 0.5 * Math.min(a.b.bottom - a.b.top, b.b.bottom - b.b.top) || layer(a.e) !== layer(b.e) || a.e.closest(MORE) && b.e.closest(MORE)) continue; heaps++; fact(`the texts ${quote(a.t.slice(0, 40))} and ${quote(b.t.slice(0, 40))} lie over each other`, a.b, 'at'); }
  const busy = moving(), still_ = e => !busy.some(b => within(b, e) || within(e, b));
  const range = (n, a, z) => { const r = document.createRange(); r.setStart(n, a); r.setEnd(n, z); return r; };

  // Text that is cut off: not a row that slides, not what folds out, and not what ends in "..." with the rest to be read elsewhere
  const MORE_ = /\b(more|less|expand|show all|read on|mehr|weiter|plus|más|meer|mer|altro)\b|[▾▼⌄…]/i, MESSAGE = /(^|[\s_-])(errors?|err|invalid|warnings?|alert|message|msg|toast|notice|feedback)($|[\s_-])/i;
  const slides = (e, p) => { for (let q = e; q && q !== p; q = up(q)) { const s = getComputedStyle(q); if (s.transform !== 'none' || /absolute|fixed/.test(s.position)) return true; const r = q.getBoundingClientRect(), like = [...(q.parentElement?.children || [])].filter(c => c !== q && tag(c) === tag(q)); if (like.some(c => { const o = c.getBoundingClientRect(); return o.width > 0 && Math.abs(o.top - r.top) < 4 && Math.abs(o.left - r.left) > 8; })) return true; } return p.scrollLeft > 0 || p.scrollTop > 0; };
  const unfolds = p => { for (let q = p, k = 0; q && k < 3; q = up(q), k++) { if (q.matches('[aria-expanded],details,summary') || [...q.children].some(c => c.matches('button,summary,a,[role=button],[aria-expanded]') && (c.hasAttribute('aria-expanded') || MORE_.test(tidy(said(c)))))) return true; } return ['::before', '::after'].some(k => getComputedStyle(p, k).backgroundImage !== 'none') || (getComputedStyle(p).maskImage ?? 'none') !== 'none'; };
  const spoken = e => { for (let q = e, k = 0; q && k < 4; q = up(q), k++) if (q.matches('[role=alert],[role=status],[aria-live]') || MESSAGE.test(cls(q)) || q.id && document.querySelector(`[aria-describedby~="${CSS.escape(q.id)}"]`)) return true; return false; };
  let cut = 0; for (const [t, e, n] of written) { if (cut > 4) break; if (t.length < 3 || !letters(t) || e instanceof SVGElement || e.closest('[aria-hidden=true],marquee,[title]')) continue; if (getComputedStyle(e).direction === 'rtl' || getComputedStyle(e).textIndent !== '0px') continue;
    const all_ = range(n, 0, n.data.length), r = all_.getBoundingClientRect(); if (r.width < 4 || r.height < 6) continue;
    for (let p = e, k = 0; p && k < 6; p = up(p), k++) { const s = getComputedStyle(p), page = tag(p) === 'BODY' || tag(p) === 'HTML'; if (!page && /auto|scroll/.test(s.overflowX + s.overflowY)) break; const hx = /hidden|clip/.test(s.overflowX), hy = /hidden|clip/.test(s.overflowY) && !page; if (!hx && !hy) continue;
      const o = p.getBoundingClientRect(), c = page ? {left: 0, right: W, top: -1e9, bottom: 1e9} : {left: o.left + p.clientLeft, right: o.left + p.clientLeft + p.clientWidth, top: o.top + p.clientTop, bottom: o.top + p.clientTop + p.clientHeight}; if (c.right - c.left < 24 || c.bottom - c.top < 8) break;
      if (r.left < c.left - 2 || r.left > c.right - 6 || r.top > c.bottom - 6 || r.bottom < c.top + 6) break;
      const rows = [...all_.getClientRects()].filter(b => b.width > 1), wide = hx && r.right > c.right + 4, low = hy && rows.some(b => b.bottom > c.bottom + 0.35 * b.height && b.top < c.bottom - 3), gone = hy && t.length <= 120 && rows.some(b => b.top >= c.bottom - 3); if (!wide && !low && !gone) continue;
      const dots = s.textOverflow === 'ellipsis' && wide || (s.webkitLineClamp ?? 'none') !== 'none'; if (dots && !spoken(e) || !still_(p) || slides(e, p) || !wide && unfolds(p)) break;
      let last = 0; for (let i = 0; i < Math.min(n.data.length, 400); i++) { const b = range(n, i, i + 1).getBoundingClientRect(); if (b.width && b.right <= c.right + 1 && b.bottom <= c.bottom + 0.35 * b.height) last = i + 1; }
      const shows = tidy(n.data.slice(0, last)); if (shows.length >= t.length) break; cut++; fact(`cut off${shows ? ` after ${quote((shows.length > 24 ? '...' : '') + shows.slice(-24))}` : ''}: the text ${quote(t.length > 64 ? t.slice(0, 60) + '...' : t)}`, o); break; } }

  // Text that is hard to tell from its background
  const alike = new Map(); for (const [t, e, n] of written) { if (alike.size > 11) break; if (!letters(t) || e instanceof SVGElement || off_(e) || !still_(e) || e.closest(MORE)?.matches(':hover')) continue; const ratio = contrast(e); if (ratio === null || ratio >= LEAST) continue;
    const b = range(n, 0, n.data.length).getBoundingClientRect(), c = clip(e); if (b.width < 6 || b.height < 6 || c.width < 4 || c.height < 6) continue; const kind = kin(e) + ratio.toFixed(1); if (alike.has(kind)) { alike.get(kind).more++; continue; }
    const view = open_(e, b); if (!view && !bare(e, b)) continue; alike.set(kind, {text: t.slice(0, 50), ratio, view, more: 0, ...at(b)}); } faint.push(...alike.values());

  // Two entries of one menu that lead to one address of this site. Elsewhere on a page, two links to one place are common and right
  for (const nav of every('nav,[role=navigation],[role=menubar],header')) { if (nav.parentElement?.closest('nav,[role=navigation],[role=menubar],header') || nav.closest('footer') || nav.querySelectorAll('a[href]').length > 25) continue; const to = new Map(); for (const a of nav.querySelectorAll('a[href]')) { const raw = a.getAttribute('href').trim(), t = tidy(a.textContent); if (t.length < 3 || t.length > 40 || !raw || raw === '#' || /^(javascript|mailto|tel):|\?/i.test(raw) || a.host !== location.host) continue;
      const h = a.href.replace(/[#/]+$/, ''); if (!to.has(h)) to.set(h, []); to.get(h).push([t, a]); }
    for (const [h, links] of to) { const row = a => a.closest('ul,ol,nav,header,[role=menubar],[role=navigation]'), words = t => new Set(t.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(w => w.length > 2)), [first, node] = links[0], other = links.find(([t, a]) => row(a) === row(node) && t.toLowerCase() !== first.toLowerCase() && ![...words(t)].some(w => words(first).has(w)));
      if (other && facts.filter(f => f.kind === 'menu').length < 3) fact(`in the menu, ${quote(first)} and ${quote(other[0])} lead to the same address, ${node.getAttribute('href').slice(0, 80)}`, node.getBoundingClientRect(), 'menu'); } }

  // Words that lie on other words of the same small part, such as a count on the end of its link. Line by line, so that wrapped text is not taken for it
  const lines_ = n => { const p = n.parentElement, c = clip(p); if (!tidy(n.data) || p instanceof SVGElement || !seen(p) || c.width < 4 || c.height < 6) return []; const r = document.createRange(); r.selectNodeContents(n); return [...r.getClientRects()].filter(b => b.width > 3 && b.height > 5 && b.left < c.right && b.right > c.left && b.top < c.bottom && b.bottom > c.top); };
  let looked = 0, laid = 0; for (const e of every('a,button,li,td,th,label,h1,h2,h3,h4,p,span,div,nav')) { if (++looked > 3000 || laid > 2) break; if (e.childNodes.length < 2 || e.childNodes.length > 24) continue; const parts = [];
    for (const c of e.childNodes) { const n = c.nodeType === 3 ? c : c.nodeType === 1 && document.createTreeWalker(c, 4, x => tidy(x.data) ? 1 : 3).nextNode(); if (n && tidy(n.data).length < 80) { const at = lines_(n); if (at.length) parts.push([tidy(n.data), at]); } }
    look: for (let i = 0; i < parts.length; i++) for (let j = i + 1; j < parts.length; j++) for (const a of parts[i][1]) for (const b of parts[j][1]) { const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (w >= 3 && h >= 0.4 * Math.min(a.height, b.height)) { laid++; fact(`${quote(parts[j][0].slice(0, 40))} lies on top of ${quote(parts[i][0].slice(0, 40))}, so the two run into each other`, b, 'laid'); break look; } } }

  return result; })""".replace("LEAST", str(LEAST_CONTRAST))

# How well the text on a control can be read, now and with the mouse over it
HOVER = "((ask, x, y) => {" + TOOLS + INK + r"""
  const kept = Symbol.for('changeview hover'), PRESS = 'a[href],button,[role=button],[role=link],[role=tab],[role=menuitem],summary,MARKED';
  const reads = e => { let best = null; const walk = document.createTreeWalker(e, 4); for (let n; (n = walk.nextNode());) { const p = n.parentElement, t = tidy(n.data); if (!letters(t) || p instanceof SVGElement || !seen(p) || best && t.length <= best.t.length) continue; const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(), c = clip(p); if (b.width < 4 || b.height < 6 || c.width < 4 || c.height < 4) continue; best = {t, p, b}; }
    if (!best) return {t: '', ratio: 1, other: !!e.querySelector('img,svg,video,canvas') || extra(e) || ['::before', '::after'].some(k => !/^(none|normal|"")$/.test(getComputedStyle(e, k).content)) || getComputedStyle(e).backgroundImage !== 'none'};
    const b = best.b, view = open_(best.p, b); return {t: best.t.slice(0, 50), ratio: contrast(best.p), view, bare: view || bare(best.p, b), x: b.left, y: b.top, w: b.width, h: b.height}; };
  if (ask === 'at') { let e = topAt(x, y); while (e && !e.matches(PRESS)) e = up(e); return !e || off_(e) ? null : {...reads(e), name: (tidy(e.getAttribute('aria-label')) || tidy(said(e))).slice(0, 50)}; }
  if (ask === 'list') { const all = every(PRESS).filter(e => stand(e) === e && seen(e) && !off_(e)), found = []; for (const e of all) { const s = getComputedStyle(e), key = [tag(e), cls(e).slice(0, 80), kin(up(e) || e, 3), s.color, s.backgroundColor].join(' ').slice(0, 300); if (!found.some(f => f.key === key)) found.push({key, e}); if (found.length > 150) break; }
    window[kept] = found.map(f => f.e); return found.map((f, i) => ({i, key: f.key, ...reads(f.e)})); }
  if (ask === 'family') { const all = new Set(); for (const i of x) for (let p = window[kept][i]; p && p.nodeType === 1; p = up(p)) all.add(p); return [...all]; }      // the mouse is over all that a control lies in, too
  const all = x.map(i => window[kept][i]); let wait = 0; if (ask === 'wait') { for (const e of all) for (const c of [e, up(e), ...e.querySelectorAll('*')].filter(Boolean).slice(0, 12)) { const s = getComputedStyle(c), n = v => v.split(',').map(t => parseFloat(t) * (/ms/.test(t) ? 1 : 1000)); wait = Math.max(wait, ...n(s.transitionDuration).map((d, k) => d + (n(s.transitionDelay)[k] ?? n(s.transitionDelay)[0]))); } return Math.min(1000, wait); }
  return all.map(e => e.isConnected ? reads(e) : null); })""".replace("MARKED", MARKED)

SLIDE = "(() => {" + TOOLS + r"""
  const e = window[Symbol.for('changeview found')]; if (!e || !e.isConnected) return null; e.focus(); const b = e.getBoundingClientRect(), up_ = e.getAttribute('aria-orientation') === 'vertical'; let p = up(e);
  while (p && (up_ ? p.getBoundingClientRect().height : p.getBoundingClientRect().width) < 3 * (up_ ? b.height : b.width)) p = up(p); const t = (p || e).getBoundingClientRect(), v = k => e.getAttribute(k) === null ? null : +e.getAttribute(k);
  return {x: b.left + b.width / 2, y: b.top + b.height / 2, long: up_ ? t.height - b.height : t.width - b.width, vertical: up_, now: v('aria-valuenow'), min: v('aria-valuemin') ?? 0, max: v('aria-valuemax') ?? 100}; })()"""


# ---- lists: their order, and what a search left ---------------------------
MONEY = re.compile(r"[$€£¥₹₩₽]|\b(?:usd|eur|gbp|chf|kr|zł|pln|sek|nok|dkk)\b", re.I)
NUMBER = re.compile(r"-?\d+(?:[.,' \u00a0\u202f]\d+)*")
PRICE_WORDS = re.compile(r"price|cost|cheap|expensive|preis|prix|prijs|precio|prezzo|preço|\bpris\b", re.I)
NAME_WORDS = re.compile(r"name|title|titel|titre|nombre|nome|alphab", re.I)
DATE_WORDS = re.compile(r"date|newest|oldest|latest|recent|datum|fecha|neueste|älteste", re.I)
UP = re.compile(r"\ba\s*(?:-|–|—|to|→|>|\.\.+)\s*z\b|\blow\w*\b.*\bhigh|\bascending\b|\basc\b|\blowest\b(?!.*rat)|\bcheapest\b|\boldest\b|aufsteigend|oplopend|croissant\b(?<!décroissant)|↑|▲", re.I)
DOWN = re.compile(r"\bz\s*(?:-|–|—|to|→|>|\.\.+)\s*a\b|\bhigh\w*\b.*\blow|\bdescending\b|\bdesc\b|\bmost expensive\b|\bnewest\b|\blatest\b|absteigend|aflopend|décroissant|↓|▼", re.I)
A_TO_Z = re.compile(r"\b[az]\s*(?:-|–|—|to|→|>|\.\.+)\s*[az]\b", re.I)


def number_in(text: str) -> float | None:
    """The first number of a text, whichever way it writes its decimals."""
    found = NUMBER.search(text)
    if not found:
        return None
    t = re.sub(r"[' \u00a0\u202f]", "", found[0])
    last = max(t.rfind(","), t.rfind("."))
    if last > 0:
        whole, rest = t[:last], t[last + 1:]
        both = "," in whole or "." in whole
        thousands = len(rest) == 3 and (t[last] == "," or both and t[last] in whole)
        t = re.sub(r"[.,]", "", t) if thousands else re.sub(r"[.,]", "", whole) + "." + rest
    try:
        return float(t)
    except ValueError:
        return None


def date_in(text: str) -> tuple | None:
    if found := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2}))?", text):
        return tuple(int(v or 0) for v in found.groups())
    if found := re.search(r"\b(?:(\d{1,2})\.? )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?: (\d{1,2}),?)? (\d{4})\b", text, re.I):
        month = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(found[2].lower()[:3]) + 1
        return int(found[4]), month, int(found[1] or found[3] or 0)
    return None


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)).strip()


def ways_to_sort(text: str) -> list:
    """People disagree about capitals, signs, numbers and a leading "The", so an order counts as right when it is right in any of these ways."""
    p = plain(text)
    bare = re.sub(r"[^\w ]", "", p)
    own = re.sub(r"^(the|a|an) ", "", p)
    return [text, p, bare, bare.replace(" ", ""), own, *([(0, int(v), "") if v.isdecimal() else (1, 0, v) for v in re.findall(r"\d+|\D+", t)] for t in (p, own))]


def runs(values: list) -> int:
    """1: it goes up, -1: down, 0: neither, 2: all the same."""
    ups, downs = any(a < b for a, b in zip(values, values[1:])), any(a > b for a, b in zip(values, values[1:]))
    return 0 if ups and downs else 1 if ups else -1 if downs else 2


def text_runs(values: list[str]) -> set[int]:
    return {runs(list(way)) for way in zip(*(ways_to_sort(v) for v in values))}


def sample(values: list[str]) -> str:
    short = [v[:30] for v in values]
    return ", ".join(short) if len(short) < 5 else ", ".join(short[:3]) + " ... " + short[-1]


def column(items: list[dict], key: str) -> list[str]:
    return [i["cols"][key] for i in items if key in i["cols"]]


def as_read(items: list[dict]) -> list[dict]:
    """In the order a person reads them: line by line."""
    rows: list[list[dict]] = []
    for i in sorted(items, key=lambda i: i["y"]):
        if rows and abs(rows[-1][0]["y"] - i["y"]) < 12:
            rows[-1].append(i)
        else:
            rows.append([i])
    return [i for row in rows for i in sorted(row, key=lambda i: i["x"])]


def order_note(choice: str, found: dict | None) -> tuple[str, bool]:
    """How a list runs after an order was chosen for it, and whether that is what the choice says. Empty when it can not be measured."""
    down = DOWN.search(choice)
    way = -1 if down else 1 if UP.search(choice) else 0
    if not found or not way or len(found["items"]) < 3:
        return "", True
    items, heads = found["items"], found["heads"]
    enough = max(3, 0.8 * len(items))
    names = [k for k in found["common"] if len(column(items, k)) >= enough]
    def called(key):
        cell = re.match(r"T[DH](\d+)", key)
        return key.lower() + " " + (heads[int(cell[1])].lower() if cell and int(cell[1]) < len(heads) else "")
    word = [w for w in re.findall(r"\w{4,}", choice.lower()) if w not in ("high", "highest", "lowest", "ascending", "descending", "first", "sort", "order")]
    own = [k for k in names if any(w in called(k) for w in word)]
    if A_TO_Z.search(choice) or NAME_WORDS.search(choice):
        kind, keys = "text", [k for k in names if sum(bool(re.search(r"[^\W\d_]{2}", v)) for v in column(items, k)) > len(items) / 2]
        shown = next((k for k in own if k in keys), found["title"] if found["title"] in keys else keys[0] if keys else "")
    elif DATE_WORDS.search(choice):
        kind, keys = "date", [k for k in names if all(date_in(v) for v in column(items, k))]
        shown = keys[0] if keys else ""
    else:
        kind = "number"
        numeric = [k for k in names if sum(number_in(v) is not None for v in column(items, k)) >= enough]
        money = [k for k in numeric if all(MONEY.search(v) for v in column(items, k) if number_in(v) is not None)]
        keys = money or [k for k in numeric if k in own] if PRICE_WORDS.search(choice) else [k for k in numeric if k in own] or ([] if word else money)
        shown = keys[0] if keys else ""
    if not shown:
        return "", True

    def how(listed, key):
        values = column(listed, key)
        if kind == "text":
            return text_runs(values)
        return {runs([v for v in map(number_in if kind == "number" else date_in, values) if v is not None])}
    if any(how(order, k) & {way, 2} for k in keys for order in (items, as_read(items))):
        return "the list runs in that order", True
    values, seen = column(items, shown), how(items, shown)
    ends = {"text": ("from A to Z", "from Z to A"), "number": ("from low to high", "from high to low"), "date": ("from old to new", "from new to old")}[kind]
    if -way in seen:
        said = ends[0] if way < 0 else ends[1]
    elif kind == "number" and way in text_runs(values):
        said = "in order as text, not as numbers"
    else:
        said = "in neither direction"
    return f'the list runs {said}, though "{choice}" was chosen: {sample(values)}', False


def header_note(number: int, found: dict | None) -> tuple[str, bool]:
    """The same for a click on the head of a column, which does not say a direction."""
    if not found or len(found["items"]) < 3 or not 0 <= number < len(found["heads"]):
        return "", True
    keys = [k for k in found["common"] if re.match(rf"T[DH]{number}(?!\d)", k)]
    values = column(found["items"], keys[0]) if keys else []
    if len(values) < 3:
        return "", True
    name, numbers = found["heads"][number], [number_in(v) for v in values]
    dates = [date_in(v) for v in values]
    if all(dates):
        ways, ends = {runs(dates)}, ("old to new", "new to old")
    elif all(v is not None for v in numbers) and not any(re.search(r"[^\W\d_]{4}", v) for v in values):
        ways, ends = {runs(numbers)}, ("low to high", "high to low")
        if ways == {0} and text_runs(values) & {1, -1}:
            return f'the column "{name}" is in order as text, not as numbers: {sample(values)}', False
    else:
        ways, ends = text_runs(values), ("A to Z", "Z to A")
    if ways & {1, -1}:
        return f'the column "{name}" runs {ends[0] if 1 in ways else ends[1]}', True
    return ("", True) if 2 in ways else (f'the column "{name}" is in no order: {sample(values)}', False)


def search_note(words: str, found: dict | None) -> str:
    """How many of the things listed have the words that were searched for. Nothing is said when a word may stand in another part of them."""
    wanted = list(dict.fromkeys(re.findall(r"\w{2,}", plain(words))))
    if not found or not found["items"] or not 0 < len(wanted) < 7 or found.get("partly"):
        return ""
    texts, beside = [plain(i.get("whole") or i["text"]) for i in found["items"]], plain(found.get("beside", ""))
    if any(w in beside for w in wanted):
        return ""
    has = lambda w, t: w in t or len(w) > 4 and re.sub(r"(es|s|en|e)$", "", w) in t       # "boots" also finds a boot
    every = sum(all(has(w, t) for w in wanted) for t in texts)
    if every == len(texts):
        return ""
    if len(wanted) == 1:
        return f'{len(texts) - every} of the {len(texts)} things listed do not show the word "{wanted[0]}"'
    each = ", ".join(f'"{w}" in {sum(has(w, t) for t in texts)}' for w in wanted)
    return f"{every} of the {len(texts)} things listed {'has' if every == 1 else 'have'} all the words ({each})"


def outside_of(field: dict, text: str) -> bool:
    """Whether a value is one that this field should refuse."""
    text, digits = text.strip(), len(re.findall(r"\d", text))
    value = number_in(text) if re.fullmatch(r"-?\d+([.,]\d+)?", text) else None
    if field["mail"]:
        return not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", text)
    if field["numeric"] and (re.search(r"[^\W\d_]", text) or field["digits"] and digits > field["digits"]):
        return True
    if field["letters"] and len(text) > field["letters"]:
        return True
    lows, highs = ([v for v in (field[a], field[b]) if v is not None] for a, b in (("min", "from"), ("max", "to")))
    return value is not None and (any(value < v for v in lows) or any(value > v for v in highs) or value < 0 or not highs and not field["digits"] and digits > 5)


def really_differs(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Where two pictures differ by more than letters drawn a fraction of a pixel further, which happens when the cursor leaves a field."""
    return (cv2.absdiff(cv2.blur(a, (9, 9)), cv2.blur(b, (9, 9))).max(axis=2) > 16).astype(np.uint8)


def readable(part: np.ndarray) -> bool:
    """Whether a piece of a picture shows anything that stands out from its background enough to be read."""
    if part.size == 0:
        return True
    pixels = part.reshape(-1, 3)
    kinds, which = np.unique(pixels // 8, axis=0, return_inverse=True)
    share = (pixels[:, ::-1] / 255.0)
    linear = np.where(share <= 0.04045, share / 12.92, ((share + 0.055) / 1.055) ** 2.4)
    light = linear @ np.array([0.2126, 0.7152, 0.0722])
    behind = light[which.reshape(-1) == np.bincount(which.reshape(-1), minlength=len(kinds)).argmax()].mean()
    ratio = (np.maximum(light, behind) + 0.05) / (np.minimum(light, behind) + 0.05)
    return int((ratio >= LEAST_CONTRAST).sum()) > max(3, 0.004 * len(pixels))


def piece(image: np.ndarray, wide: float, box: dict) -> np.ndarray:
    k = image.shape[1] / wide
    x, y, w, h = (round(box[v] * k) for v in "xywh")
    return image[max(0, y):y + h, max(0, x):x + w]


def quoted(text: str) -> str:
    return '"' + text.replace('"', "\u201d") + '"'


# ---- what was noted ------------------------------------------------------
def short(address: str) -> str:
    """The part of an address that tells the pages of one site apart."""
    parts = urlsplit(address)
    return (unquote(parts.path or "/") + (f"?{unquote(parts.query)}" if parts.query else "") + (f"#{unquote(parts.fragment)}" if parts.fragment else ""))[:90]


def place(address: str) -> str:
    """The page an address stands for: "/", "/#" and "/#/" are the same one, and so are the pages of two articles."""
    parts = urlsplit(address)
    return re.sub(r"\d+", "0", parts.netloc + (parts.path or "/") + "#" + parts.fragment.split("?")[0].strip("/"))


def called(item: dict) -> str:
    return f'{item["kind"]} {quoted(item["name"][:50])}' + (f' {item["aside"]}' if item.get("aside") else "")


def fair(extra: str) -> str:
    return re.sub(r"(, )?has the cursor", "", extra).strip()


def keyed(items: list[dict]) -> dict:
    count, out = Counter(), {}
    for i in items:
        if i["kind"] != "drawing":
            k = (i["kind"], "unnamed" if NAMELESS.match(i["name"]) else i["name"])      # drawn again, it gets another number
            count[k] += 1
            out[(*k, count[k])] = fair(i["extra"])
    return out


class Said(str):
    """What is told of one step. `below` is the part that the look at the page after it tells too, `rest` is what only this line tells."""
    note, rest, below, facts, brought = "", "", "", (), {}


def whole_line(said: Said, short: bool = False) -> str:
    effect = "; ".join(p for p in (said.rest, "" if short else said.below) if p) or ("see below" if said.below else "")
    return said.note + (f" -> {effect}" if effect else "") + (f". Measured: {'; '.join(said.facts)}" if said.facts else "")


class Notebook:
    """Everything noted while checking, on all pages. Facts are told once, and once more with `findings`."""

    def __init__(self):
        self.facts: dict[str, str] = {}        # what was measured -> on which page
        self.fresh: list[str] = []             # not told yet
        self.known: set[str] = set()
        self.hovered: set[str] = set()         # kinds of controls that were looked at with the mouse over them
        self.dead: dict[str, str] = {}         # a control -> what was said about it
        self.works: set[str] = set()
        self.passing: set[tuple] = set()       # messages that a step brought up. That one goes away is not the work of the next step
        self.leads: dict[str, str] = {}
        self.orders: dict[str, None] = {}
        self.tried: set[str] = set()
        self.left: dict[str, dict[str, dict]] = {}     # page -> the controls on it, by kind
        self.shown: dict[str, str] = {}        # how to write the address of a page
        self.hints: dict[str, str] = {}        # what to try -> the name of the button or field. Taken out once it was tried
        self.hinted: set[str] = set()
        self.offered: list[str] = []           # hints that were not told yet
        self.edits: list[dict] = []            # what was changed in a form that can be given up
        self.dropped: list[dict] = []          # and what was given up
        self.first: dict[str, dict[str, str]] = {}     # page -> its texts with numbers, as they were at the first look
        self.round: set[str] = set()           # names of the controls that the automatic round tried

    # ---- taking notes ----------------------------------------------------
    def fact(self, here: str, text: str, known: str = "") -> None:
        if (known or text) not in self.known:
            self.known.add(known or text)
            self.facts[text] = here
            self.fresh.append(text)

    def note(self, now: dict) -> None:
        """What one look at a page measured."""
        here = place(now["url"])
        self.shown.setdefault(here, short(now["url"]))
        for f in now["facts"]:
            self.fact(here, f["text"], f"{f['kind']} {here}" if f["kind"] == "side" else "")      # who stands where may differ at every visit
        kinds = self.left.setdefault(here, {})
        for n, c in now["controls"].items():
            item = now["by_number"].get(int(n))
            if not c["away"] and not c["off"] and item:
                kinds.setdefault(now["keys"][n], {"name": called(item), "kind": item["kind"], "family": c["family"], "group": c["group"], "nav": c["nav"], "to": c["to"] and place(c["to"])})
        self.see_given_up(here, now)
        self.first.setdefault(here, texts_with_numbers(now))
        # What testers often forget, once where a page offers it
        for kind, name in [("quit", q["name"]) for q in [now["quit"]] if q] + [("mail" if f["mail"] else "limit", f["name"]) for f in now["limits"]]:
            key, text = f"{kind} {name} {here}", quoted(name)
            if key not in self.hinted:
                self.hinted.add(key)
                self.hints[key] = text
                self.offered.append(key)

    def see_given_up(self, here: str, now: dict) -> None:
        """Whether something that was typed and then given up with Cancel stands on the page after all."""
        texts, fields = [i["name"] for i in now["items"] if i["kind"] != "drawing" and not i["extra"].startswith("=")], fields_of(now)
        for d in list(self.dropped):
            at = fields.get(d["field"])
            d["away"] |= at is None
            if d["text"] and any(d["text"] in t for t in texts):
                self.fact(here, f"{quoted(d['text'][:40])} stands on the page, though it was typed and then given up with {quoted(d['by'])}: was it saved?")
            elif d["away"] and at == d["now"] != d["was"]:
                self.fact(here, f"{d['field'][0]} {quoted(d['field'][1][:40])} has {at.removeprefix('= ')[:60]}, though that was given up with {quoted(d['by'])}: was it saved?")
            else:
                continue
            self.dropped.remove(d)

    def see_cleared(self, here: str, now: dict, button: str) -> None:
        """Whether a text beside an emptied form still tells of what was in it, such as the number of letters left."""
        was, texts = self.first.get(here, {}), texts_with_numbers(now)
        for kind, text in texts.items():
            if kind in was and was[kind] != text and LEFT.search(text):
                self.fact(here, f"after {quoted(button[:40])} the page says {quoted(text[:60])}. Before anything was filled in it said {quoted(was[kind][:60])}")

    def measure_faint(self, now: dict, image: np.ndarray | None) -> None:
        """Text with too little contrast counts only if the picture, where it shows the place, has nothing there that stands out more."""
        here, found = place(now["url"]), []
        for f in now["faint"]:
            key = f"faint {f['text']}"
            if key in self.known or f["view"] and image is None or f["view"] and readable(piece(image, now["wide"], f)):
                continue
            self.known.add(key)
            found.append((f["ratio"], quoted(f["text"]) + f" {f['ratio']:.1f}" + (f" and {f['more']} like it" if f["more"] else "")))
        if found:
            found.sort()
            self.fact(here, f"too faint for its background (contrast to 1, {LEAST_CONTRAST} is the least): " + ", ".join(t for _, t in found[:4])
                      + (f" and {len(found) - 4} more" if len(found) > 4 else ""))

    def measure_hover(self, here: str, found: list[str]) -> None:
        for text in found:
            self.fact(here, text)

    # ---- telling ---------------------------------------------------------
    def news(self) -> list[str]:
        """The facts that were not told yet."""
        new, self.fresh = self.fresh[:MOST_FACTS] + ([f"and {len(self.fresh) - MOST_FACTS} more, see findings"] if len(self.fresh) > MOST_FACTS else []), []
        return new

    def add(self, measured: tuple) -> list[str]:
        """What a look adds to an answer."""
        now, image, hovered = measured
        self.note(now)
        self.measure_faint(now, image)
        self.measure_hover(place(now["url"]), hovered)
        new = self.news()
        return (["Measured:\n" + "\n".join(f"- {text}" for text in new)] if new else []) + self.offers()

    def offers(self) -> list[str]:
        """What a page seen since the last answer offers to try, and was not tried in the same go."""
        new, self.offered = [key for key in self.offered if key in self.hints], []
        quits, limits, mails = ([self.hints[key] for key in new if key.startswith(kind)] for kind in ("quit ", "limit ", "mail "))
        out = [f"change something, then {quits[0]}: it must not be saved"] if quits else []
        if limits:
            out.append(f"values just outside what fits (a digit more, too high, letters) in {', '.join(limits[:4])}{f' and {len(limits) - 4} more' if len(limits) > 4 else ''}")
        if mails:
            out.append(f"an address without its ending (name@example) in {', '.join(mails[:3])}")
        if limits or mails:
            out[-1] += ": it must be refused"
        return ["To try: " + "; ".join(out) + "."] if out else []

    def everything(self) -> str:
        parts = []
        def add(title, lines):
            if lines:
                parts.append(title + "\n" + "\n".join(f"- {line}" for line in lines))
        brief = lambda text: text if len(text) <= 150 else text[:145].rstrip() + " ..."       # all of it was told before
        first = self.missing()
        if first:
            parts.append("Try before you report, with all other fields filled in properly: " + "; ".join(first) + ".")
        facts = [f"{n}. {self.shown[where]}: {brief(text)}" for n, (text, where) in enumerate(list(self.facts.items())[:30], 1)]
        if facts:
            parts.append("Measured. Each of these belongs in your report, unless the page clearly means it that way:\n" + "\n".join(facts))
        # After the automatic round, any other menu is one of a form. That the page stays as it is when a day is chosen there is no news
        dead = [text for key, text in self.dead.items() if key not in self.works and not (self.round and re.search(r'menu ".*" set to ', text))]
        add("Nothing changed after:", dead[:20])
        add("Order, search and filters:", [brief(text) for text in list(self.orders)[:15]])
        add("In the menu:", [f"{name} led to {where}" for name, where in self.leads.items()])
        left = self.untried()
        if left:
            parts.append("Not tried: " + "; ".join(left[:10]) + (f"; and {len(left) - 10} more kinds" if len(left) > 10 else ""))
        return ("What was noted, and what is left. Add what you saw yourself.\n" + "\n".join(parts)
                if parts else "Nothing was noted that needs a second look.")

    def missing(self) -> list[str]:
        """The tests that find the most and are forgotten the most: values that must be refused, and a change that is given up."""
        limits = list(dict.fromkeys(name for key, name in self.hints.items() if key.startswith("limit ")))
        mails = list(dict.fromkeys(name for key, name in self.hints.items() if key.startswith("mail ")))
        return ([f"one digit or letter too many in {', '.join(limits[:5])}"] if limits else []) + ([f"an address without its ending (name@example) in {', '.join(mails[:3])}"] if mails else []) \
            + [f"a change, then {name}" for key, name in self.hints.items() if key.startswith("quit ")]

    def untried(self) -> list[str]:
        """What is left to try, with things of one kind as one. A link to a page that was seen in another way needs no try."""
        out, said = [], set()
        pages = []
        for here, kinds in self.left.items():
            groups: dict[str, list] = {}
            for key, c in kinds.items():
                groups.setdefault(f"{c['kind']} {c['family']}", []).append((key, c))
            for group in groups.values():
                like = len(group) > (2 if group[0][1]["kind"] == "link" else 3)              # a row of days, sizes or chips: one of them stands for all
                if like and any(key in self.tried for key, _ in group):
                    continue
                open_ = [c for key, c in group if key not in self.tried and not any(quoted(n) in c["name"] for n in self.round) and not (c["to"] and c["to"] in self.shown) and re.sub(r"\d+", "0", c["name"]) not in said]
                said |= {re.sub(r"\d+", "0", c["name"]) for c in open_}
                for c in open_[:1] if like else open_:
                    (pages if c["to"] and c["nav"] else out).append(c["name"] + (f" and {len(open_) - 1} like it" if like and len(open_) > 1 else " and others like it" if c["group"] else ""))
        return out + (["menu pages " + ", ".join(p.split(" ", 1)[1] for p in pages[:6])] if pages else [])


def texts_with_numbers(now: dict) -> dict[str, str]:
    """Every short text with a number that is there once, by its words."""
    found = [i["name"] for i in now["items"] if i["kind"] == "text" and len(i["name"]) < 60 and re.search(r"\d", i["name"])]
    count = Counter(re.sub(r"\d+", "0", t) for t in found)
    return {kind: t for t in found if count[kind := re.sub(r"\d+", "0", t)] == 1}


def fields_of(now: dict) -> dict[tuple, str]:
    """What is in each field of a page that can be told apart by its name."""
    count = Counter((i["kind"], i["name"]) for i in now["items"])
    return {(i["kind"], i["name"]): fair(i["extra"]) for i in now["items"] if count[(i["kind"], i["name"])] == 1 and (i["extra"].startswith("=") or "checked" in i["extra"])}


def numbered(notes: list[str], looks: list[tuple[int, dict]]) -> list[str]:
    """One line for each step, because each says what it did. What only one step can have done is told by the look at the page after it,
    unless it was gone again by then. `looks` are the numbers of steps before a look, with the page as it was then."""
    lines, start = [], 0
    for end, page in looks:
        some, there = notes[start:end], keyed(page["items"])
        single = sum(isinstance(n, Said) and bool(n.below) for n in some) == 1
        lines += [whole_line(n, single and all(there.get(k) == v for k, v in n.brought.items())) if isinstance(n, Said) else n for n in some]
        start = end
    return ["\n" + "\n".join(f"{n}. {line}" for n, line in enumerate(lines, 1))] if len(lines) > 1 else lines


def shorter(answer: list, told: bool = False) -> list:
    """An answer without the lines that only say that there is nothing to say."""
    out, empty = [], []
    for n, a in enumerate(answer):
        if a == "Everything else on the page is as it was." or a == "At the end:" and answer[n + 1:n + 2] == [NOTHING]:
            continue
        if isinstance(a, str) and a.startswith("Look after action ") and answer[n + 1:n + 2] == [NOTHING]:
            empty.append(a.removeprefix("Look after action ").rstrip(":"))
        elif a != NOTHING:
            out.append(a)
        elif not told:                         # steps have already said what they did
            out.append(a)
    return out + ([f"Nothing new in the look{'s' if len(empty) > 1 else ''} after action {', '.join(empty)}."] if empty else [])


# ---- looking and acting --------------------------------------------------
def survey(link, picture_width: int, scale: float, page: dict | None = None, full: bool = True) -> dict:
    """The page's text and controls, together with all that is measured on it."""
    for left in range(4, -1, -1):
        try:
            now = link._run(f"{SURVEY}({'true' if full else 'false'})")
            break
        except (LinkLost, NoAnswer):
            raise
        except BrowserProblem:                 # one page is just being replaced by the next
            if not left:
                raise
            link.listen(0.3)
    page = page or read_page(link, picture_width, scale)
    now["best"] = now["lists"].get(now["best"])
    now["items"], now["scale"] = page["items"], picture_width / now["wide"] / scale
    now["by_number"] = {i["n"]: i for i in page["items"] if i.get("n")}
    for c in now["controls"].values():
        c["to"] = c.get("to") or ""
    now["keys"] = {}
    for n, c in now["controls"].items():
        item = now["by_number"].get(int(n)) or {"kind": "", "name": ""}
        nameless = NAMELESS.match(item["name"])
        # Things in the menu are the same on every page. A number in a name, such as of a page or an order, makes no other kind of control
        named = c["family"] + re.sub(r"\d+", "0", item.get("aside", "")) if nameless else re.sub(r"\d+", "0", item["name"])[:80]
        now["keys"][n] = ("" if c["nav"] else place(now["url"]) + " ") + (c["group"] or f'{item["kind"]} {named}')
    return now


def hover(link, notebook: Notebook, image_of=None) -> list[str]:
    """Controls whose text can no longer be read while the mouse is over them. The browser is asked to show them so, which leaves the page
    itself as it is, and is asked to stop that at the end."""
    found = ask_again(link, f"{HOVER}('list')") or []
    new = [f for f in found if f["key"] not in notebook.hovered][:MOST_HOVER]
    if not new:
        return []
    notebook.hovered |= {f["key"] for f in new}
    if len(notebook.hovered) > 5000:
        notebook.hovered.clear()
    fine = [f for f in new if f["t"] and f["ratio"] is not None and f["ratio"] >= LEAST_CONTRAST]
    if not fine:
        return []
    stream, link.stream = link.stream, None    # what shows for this moment is not the work of a step
    out = []
    try:
        suspects = [f for f, now in zip(fine, over(link, [f["i"] for f in fine])[0]) if worse(f, now)]
        for f in suspects[:6]:                 # each once more, alone, and with a picture
            (now,), image, wide = over(link, [f["i"]], True)
            place_ = now if now and now["t"] else f            # text that vanished: where it stood
            if worse(f, now) and (not place_["view"] or not readable(piece(image, wide, place_))):
                out.append(unreadable(f["t"], f["ratio"], now["ratio"]))
    except (LinkLost, NoAnswer):
        raise
    except BrowserProblem:                     # the page went on meanwhile
        pass
    finally:
        link.stream = stream
    return out


def worse(was: dict, now: dict | None) -> bool:
    """Whether text that could be read no longer can. Not where that is uncertain, or a picture took its place."""
    if not now or now["ratio"] is None or not now["t"] and now.get("other") or now["t"] and not now["bare"]:
        return False
    return now["ratio"] < LEAST_CONTRAST and now["ratio"] < 0.7 * was["ratio"]


def unreadable(text: str, was: float, now: float) -> str:
    return f"unreadable with the mouse over it: {quoted(text)} (contrast {now:.1f} to 1, otherwise {was:.1f})"


def over(link, which: list[int], picture: bool = False) -> tuple:
    """How these controls look with the mouse over them."""
    asked = json.dumps(which)
    group = "changeview hover"
    link.call("DOM.enable")
    try:
        link.call("CSS.enable")
        link.call("DOM.getDocument", depth=0)
        family = link.call("Runtime.evaluate", expression=f"{HOVER}('family', {asked})", objectGroup=group)["result"].get("objectId")
        parts = link.call("Runtime.getProperties", objectId=family, ownProperties=True)["result"] if family else []
        for p in parts:
            if p["name"].isdigit() and (thing := p.get("value", {}).get("objectId")):
                node = link.call("DOM.requestNode", objectId=thing).get("nodeId")
                if node:
                    link.call("CSS.forcePseudoState", nodeId=node, forcedPseudoClasses=["hover"])
        wait = (ask_again(link, f"{HOVER}('wait', {asked})") or 0) / 1000 + 0.05
        link.listen(wait)
        now = link._run(f"{HOVER}('look', {asked})")
        image = link.picture() if picture else None
        wide = link._run("innerWidth")
    finally:
        link.call("CSS.disable")               # with that, the browser forgets it all
        link.call("DOM.disable")
        link.call("Runtime.releaseObjectGroup", objectGroup=group)
    link.listen(wait + 0.05)
    return now, image, wide


def measure(link, image: np.ndarray, scale: float, page: dict, notebook: Notebook) -> tuple:
    """All that a look measures, to be noted once it is certain which website it was."""
    return survey(link, image.shape[1], scale, page), image, hover(link, notebook)


class CheckHands(WebHands):
    """Says of every step what it did, also when that was nothing."""

    def __init__(self, link, picture_width: int, small_scale: float, whole_map, notebook: Notebook):
        super().__init__(link, picture_width, small_scale, whole_map)
        self.notebook, self.sent, self.waiting = notebook, {}, set()
        self.who, self.shot, self.typed, self.y = None, None, "", 0
        self.ringed: list = []
        self.searching = False                 # whether what was typed last went into a search
        link.watch = self.heard
        link.call("Network.enable")

    def heard(self, method: str, given: dict) -> None:
        """Requests to the website, so that a slow answer is not taken for no answer."""
        number = given.get("requestId")
        if method == "Network.requestWillBeSent" and given.get("type") in SAME_SITE_TYPES:
            asked = given.get("request") or {}
            self.sent[number] = [asked.get("method", ""), asked.get("url", ""), 0]
            self.waiting.add(number)
        elif method == "Network.responseReceived" and number in self.sent:
            self.sent[number][2] = (given.get("response") or {}).get("status", 0)
        elif method in ("Network.loadingFinished", "Network.loadingFailed"):
            self.waiting.discard(number)

    def look_over(self, full: bool = True) -> dict:
        now = survey(self.link, self.width, self.scale, None, full)
        self.notebook.note(now)
        if full:
            unseen = any(f["view"] and f"faint {f['text']}" not in self.notebook.known for f in now["faint"])
            self.notebook.measure_faint(now, self.link.picture() if unseen else None)
        return now

    def settle(self, least: float = 0.0, quiet: float = 0.4) -> None:
        began = time.monotonic()
        until_still(self.link, 4.0, quiet)
        while time.monotonic() - began < MOST_WAIT and self.waiting:
            self.link.listen(0.1)
            if not self.waiting:
                until_still(self.link, 2.0, 0.3)
        while time.monotonic() - began < least and not calm.sure(self.link):
            self.link.listen(0.1)

    def calm_picture(self) -> np.ndarray:
        """The picture once it stands still: a picture that is only just loading or fading in is not the work of the next step."""
        still = calm.sure(self.link)
        last = self.link.picture()
        for _ in range(0 if still else 6):
            self.link.listen(0.12)
            now = self.link.picture()
            if not really_differs(now, last).any():
                return now
            last = now
        return last

    def _click(self, x: float, y: float, times: int = 1) -> None:
        """The pointer goes there first, so that what only lights up under it does not count as a result."""
        self.point(x, y)
        self.y = ask_again(self.link, "scrollY") or 0
        self.same_place()
        super()._click(x, y, times)

    def same_place(self) -> None:
        """Measuring takes a moment, in which the page can go to another website. So this is asked once more right before anything is done."""
        if elsewhere := self.elsewhere():
            raise BrowserProblem(elsewhere.removeprefix("STOPPED: ").removesuffix(". The steps from here on were not done"))

    def point(self, x: float, y: float) -> None:
        """Move the pointer there, and see whether the text under it can still be read."""
        ask = f"{HOVER}('at', {x!r}, {y!r})"
        was = ask_again(self.link, ask)
        self._mouse("mouseMoved", x, y)
        self.link.listen(0.02 if calm.sure(self.link) else 0.2)
        self.shot = self.calm_picture()
        if was and was["t"] and was["ratio"] and was["ratio"] >= LEAST_CONTRAST:
            now = ask_again(self.link, ask)
            if now and now["name"] == was["name"] and worse(was, now) and not readable(piece(self.shot, ask_again(self.link, "innerWidth") or self.shot.shape[1], now if now["t"] else was)):
                self.notebook.measure_hover(place(self.before["url"]), [unreadable(was["t"], was["ratio"], now["ratio"])])

    def do(self, step: WebStep, x: float, y: float) -> str:
        if step.do in ("click", "double_click", "drag"):
            self.who = self.recognize(f"{x!r}, {y!r}, false")
        if step.do == "move":
            self.point(x, y)
        return super().do(step, x, y)

    def recognize(self, where: str) -> dict | None:
        """What is about to be used. In a menu, an entry and the link in it are both controls: the one that was listed counts."""
        who = ask_again(self.link, f"{WHO}({where})")
        if who:
            who["n"] = next((n for n in who["around"] if n in self.before["by_number"]), who["n"])
        return who

    def slide(self, text: str) -> str:
        """Move a slider the page drew itself, by dragging it and then with the arrow keys."""
        at = self.link._run(SLIDE)
        wanted = number_in(text)
        if not at or at["now"] is None or wanted is None or not at["min"] <= wanted <= at["max"]:
            raise BrowserProblem(f"this slider takes a number from {at['min']:g} to {at['max']:g}" if at else "the slider is no longer there")
        if at["max"] > at["min"] and at["long"] > 0:
            move = (wanted - at["now"]) / (at["max"] - at["min"]) * at["long"]
            tx, ty = (at["x"], at["y"] - move) if at["vertical"] else (at["x"] + move, at["y"])
            self._mouse("mouseMoved", at["x"], at["y"])
            self.same_place()
            self._mouse("mousePressed", at["x"], at["y"], button="left", buttons=1, clickCount=1)
            for part in (0.4, 0.8, 1):
                self._mouse("mouseMoved", at["x"] + (tx - at["x"]) * part, at["y"] + (ty - at["y"]) * part, button="left", buttons=1)
            self._mouse("mouseReleased", tx, ty, button="left", clickCount=1)
            self.link.listen(0.15)
        for _ in range(40):
            now = (self.link._run(SLIDE) or {}).get("now")
            if now is None or now == wanted:
                break
            self._key("right" if now < wanted else "left")
            self.link.listen(0.03)
            after = (self.link._run(SLIDE) or {}).get("now")
            if after == now or after is None or abs(after - wanted) > abs(now - wanted):
                break
        now = (self.link._run(SLIDE) or {}).get("now")
        return "moved the slider" + ("" if now == wanted else f" to {now:g}, the nearest it took") if now is not None else "moved the slider"

    def take(self, step: WebStep) -> str:
        if step.do in ("scroll", "overview") or step.on_map:
            return super().take(step)
        before = self.before = self.look_over(False)
        self.ringed = []
        self.who, self.shot, self.y, boxes = None, None, before["y"], len(self.link.box_notes)
        self.sent.clear(), self.waiting.clear()
        named = step.name or step.n
        filling = step.do == "set" or named and step.text and step.do in ("type", "click")
        slider = False
        if filling:
            try:
                find(self.link, step.name, step.near, which=step.which, number=step.n)
                self.who = self.recognize("0, 0, true")
                slider = bool(self.who and self.who["role"] == "slider" and self.who["tag"] != "INPUT")
                item = before["by_number"].get((self.who or {}).get("n"))      # written again, it is no longer given up
                self.notebook.dropped = [d for d in self.notebook.dropped if d["text"] != step.text.strip() and not (item and d["field"] == (item["kind"], item["name"]))]
            except (LinkLost, NoAnswer):
                raise
            except BrowserProblem:             # the next line says what is the matter with it
                pass
        if step.do in ("key", "type"):
            self.shot = self.calm_picture()
            self.ringed = [] if step.text.lower().endswith("tab") else ask_again(self.link, RINGED) or []       # a key makes the ring around what has the cursor show
        if step.do in ("key", "type", "drag", "click", "double_click", "move"):
            self.same_place()
        if slider:
            self.same_place()
            note = f'set "{step.name}"' if step.name else f"set #{step.n}"
            moved = self.slide(step.text)
            note += moved.removeprefix("moved the slider")
        else:
            note = super().take(step)
            if filling and (self.who or {}).get("tag") not in ("INPUT", "SELECT", "TEXTAREA"):       # the name also fits something that is no field
                self.who = self.recognize("0, 0, true") or self.who
        self.settle(quiet=0.2 if filling and not slider else 0.4)       # filling in has already waited for the page
        after = self.look_over()
        self.brought: dict = {}
        rest, below = self.effect(step, filling, before, after, boxes)
        if rest.startswith(("nothing changed", "no words changed", "only it looks")) and not self.link.box_notes[boxes:]:     # look once more before saying so
            self.settle(SURE_AFTER)
            after = self.look_over()
            rest, below = self.effect(step, filling, before, after, boxes)
        effect = "; ".join(p for p in (rest, below) if p)
        if step.do in ("click", "key") and not filling and effect and not effect.startswith("nothing changed"):
            self.typed = ""                    # the search is over, and what the next step does to the list has nothing to do with it
        self.remember(step, filling, before, after, effect, note)
        self.give_up(step, filling, before, after)
        pressed = before["by_number"].get((self.who or {}).get("n"))
        if step.do == "click" and not filling and pressed and CLEARS.search(pressed["name"]):
            self.notebook.see_cleared(place(after["url"]), after, pressed["name"])
        self.notebook.measure_hover(place(after["url"]), hover(self.link, self.notebook))
        said = Said(f"{note} -> {effect}" if effect else note)
        said.note, said.rest, said.below, said.facts, said.brought = note, rest, below, self.notebook.news(), self.brought
        return said

    def give_up(self, step: WebStep, filling: bool, before: dict, after: dict) -> None:
        """Keep track of what was changed in a form and then given up, and of values outside the limits of a field."""
        book, who, here = self.notebook, self.who or {}, place(before["url"])
        n = who.get("n")
        item = before["by_number"].get(n) or after["by_number"].get(n)
        if filling and item and not who.get("secret"):
            for f in before["limits"]:
                if f["n"] == n and outside_of(f, step.text) and (not f["mail"] or re.fullmatch(r"[^\s@]+@[^\s@.]+", step.text.strip())):      # an address without its ending gets through most often
                    book.hints.pop(f"{'mail' if f['mail'] else 'limit'} {f['name']} {here}", None)
            text = step.text.strip()
            typed = len(text) > 3 and who.get("tag") in ("INPUT", "TEXTAREA") and who.get("type") not in ("checkbox", "radio", "range", "date", "time", "color")
            field = (item["kind"], item["name"])
            was, now = fields_of(before).get(field), fields_of(after).get(field)
            if before["quit"] and n in before["quit"]["fields"] and was is not None and now not in (None, was):
                there = typed and any(text in i["name"] for i in before["items"])
                book.edits = [e for e in book.edits if e["field"] != field] + [{"field": field, "was": next((e["was"] for e in book.edits if e["field"] == field), was), "now": now,
                                                                             "text": text if typed and not there else "", "away": False}]
        elif step.do in ("click", "key") and not filling and book.edits:
            quit = before["quit"]
            if quit and n == quit["n"] and step.do == "click":
                book.hints.pop(f"quit {quit['name']} {here}", None)
                book.dropped = (book.dropped + [{**e, "by": quit["name"]} for e in book.edits if e["now"] != e["was"]])[-20:]
                book.see_given_up(place(after["url"]), after)
                book.edits = []
            elif not after["quit"] or who.get("type") == "submit" or who.get("tag") == "BUTTON" and n not in (quit or {}).get("fields", ()):
                book.edits = []                # saved, or another form

    # ---- saying what a step did ------------------------------------------
    def effect(self, step: WebStep, filling: bool, before: dict, after: dict, boxes: int) -> tuple[str, str]:
        """What a step did: first what only this line will tell, then what a look at the page tells as well."""
        who, said, below = self.who or {}, [], []
        if self.link.box_notes[boxes:]:
            said.append("a pop-up box opened")
        typed = step.text if filling and (who.get("tag") in ("INPUT", "TEXTAREA") and who.get("type") not in ("checkbox", "radio", "range", "date", "time")) or step.do == "type" else ""
        typed = "" if who.get("secret") else typed
        if typed:
            self.searching = bool(who.get("search"))
        ours = self.searching or step.do == "click" and not filling and bool(SEARCH_BUTTON.search(who.get("text", "")))
        search = (typed or (self.typed if step.do in ("click", "key") else "")) if ours else ""
        old, new = self.list_of(who, before, after)
        one, two = urlsplit(before["url"]), urlsplit(after["url"])
        moved = one[:3] != two[:3] or one.fragment.split("?")[0] != two.fragment.split("?")[0]
        if moved and before["heading"] == after["heading"] and before["heading"]:      # the same page noted something in its address, such as a filter
            said.append(f"the address is now {short(after['url'])}")
        elif moved or one.query != two.query and before["heading"] != after["heading"]:
            other = after["heading"] or after["title"]
            said.append(f"went to {short(after['url'])}" + (f" {quoted(other)}" if other and plain(other) != plain(who.get("text", "")) else ""))
            if search and all(w in plain(unquote(after["url"])) for w in re.findall(r"\w{2,}", plain(search))):
                found = search_note(search, after["best"])
                said += [found] if found and not found.startswith("0 of") and not (after["best"] and found.startswith(f"{len(after['best']['items'])} of")) else []      # none at all: more likely another list
                self.typed = ""
            return self.with_order(step, who, before, after, "; ".join(said)), ""
        a, b = keyed(before["items"]), keyed(after["items"])
        # Things in a list are told by the list, not one by one
        listed = {plain(t) for l in (old, new) if l for i in l["items"] for t in [i["text"], *i["cols"].values()]}
        inside = lambda k: k[0] == "row" or any(plain(k[1])[:60] and plain(k[1])[:60] in t for t in listed)
        own = {"unnamed" if NAMELESS.match(i["name"]) else i["name"] for n, i in before["by_number"].items() if n == who.get("n")}
        for k in [k for k in a if k in b and a[k] != b[k]][:4]:
            if filling and k[1] in own:
                if step.do in ("set", "type", "click") and k[0] == "field" and typed and b[k] not in (f'= "{step.text}"', f'= "{step.text[:200]}"', "= (hidden)"):
                    said.append(f"it now holds {b[k].removeprefix('= ')}")
                continue
            if len(below) > 3:
                break
            name = f'{k[0]} {quoted(k[1][:40])}'
            one, two = (v[k].removeprefix("=").strip() or "empty" for v in (a, b))
            self.brought[k] = b[k]
            below.append(f"{name}: {one[:60]} -> {two[:60]}" if a[k] and b[k] else f"{name} now {b[k] or 'no longer ' + a[k]}")
        # What is only covered for a while, for example by a message, neither came nor went
        there = lambda now, other: {(i["kind"], i["name"]) for n, i in now["by_number"].items() if str(n) in other["controls"] and n not in other["by_number"]}
        kept, was = there(before, after), there(after, before)
        come, gone = [k for k in b if k not in a and not inside(k) and k[:2] not in was], [k for k in a if k not in b and not inside(k) and k[:2] not in kept]
        gone = [k for k in gone if k[:2] not in self.notebook.passing]
        self.notebook.passing |= {k[:2] for k in come if k[0] == "text"}
        self.brought |= {k: b[k] for k in come[:2]}
        name = lambda k: (f"{k[0]} " if k[0] != "text" else "") + quoted(k[1][:60])
        if come:
            below.append("new: " + ", ".join(map(name, come[:2])) + (f" and {len(come) - 2} more" if len(come) > 2 else ""))
        if gone and not come:                  # what came says enough
            below.append("gone: " + ", ".join(map(name, gone[:2])) + (f" and {len(gone) - 2} more" if len(gone) > 2 else ""))
        if old and new:
            one, two = [i["text"] for i in old["items"]], [i["text"] for i in new["items"]]
            same = one == two
            if not same:
                said.append(f"the list went from {len(one)} to {len(two)} things" if len(one) != len(two) else "the list has the same things in another order" if sorted(one) == sorted(two)
                            else f"other things in the list, {len(two)} as before" if len(set(one) & set(two)) < len(one) else "the list changed")
                added = not Counter(one) - Counter(two)
                if search and not added and step.do != "double_click":
                    found = search_note(search, new)
                    if found:
                        said.append(found)
                        self.notebook.orders.setdefault(f'{short(after["url"])}: searched for "{search[:40]}": {found}')
                if search:
                    self.typed = ""
            elif filling and (who.get("type") in ("checkbox", "radio", "range") or who.get("role") in ("slider", "checkbox", "radio", "switch") or who.get("tag") == "SELECT"):
                said.append(f"the list of {len(one)} things stayed the same")
        if typed:
            self.typed = typed
        said += [beyond] if filling and (beyond := self.beyond(who, step.text, after)) else []
        outside = self.outside(who, after, new)
        said += [outside] if outside else []
        text = self.with_order(step, who, before, after, "; ".join(said))
        below = "; ".join(below)
        if text or below or step.do == "move" or filling and who.get("tag") != "BUTTON" and who.get("tag") != "A":
            return text, below
        if step.do == "type" or who.get("tag") in ("SELECT", "TEXTAREA") or who.get("tag") == "INPUT" and who.get("type") not in ("button", "submit", "checkbox", "radio"):
            return "", ""
        if abs(after["y"] - self.y) > 20:
            return "the page scrolled", ""
        why = ""
        if who.get("here"):
            why = f": this link leads to the page you are on, {short(after['url'])}"
        elif who.get("beside") and str(who["beside"].get("value") or "").strip():
            side = who["beside"]
            called_ = called(before["by_number"].get(who.get("n")) or {"kind": "", "name": ""}).lower()
            limit = " its lowest" if side.get("min") == side["value"] and re.search(r"minus|decre|less|down|remove|[-\u2212\u2013]\W*$", called_) else ""
            limit = " its highest" if side.get("max") == side["value"] and re.search(r"plus|incre|more|up\b|add|\+", called_) else limit
            why = f": the number beside it is still {side['value']}" + (f",{limit}" if limit else "")
        left = any(k[:2] in self.notebook.passing and k not in b for k in a)      # a message from before went away meanwhile, and other things moved up
        seen = "" if left else self.visible_change(who, after)
        if seen:
            return f"{seen}{why}", ""
        host = ".".join(urlsplit(after["url"]).netloc.split(":")[0].split(".")[-2:])
        asked = [s for s in self.sent.values() if urlsplit(s[1]).netloc.split(":")[0].endswith(host)]
        if asked:
            why += f"{';' if why else ','} but it sent a request to the website ({asked[-1][0]} {urlsplit(asked[-1][1]).path[:50]}, answer {asked[-1][2] or 'none'})"
        elif after["store"] != before["store"]:
            why += f"{';' if why else ','} but it kept something in the browser's storage"
        if left:
            why += " (only the message from before went away)"
        return "nothing changed" + why, ""

    @staticmethod
    def beyond(who: dict, text: str, after: dict) -> str:
        """A number that a field keeps although it is outside what the field itself says it takes."""
        limit = next((f for f in after["limits"] if f["n"] == who.get("n")), None)
        item, value = after["by_number"].get(who.get("n")), number_in(text) if re.fullmatch(r"\s*-?\d+([.,]\d+)?\s*", text) else None
        if not limit or not item or value is None or fair(item["extra"]) != f'= "{text}"':
            return ""
        low, high = limit["min"], limit["max"]
        if low is not None and value < low or high is not None and value > high:
            return f"{value:g} is outside its {f'{low:g} to {high:g}' if low is not None and high is not None else f'least, {low:g}' if low is not None else f'most, {high:g}'}"
        return ""

    @staticmethod
    def list_of(who: dict, before: dict, after: dict) -> tuple[dict | None, dict | None]:
        """The list this step was about, before and after it: the one that changed, or else the largest."""
        both = [(old, after["lists"][n], n) for n, old in before["lists"].items() if n in after["lists"]]
        changed = [p for p in both if [i["text"] for i in p[0]["items"]] != [i["text"] for i in p[1]["items"]]]
        # A panel with filters is a list too, and may show the slider's own number or empty its search field: the list meant is another one
        apart = [p for p in changed if p[2] not in who.get("inside", ())]
        beside = lambda p: p[0] is not before["best"] and len(p[0]["items"]) == len(p[1]["items"]) and not p[0]["key"].endswith(">TR")
        changed = [p[:2] for p in apart or changed if p in apart or not beside(p)]
        own = [(before["lists"][who["table"]], after["lists"][who["table"]])] if who.get("table") and who["table"] in before["lists"] and who["table"] in after["lists"] else []
        if own or changed:
            return max(own or changed, key=lambda p: max(len(p[0]["items"]), len(p[1]["items"])))
        main = next((p[:2] for p in both if p[0] is before["best"]), None)
        return main or (before["best"], after["best"])       # drawn again from nothing, or another page

    def visible_change(self, who: dict, after: dict) -> str:
        """Whether the picture changed where the text did not, such as a star that fills."""
        now = self.link.picture()
        if self.shot is None or now.shape != self.shot.shape:
            return ""
        mask = really_differs(now, self.shot)
        item, k = after["by_number"].get(who.get("n") or -1), now.shape[1] / after["wide"]
        rings = [[v * self.scale for v in item["box"]]] if item else []
        rings += [[v * k for v in who["lit"]]] if who.get("lit") else []
        rings += [[v * k for v in self.ringed]] if self.ringed else []
        edge = 8 * k
        for x, y, w, h in rings:               # a pressed button gets a ring around it, and the one pressed before loses it
            mask[max(0, round(y - edge)):max(0, round(y + h + edge)), max(0, round(x - edge)):max(0, round(x + w + edge))] = 0
        if cv2.countNonZero(mask) < 60:
            code = (self.link._run(f"({WHO})(0, 0, {who['n']})") or {}).get("code") if who.get("n") else None
            return "only it looks different itself, nothing else changed" if code and code != who.get("code") else ""
        x, y, w, h = (v / self.scale for v in cv2.boundingRect(mask))
        return f"no words changed, but the picture did at x={x:.0f}, y={y:.0f}, {w:.0f}x{h:.0f}"

    def with_order(self, step: WebStep, who: dict, before: dict, after: dict, text: str) -> str:
        choice = ""
        if who.get("tag") == "SELECT":
            item = after["by_number"].get(who.get("n")) or before["by_number"].get(who.get("n"))
            choice = fair(item["extra"]).removeprefix("= ") if item else step.text
        elif step.do == "click" and who.get("control"):
            choice = who.get("text", "")
        found = self.list_of(who, before, after)[1]
        note, right = order_note(choice, found) if len(choice) < 60 else ("", True)
        if not note and step.do == "click" and who.get("column") is not None:
            note, right = header_note(who["column"], found)
        if not right:
            self.notebook.orders.setdefault(f"{short(after['url'])}: {note}")
        if note:                               # that says it better
            text = re.sub(r"(^|; )(other things in the list, \d+ as before|the list changed|the list has the same things in another order)", "", text).removeprefix("; ")
        return "; ".join(t for t in (text, note) if t)

    def outside(self, who: dict, after: dict, found: dict | None) -> str:
        """Amounts in the list that a pair of sliders should have left out."""
        info = after["controls"].get(str(who.get("n")), {})
        if not info.get("slider") or not found:
            return ""
        pair = [number_in(str(c["slider"][0])) for c in after["controls"].values() if c["slider"] and c["slider"][1] == info["slider"][1]]
        if len(pair) != 2 or None in pair:
            return ""
        low, high = sorted(pair)
        for k in found["common"]:
            shown = [v for v in column(found["items"], k) if MONEY.search(v) and number_in(v) is not None]
            if len(shown) >= 0.8 * len(found["items"]):
                out = [v for v in shown if not low <= number_in(v) <= high]
                if out:
                    note = f"the sliders say {low:g} to {high:g}, and {len(out)} of {len(shown)} things listed are outside that: {sample(out)}"
                    self.notebook.orders.setdefault(f"{short(after['url'])}: {note}")
                    return note
                return f"all listed are within {low:g} to {high:g}"
        return ""

    def remember(self, step: WebStep, filling: bool, before: dict, after: dict, effect: str, note: str) -> None:
        book, who = self.notebook, self.who or {}
        n = str(who.get("n") or "")
        key = before["keys"].get(n) or after["keys"].get(n)
        if step.do == "key":
            single = f"{place(before['url'])} {note}"
            if effect.startswith("nothing changed"):
                book.dead.setdefault(single, f"{short(before['url'])}: {note}")
            elif effect:
                book.works.add(single)
        if not key or step.do == "move":
            return
        book.tried.add(key)
        item, info = before["by_number"].get(int(n)) or after["by_number"].get(int(n)), before["controls"].get(n) or {}
        name = called(item) if item else note
        # One of a kind may do nothing while the others work, so this goes by the name and not by the kind
        single = f"{place(before['url'])} {name}"
        if effect.startswith("nothing changed") or effect.startswith("no words changed") and who.get("beside") or "stayed the same" in effect and "new:" not in effect and "all listed are within" not in effect:
            detail = effect.removeprefix("nothing changed").lstrip(":;, ")
            if detail.endswith((", its lowest", ", its highest")) or "this link leads to the page you are on" in detail:
                return                         # that is as it should be
            book.dead.setdefault(single, f"{short(before['url'])}: {name}" + (f" set to {step.text[:30]!r}" if filling and not who.get("secret") else "") + (f" ({detail})" if detail else ""))
        elif effect:
            book.works.add(single)
        led = plain(f"{unquote(after['url'])} {after['heading']}")
        if info.get("nav") and who.get("href") and item and after["heading"] and not any(w[:5] in led for w in re.findall(r"\w{3,}", plain(item["name"]))) and urlsplit(after["url"]).path + urlsplit(after["url"]).fragment not in ("/", ""):
            book.leads[f'"{item["name"][:40]}"'] = f"{short(after['url'])}" + (f' "{after["heading"]}"' if after["heading"] else "")
