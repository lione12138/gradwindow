"""Run the deadline-mail Worker against local SQLite and a stubbed email provider."""

import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

BRIDGE = """
import json, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.row_factory = sqlite3.Row
db.execute('PRAGMA foreign_keys = ON')
out = []
with db:
    for stmt in json.load(sys.stdin.buffer):
        cur = db.execute(stmt['sql'], stmt['values'])
        rows = [dict(row) for row in cur.fetchall()]
        out.append(dict(results=rows, meta=dict(changes=max(0, cur.rowcount))))
print(json.dumps(out))
"""


def test_saved_deadline_mail(tmp_path: Path) -> None:
    root = Path(__file__).parents[1] / "subscriptions"
    database = tmp_path / "reminders.sqlite"
    with sqlite3.connect(database) as db:
        db.executescript((root / "schema.sql").read_text(encoding="utf-8"))
    script = r"""
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
const [, , base, python, database, bridge] = process.argv;
const { default: worker } = await import(base + '/worker.js');
const { encryptEmail, bytesToBase64Url, sha256Hex, hmacHex } = await import(base + '/core.js');
function batch(statements) {
  return JSON.parse(execFileSync(python, ['-c', bridge, database], {
    input: JSON.stringify(statements), encoding: 'utf8',
  }));
}
const DB = {
  batch,
  prepare(sql) {
    return {sql, values: [],
      bind(...values) {return {...this, values}},
      run() {return batch([this])[0]},
      all() {return this.run()},
      first() {return this.run().results[0] ?? null},
    };
  }
};
const env = { DB, ADMIN_API_KEY:'admin', EMAIL_INDEX_KEY:'test-index', TOKEN_SIGNING_KEY:'test-sign',
  EMAIL_ENCRYPTION_KEY:bytesToBase64Url(new Uint8Array(32).fill(7)), RESEND_API_KEY:'test-key',
  PUBLIC_SITE_URL:'https://site.test', API_BASE_URL:'https://api.test', ALLOWED_ORIGINS:'https://site.test',
  RESEND_FROM:'sender@example.test' };
let now = Date.UTC(2030, 0, 29, 5, 47);
globalThis.Date = class extends Date {
  constructor(...args) { super(...(args.length ? args : [now])); }
  static now() { return now; }
};
const delivered = [];
const keys = [];
let failOnce = true;
globalThis.fetch = async (url, options) => {
  assert.equal(url, 'https://api.resend.com/emails');
  const body = JSON.parse(options.body);
  const key = options.headers['Idempotency-Key'];
  assert.match(key,/^deadline-[0-9a-f]{64}$/);
  if (body.to[0] === 'alice@example.test') keys.push(key);
  if (failOnce && body.to[0] === 'alice@example.test') {
    failOnce = false;
    return new Response(null, {status:503});
  }
  delivered.push(body);
  return Response.json({id:'test'});
};
async function api(path, token, body, status=200) {
  const response = await worker.fetch(new Request(env.API_BASE_URL + path, {
    method: path.startsWith('/admin/') ? 'POST' : body ? 'PUT' : 'GET',
    headers: {Origin:env.PUBLIC_SITE_URL, Authorization:'Bearer ' + token, 'Content-Type':'application/json'},
    body:JSON.stringify(body),
  }), env);
  assert.equal(response.status, status, path);
  return response.json();
}
const settings = '/me/deadline-reminders', endpoint = '/admin/deadline-reminders';
const added = '2030-01-01T00:00:00Z';
for (const id of ['alice','bob','inactive']) {
  const email = id + '@example.test', hash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const {ciphertext, iv} = await encryptEmail(email, env.EMAIL_ENCRYPTION_KEY);
  DB.prepare('INSERT INTO users(id,email_hash,email_ciphertext,email_iv,created_at,updated_at) VALUES(?,?,?,?,?,?)')
    .bind(id,hash,ciphertext,iv,added,added).run();
  DB.prepare('INSERT INTO auth_sessions VALUES(?,?,?,?)')
    .bind(await sha256Hex(id),id,added,'2031-01-01T00:00:00Z').run();
  if (id !== 'bob') DB.prepare("INSERT INTO subscribers(email_hash,status,created_at,confirmed_at) VALUES(?,'active',?,?)")
    .bind(hash,added,added).run();
  await api('/me/favorites',id,{favorites:['window:direct','university:school']});
}
const rounds = {scope:'rounds',language:'en',consent:true};
const all = {scope:'all',language:'zh',consent:true};
const longKey = 'window:' + 'x'.repeat(258);
await api('/me/favorites','inactive',{favorites:[longKey]});
await api('/me/favorites','inactive',{favorites:['window:' + 'x'.repeat(321)]},400);
assert.deepEqual((await api('/me','inactive')).favorites,[longKey]);
await api('/me/favorites','inactive',{favorites:['window:direct','university:school']});
await api(settings,'invalid',undefined,401);
await api(settings,'invalid',all,401);
assert.equal((await api(settings,'alice')).scope,'off');
await api(settings,'alice',{...rounds,consent:false},400);
await api(settings,'alice',{...rounds,scope:'unknown'},400);
assert.equal((await api(settings,'alice')).scope,'off');
await api(settings,'alice',rounds);
await api(settings,'bob',all);
assert.equal((await api(settings,'bob')).scope,'all');
assert.equal((await api(settings,'alice')).scope,'rounds');
assert.equal(delivered.length,0);

const direct = {id:'direct',universityId:'school',school:'Example University',schoolZh:'示例大学',
  program:'Computing',opensAt:'2030-01-02',closesAt:'2030-01-30',deadlineSemantics:'on',cutoffTime:'',
  intake:'Fall 2030',round:'Round 1',applicants:'International',sourceUrl:'https://school.test/source',
  applicationUrl:'https://school.test/apply'};
const school = {...direct,id:'sibling',program:'Statistics',deadlineSemantics:'before',closesAt:'2030-02-06'};
const other = {...direct,id:'unrelated',program:'History',universityId:'elsewhere'};
const payload = {day:'2030-01-29',events:[direct,school,other]};
const send = () => api(endpoint,'admin',payload);
await api(endpoint,'alice',payload,401);
await api('/admin/notify','admin',payload,400);
await api(endpoint,'admin',{...payload,events:[direct,direct]},400);
await api(endpoint,'admin',{...payload,events:[{...direct,opensAt:'2030-01-30'}]},400);
await api(endpoint,'admin',{...payload,day:'2030-01-28'},400);
await api(endpoint,'admin',{...payload,events:[direct,{...school,deadlineSemantics:'on'}]},400);
now = Date.UTC(2030,0,29,16,1);
const expired = await api(endpoint,'admin',{...payload,events:[{...direct,cutoffTime:'00:01+08:00'}]});
assert.deepEqual(expired,{ok:true,sent:0,failed:0,more:false});
now = Date.UTC(2030,0,29,5,47);
assert.equal(delivered.length,0);
const first = await send();
assert.equal(first.sent,1);
assert.equal(first.failed,1);
assert.equal((await send()).sent,1);
assert.equal((await send()).sent,0);
assert.equal(delivered.length,2);
assert.equal(keys.length,2);
assert.equal(keys[0],keys[1]);
const [zh,en] = delivered;
assert.deepEqual(zh.to,['bob@example.test']);
assert.deepEqual(en.to,['alice@example.test']);
assert.match(zh.subject,/[\u4e00-\u9fff]/);
assert.doesNotMatch(en.subject,/[\u4e00-\u9fff]/);
assert.equal(zh.text.split('Computing').length,2);
assert.match(zh.text,/Statistics/);
assert.match(zh.text,/2030-02-05/);
assert.match(zh.text,/2030-02-06/);
assert.match(en.text,/Computing/);
assert.doesNotMatch(en.text,/Statistics/);
assert.doesNotMatch(zh.text+en.text,/History/);

const url = en.headers['List-Unsubscribe'].slice(1,-1);
assert.equal(new URL(url).origin,env.API_BASE_URL);
assert.equal(en.headers['List-Unsubscribe-Post'],'List-Unsubscribe=One-Click');
assert.equal((await worker.fetch(new Request(url),env)).status,200);
assert.equal((await api(settings,'alice')).scope,'rounds');
const unsubscribe = new Request(url, {method:'POST',body:new URLSearchParams({'List-Unsubscribe':'One-Click'})});
assert.ok((await worker.fetch(unsubscribe,env)).ok);
assert.equal((await api(settings,'alice')).scope,'off');
assert.equal((await api(settings,'bob')).scope,'all');
assert.equal(DB.prepare("SELECT count(*) AS n FROM subscribers WHERE status='active'").first().n,2);
await api(settings,'alice',rounds);
await worker.fetch(new Request(url,{method:'POST'}),env);
assert.equal((await api(settings,'alice')).scope,'rounds');
assert.equal((await send()).sent,0);
await api(settings,'alice',{scope:'off',consent:false,language:'en'});
await api(settings,'bob',{scope:'off',consent:false,language:'zh'});
now += 86400000;
payload.day = '2030-01-30';
payload.events = [{...direct,closesAt:'2030-01-31'}];
assert.equal((await send()).sent,0);
assert.equal(delivered.length,2);
"""
    result = subprocess.run(
        [
            shutil.which("node") or "node",
            "--input-type=module",
            "-",
            root.resolve().as_uri(),
            sys.executable,
            str(database),
            BRIDGE,
        ],
        input=script,
        encoding="utf-8",
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr
