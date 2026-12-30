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


WORKER = r"""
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
let failOnce = false;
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
const progress = '/me/application-progress';
const materials = '/me/application-materials';
const added = '2030-01-01T00:00:00Z';
async function account(id) {
  const email = id + '@example.test', hash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const {ciphertext, iv} = await encryptEmail(email, env.EMAIL_ENCRYPTION_KEY);
  const insert = DB.prepare('INSERT INTO users(id,email_hash,email_ciphertext,email_iv,created_at,updated_at) VALUES(?,?,?,?,?,?)')
    .bind(id,hash,ciphertext,iv,added,added);
  return {insert,hash};
}
for (const id of ['alice','bob','inactive']) {
  const {insert,hash} = await account(id);
  const rows = [insert, DB.prepare('INSERT INTO auth_sessions VALUES(?,?,?,?)')
    .bind(await sha256Hex(id),id,added,'2031-01-01T00:00:00Z')];
  if (id !== 'bob') rows.push(DB.prepare("INSERT INTO subscribers(email_hash,status,created_at,confirmed_at) VALUES(?,'active',?,?)")
    .bind(hash,added,added));
  DB.batch(rows);
  await api('/me/favorites',id,{favorites:['window:direct','university:school']});
}
const rounds = {scope:'rounds',language:'en',consent:true};
const all = {scope:'all',language:'zh',consent:true};
const longKey = 'window:' + 'x'.repeat(258);
const direct = {id:'direct',universityId:'school',school:'Example University',schoolZh:'示例大学',
  program:'Computing',opensAt:'2030-01-02',closesAt:'2030-01-30',deadlineSemantics:'on',cutoffTime:'',
  intake:'Fall 2030',round:'Round 1',applicants:'International',sourceUrl:'https://school.test/source',
  applicationUrl:'https://school.test/apply'};
const school = {...direct,id:'sibling',program:'Statistics',deadlineSemantics:'before',closesAt:'2030-02-06'};
const other = {...direct,id:'unrelated',program:'History',universityId:'elsewhere'};
const payload = {day:'2030-01-29',events:[direct,school,other]};
const send = () => api(endpoint,'admin',payload);
"""


def _run_worker(tmp_path: Path, scenario: str) -> None:
    root = Path(__file__).parents[1] / "subscriptions"
    database = tmp_path / "reminders.sqlite"
    with sqlite3.connect(database) as db:
        db.executescript((root / "schema.sql").read_text(encoding="utf-8"))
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
        input=WORKER + scenario,
        encoding="utf-8",
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr


def test_saved_deadline_mail(tmp_path: Path) -> None:
    script = r"""
failOnce = true;
await api('/me/favorites','inactive',{favorites:[longKey]});
await api('/me/favorites','inactive',{favorites:['window:' + 'x'.repeat(321)]},400);
await api('/me/favorites','inactive',{},400);
await api('/me/favorites','inactive',{favorites:Array.from({length:501},(_,i) => 'window:id-' + i)},400);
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
    _run_worker(tmp_path, script)


def test_progress_is_private_and_restored_on_resave(tmp_path: Path) -> None:
    script = r"""
const itemKey = 'window:direct';
const submitted = {itemKey,stage:'submitted'};
const preparing = {itemKey,stage:'preparing'};
const reset = {itemKey,stage:'unmarked'};
const empty = {ok:true,progress:[]};
await api(progress,'invalid',undefined,401);
await api(progress,'invalid',submitted,401);
assert.deepEqual(await api(progress,'alice'),empty);
for (const body of [{itemKey}, {stage:'submitted'}, {itemKey,stage:'unknown'},
    {...submitted,itemKey:'university:school'}, {...submitted,itemKey:'window:invalid key'}]) {
  await api(progress,'alice',body,400);
}
// Saving a school does not confer write access to its individual rounds.
await api(progress,'alice',{...submitted,itemKey:'window:sibling'},409);
assert.deepEqual(await api(progress,'alice',preparing),{ok:true,...preparing});
assert.deepEqual(await api(progress,'alice',submitted),{ok:true,...submitted});
assert.deepEqual(await api(progress,'bob'),empty);
await api(progress,'bob',preparing);
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[submitted]});

await api('/me/favorites','alice',{favorites:['university:school',longKey]});
assert.deepEqual(await api(progress,'alice'),empty);
await api(progress,'alice',preparing,409);
await api(progress,'alice',reset,409);
const waiting = {itemKey:longKey,stage:'waiting'};
await api(progress,'alice',waiting);
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[waiting]});
await api('/me/favorites','alice',{favorites:[itemKey,'university:school']});
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[submitted]});
assert.deepEqual(await api(progress,'alice',reset),{ok:true,...reset});
assert.deepEqual(await api(progress,'alice',reset),{ok:true,...reset});
assert.deepEqual(await api(progress,'alice'),empty);
assert.equal(DB.prepare('SELECT stage FROM user_application_progress WHERE user_id=? AND item_key=?')
  .bind('alice',itemKey).first(),null);
await api('/me/favorites','alice',{favorites:[longKey,itemKey]});
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[waiting]});
assert.deepEqual(await api(progress,'bob'),{ok:true,progress:[preparing]});
assert.equal(delivered.length,0);
"""
    _run_worker(tmp_path, script)


def test_materials_are_private_per_saved_round_and_item(tmp_path: Path) -> None:
    script = r"""
const itemKey = 'window:direct';
const ready = {itemKey,material:'transcript',status:'ready'};
const skip = {itemKey,material:'cv',status:'skip'};
const reset = {...ready,status:'pending'};
const empty = {ok:true,materials:[]};
await api(materials,'invalid',undefined,401);
await api(materials,'invalid',ready,401);
for (const body of [{itemKey}, {...ready,itemKey:'university:school'},
    {...ready,itemKey:'window:invalid key'}, {...ready,itemKey:'window:' + 'x'.repeat(321)},
    {...ready,itemKey:[itemKey]}, {...ready,material:'unknown'}, {...ready,material:['cv']},
    {...ready,status:'submitted'}, {...ready,status:true}, {...ready,userId:'bob'}, {...ready,notes:'private'}]) {
  await api(materials,'alice',body,400);
}
await api(materials,'alice',{...ready,itemKey:'window:sibling'},409);
assert.deepEqual(await api(materials,'alice'),empty);
assert.deepEqual(await api(materials,'alice',ready),{ok:true,...ready});
assert.deepEqual(await api(materials,'alice',skip),{ok:true,...skip});
assert.deepEqual(await api(materials,'bob'),empty);
await api(materials,'bob',{...ready,status:'skip'});
const both = {itemKey,items:{transcript:'ready',cv:'skip'}};
assert.deepEqual(await api(materials,'alice'),{ok:true,materials:[both]});

// School favourites do not grant read, update or reset access to a removed round.
await api('/me/favorites','alice',{favorites:['university:school',longKey]});
assert.deepEqual(await api(materials,'alice'),empty);
await api(materials,'alice',{...ready,status:'skip'},409);
await api(materials,'alice',reset,409);
await api(materials,'alice',{...ready,itemKey:longKey,status:'skip'});
await api('/me/favorites','alice',{favorites:[longKey,itemKey]});
const second = {itemKey:longKey,items:{transcript:'skip'}};
const list = async () => (await api(materials,'alice')).materials.sort((a,b) => a.itemKey.localeCompare(b.itemKey));
assert.deepEqual(await list(),[both,second]);
await api(materials,'alice',{...skip,status:'ready'});
assert.deepEqual(await api(materials,'alice',reset),{ok:true,...reset});
assert.deepEqual(await api(materials,'alice',reset),{ok:true,...reset});
assert.deepEqual(await list(),[{itemKey,items:{cv:'ready'}},second]);
await api(materials,'alice',{...skip,status:'pending'});
assert.deepEqual(await list(),[second]);
assert.equal(DB.prepare("SELECT count(*) AS n FROM user_application_materials WHERE user_id='alice'").first().n,1);
DB.prepare("DELETE FROM users WHERE id='alice'").run();
assert.equal(DB.prepare("SELECT count(*) AS n FROM user_application_materials WHERE user_id='alice'").first().n,0);
assert.deepEqual(await api(materials,'bob'),{ok:true,materials:[{itemKey,items:{transcript:'skip'}}]});
assert.equal(delivered.length,0);
"""
    _run_worker(tmp_path, script)


def test_completed_materials_keep_progress_and_reminders(tmp_path: Path) -> None:
    script = r"""
const itemKey = 'window:direct';
const preparing = {itemKey,stage:'preparing'};
await api(progress,'alice',preparing);
await api(settings,'alice',rounds);
const items = {};
for (const material of ['transcript','degree','language','test','references','statement','cv','portfolio']) {
  items[material] = 'ready';
  await api(materials,'alice',{itemKey,material,status:'ready'});
}
assert.deepEqual(await api(materials,'alice'),{ok:true,materials:[{itemKey,items}]});
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[preparing]});
assert.deepEqual(await api(progress,'bob'),{ok:true,progress:[]});
assert.equal((await api(settings,'alice')).scope,'rounds');
assert.equal((await api(settings,'bob')).scope,'off');
assert.equal(delivered.length,0);
assert.deepEqual(await send(),{ok:true,sent:1,failed:0,more:false});
assert.deepEqual(delivered[0].to,['alice@example.test']);
assert.match(delivered[0].text,/Computing/);
"""
    _run_worker(tmp_path, script)


def test_progress_excludes_only_finished_rounds_in_each_digest(tmp_path: Path) -> None:
    script = r"""
const stages = ['submitted','waiting','admitted','rejected','withdrawn'];
const finished = stages.map(stage => ({...direct,id:'done-' + stage,program:'Finished ' + stage}));
payload.events.push(...finished);
const savedRounds = ['window:direct','window:sibling',...finished.map(e => 'window:' + e.id)];
for (const [id,scope] of [['alice',rounds],['bob',all]]) {
  await api('/me/favorites',id,{favorites:[...savedRounds,'university:school']});
  await api(settings,id,scope);
  for (const [i,event] of finished.entries()) {
    await api(progress,id,{itemKey:'window:' + event.id,stage:stages[i]});
  }
  await api(progress,id,{itemKey:'window:direct',stage:'preparing'});
  await api(progress,id,{itemKey:'window:sibling',stage:'submitted'});
  await api(progress,id,{itemKey:'window:sibling',stage:'unmarked'});
}
assert.deepEqual(await send(),{ok:true,sent:2,failed:0,more:false});
assert.equal(delivered.length,2);
for (const mail of delivered) {
  for (const body of [mail.text,mail.html]) {
    assert.match(body,/Computing/);
    assert.match(body,/Statistics/);
    assert.doesNotMatch(body,/Finished|History/);
  }
}
"""
    _run_worker(tmp_path, script)


def test_progress_checked_before_paging_and_after_claim(tmp_path: Path) -> None:
    script = r"""
// Both direct and school matches are exhausted for the first full page.
const seed = [];
for (let i=0; i<10; i++) {
  const id = '00-' + i;
  seed.push((await account(id)).insert,
    DB.prepare("INSERT INTO user_deadline_reminders(user_id,scope,language,cancel_id,updated_at) VALUES(?,'all','en',?,?)")
      .bind(id,id,added),
    DB.prepare("INSERT INTO user_favorites VALUES(?,'window:direct',?),(?,'university:school',?)")
      .bind(id,added,id,added),
    DB.prepare("INSERT INTO user_application_progress(user_id,item_key,stage,updated_at) VALUES(?,'window:direct','submitted',?)")
      .bind(id,added));
}
DB.batch(seed);
payload.events = [direct];
await api(settings,'alice',all);
await api(progress,'alice',{itemKey:'window:direct',stage:'preparing'});
// Simulate the user submitting between recipient selection and message composition.
DB.prepare(`CREATE TRIGGER submit_during_claim AFTER UPDATE OF claim_until ON user_deadline_reminders
  WHEN NEW.user_id = 'alice' AND NEW.claim_until IS NOT NULL
  BEGIN
    UPDATE user_application_progress SET stage = 'submitted'
      WHERE user_id = NEW.user_id AND item_key = 'window:direct';
  END`).run();
await api(settings,'bob',rounds);
// The retained progress of an unsaved round no longer suppresses a school match.
await api(settings,'inactive',all);
await api(progress,'inactive',{itemKey:'window:direct',stage:'withdrawn'});
await api('/me/favorites','inactive',{favorites:['university:school']});
assert.deepEqual(await send(),{ok:true,sent:2,failed:0,more:false});
assert.deepEqual(delivered.map(mail => mail.to[0]).sort(),['bob@example.test','inactive@example.test']);
assert.deepEqual(await api(progress,'alice'),{ok:true,progress:[{itemKey:'window:direct',stage:'submitted'}]});
assert.deepEqual(await send(),{ok:true,sent:0,failed:0,more:false});
"""
    _run_worker(tmp_path, script)
