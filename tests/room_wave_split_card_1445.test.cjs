// #1445 (B48, צל; חבילת 01/12 פריט 10): הכרטיס "גלים לפי יכולת" בדף הסבב -- רק כשיש יותר מיכולת אחת, ואומר שהסבב לא השתנה.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');

const src = consoleJs();
const grab = (from, to) => { const i = src.indexOf(from), j = src.indexOf(to, i); assert.ok(i >= 0 && j > i, from); return src.slice(i, j + to.length); };
const ctx = vm.createContext({
  esc: String, ltr: (t) => `<bdi dir="ltr">${t}</bdi>`,
  UI: {pill: (tone, t) => `<pill ${tone}>${t}</pill>`,
       datagrid: ({columns, rows}) => `<grid ${columns.join('|')}>${rows.map((r) => r.cells.join('|')).join('\n')}</grid>`,
       card: ({title, small, body}) => `<card ${title}|${small}>${body}</card>`},
});
vm.runInContext(grab('const WAVE_SPLIT_KIND_HE', 'function roomNetCard') .replace(/function roomNetCard$/, ''), ctx);
const card = (r) => vm.runInContext('roomWaveSplitCard', ctx)(r);
const W = (o) => ({wave_split: {mode: 'shadow', one_s: 1860, split_s: 1200, ran: 'one', waves: [
  {kind: 'fast', eta_s: 360, machines: [{name: 'משכפל-1', mbps: 9000, source: 'reported', drawers: 3}]},
  {kind: 'slow', eta_s: 840, machines: [{name: 'משכפל-2', mbps: 900, source: 'assumed', drawers: 15}]}], ...o}});

test('no wave_split (one capability, or the brain did not decide) means no card', () => {
  assert.equal(card({}), '');
  assert.equal(card(null), '');
  assert.equal(card({wave_split: {waves: [{kind: 'fast', machines: []}]}}), '');
});
test('the card shows each wave with its drawers, rate and forecast, and says the round did not change', () => {
  const html = card(W());
  assert.match(html, /גלים לפי יכולת\|המוח, מצב צל: מציג מה היה קורה, לא משנה את הסבב/);
  assert.match(html, /<b>גל 1<\/b> <pill ok>מהיר<\/pill>\|משכפל-1 · 3 מגירות\|קצב עד <bdi dir="ltr">9000Mb\/s<\/bdi>\|כ-6 דקות/);
  assert.match(html, /<b>גל 2<\/b> <pill info>איטי<\/pill>\|משכפל-2 · 15 מגירות\|קצב עד <bdi dir="ltr">900Mb\/s<\/bdi> \(הונח\)\|כ-14 דקות/);
  assert.match(html, /חזוי עם פיצול: 20 דקות\. גל אחד בקצב האיטי: 31 דקות\./);
  assert.match(html, /בפועל רץ רק גל אחד\. המנוע משדר זרם אחד בכל פעם, ולכן הגלים רצים בזה אחר זה, המהירים קודם/);
});
test('a number the brain did not record is "not measured", never zero', () => {
  const html = card(W({one_s: null, split_s: null, waves: [
    {kind: 'fast', eta_s: null, machines: [{name: 'a', mbps: null, drawers: null}]}, {kind: 'slow', eta_s: null, machines: [{name: 'b', mbps: 900, drawers: 2}]}]}));
  assert.equal((html.match(/לא נמדד/g) || []).length >= 4, true);
  assert.doesNotMatch(html, /כ-0|0 דקות/);
});
test('the card sits between the network card and the room grid', () => {
  assert.match(src, /roomNetCard\(r\) \+ roomWaveSplitCard\(r\) \+ roomGridCard\(kids\)/);
});
