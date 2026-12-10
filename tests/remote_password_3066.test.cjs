// #3066: "שנה סיסמה" בתפריט החשבון של מצב שלט (מוקאף 01/12). רק לעצמך (נדב 10/10): אותם שדות כמו "שינוי סיסמה"
// בקונסולה, והבקשה היא POST ל-/api/console/remote/me/password עם הנוכחית והחדשה, בלי שם משתמש.
// מריצים את remote.js ב-vm מול document ו-fetch מזויפים: פותחים את התפריט, את הגיליון, ממלאים ושולחים.
// "הוחלפה" רק כשהשרת החזיר ok:true (עיקרון 5); שגיאה נשארת בגיליון.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const src = fs.readFileSync(path.resolve(__dirname, '../server/static/remote.js'), 'utf8');

const tick = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };

async function phone(role, answerPw) {
  const app = {innerHTML: '', handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; }, querySelectorAll: () => []};
  const fields = {};
  const field = (id) => fields[id] || (fields[id] = {id, value: '', type: 'password', disabled: false});
  const posts = [];
  const document = {
    getElementById: (id) => id === 'app' ? app : (/^pw[cnks]$/.test(id) ? field(id) : null),
    querySelector: () => ({content: '1'}),
    addEventListener() {}, activeElement: null, visibilityState: 'visible',
  };
  const fetch = async (url, o) => {
    if (o && o.method === 'POST') posts.push({url, body: JSON.parse(o.body || 'null')});
    if (url.endsWith('/me/password')) { const [status, body] = answerPw; return {status, ok: status === 200, text: async () => JSON.stringify(body)}; }
    const body = url.endsWith('/me') ? {username: 'yossi', role} : {machines: [], round: null};
    return {status: 200, ok: true, text: async () => JSON.stringify(body)};
  };
  const ctx = vm.createContext({console, document, fetch, location: {protocol: 'https:', host: 'srv', hostname: 'srv'}, window: {},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, Date, Math, JSON, Number, String, Array, Object, Promise, Error, isNaN});
  vm.runInContext(src, ctx);
  await tick();
  const click = (dataset) => app.handlers.click({target: {closest: () => ({dataset, getAttribute: () => null})}, stopPropagation() {}});
  const type = (id, value) => { field(id).value = value; app.handlers.input({target: field(id)}); };
  const submit = async () => { app.handlers.submit({preventDefault() {}, target: {id: 'pwf'}}); await tick(); };
  return {app, posts, click, type, submit, field};
}

for (const role of ['deploy', 'admin']) {
  test(`the account menu of ${role} carries "שנה סיסמה", and it opens the console's three fields`, async () => {
    const p = await phone(role, [200, {ok: true}]);
    p.click({act: 'menu'});
    assert.match(p.app.innerHTML, /data-act="pw"[^]*?שנה סיסמה/);
    p.click({act: 'pw'});
    const html = p.app.innerHTML;
    assert.match(html, /<h3>שינוי סיסמה<\/h3>/);
    for (const label of ['סיסמה נוכחית', 'סיסמה חדשה', 'אימות הסיסמה החדשה']) assert.ok(html.includes(label), label);
    assert.doesNotMatch(html, /שם משתמש/);                        // yourself only: no user to pick
    assert.doesNotMatch(html, /class="btn red"/);                  // not a destructive action
  });
}

test('save posts your own current and new password to the remote prefix, and says so only on ok:true', async () => {
  const p = await phone('deploy', [200, {ok: true}]);
  p.click({act: 'menu'}); p.click({act: 'pw'});
  p.type('pwc', 'deploy-pass-1'); p.type('pwn', 'New-pass-77!'); p.type('pwk', 'New-pass-77!');
  assert.equal(p.field('pws').disabled, false);
  await p.submit();
  const sent = p.posts.filter((x) => x.url === '/api/console/remote/me/password');
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0].body, {current_password: 'deploy-pass-1', new_password: 'New-pass-77!'});
  assert.match(p.app.innerHTML, /הסיסמה הוחלפה/);
  assert.doesNotMatch(p.app.innerHTML, /<h3>שינוי סיסמה<\/h3>/);    // the sheet closed
});

test('a refusal stays in the sheet with the server text; no "changed"', async () => {
  const p = await phone('deploy', [400, {detail: 'הסיסמה הנוכחית שגויה'}]);
  p.click({act: 'menu'}); p.click({act: 'pw'});
  p.type('pwc', 'wrong-1!'); p.type('pwn', 'New-pass-77!'); p.type('pwk', 'New-pass-77!');
  await p.submit();
  assert.match(p.app.innerHTML, /<h3>שינוי סיסמה<\/h3>/);
  assert.match(p.app.innerHTML, /role="alert">הסיסמה הנוכחית שגויה</);
  assert.doesNotMatch(p.app.innerHTML, /הסיסמה הוחלפה/);
});

test('a 200 without ok:true is not "changed"', async () => {
  const p = await phone('deploy', [200, {}]);
  p.click({act: 'menu'}); p.click({act: 'pw'});
  p.type('pwc', 'deploy-pass-1'); p.type('pwn', 'New-pass-77!'); p.type('pwk', 'New-pass-77!');
  await p.submit();
  assert.doesNotMatch(p.app.innerHTML, /הסיסמה הוחלפה/);
  assert.match(p.app.innerHTML, /role="alert">השרת לא אישר את החלפת הסיסמה</);
});

test('save stays locked, and nothing is sent, until the policy holds and the two new ones match', async () => {
  const p = await phone('deploy', [200, {ok: true}]);
  p.click({act: 'menu'}); p.click({act: 'pw'});
  p.type('pwc', 'deploy-pass-1'); p.type('pwn', 'short'); p.type('pwk', 'short');
  assert.equal(p.field('pws').disabled, true);
  p.type('pwn', 'New-pass-77!'); p.type('pwk', 'New-pass-78!');
  assert.equal(p.field('pws').disabled, true);
  await p.submit();
  assert.equal(p.posts.filter((x) => x.url.endsWith('/me/password')).length, 0);
});
