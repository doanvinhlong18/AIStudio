import assert from 'node:assert/strict';
import test from 'node:test';
import {estimatedSeconds,moveScene,screenplayMarkdown,writingIssues} from '../apps/web/app/writingDraft.ts';
const draft=()=>({title:'Lời hứa',logline:'Một câu chuyện.',synopsis:'Cùng giữ lời.',roles:[{id:'girl',name:'Cô bé',description:'Hiền'}],locations:[{id:'yard-day',name:'Sân làng ban ngày',description:'Cây đa'}],scenes:[{id:'s1',location_id:'yard-day',beat:'Gặp gỡ',visual:'Gặp ở sân làng',narration:'Cô bé đã giữ lời hứa.',dialogue:[]},{id:'s2',location_id:'yard-day',beat:'Kết thúc',visual:'Vẫn tại sân làng',narration:'Mọi người cùng vui.',dialogue:[]}]});
test('reordering keeps stable scene IDs and location bindings without mutating input',()=>{
  const d=draft(),moved=moveScene(d,'s2',-1);
  assert.deepEqual(moved.scenes.map(s=>s.id),['s2','s1']);assert.equal(moved.scenes[0].location_id,'yard-day');assert.equal(d.scenes[0].id,'s1');
  assert.equal(moveScene(d,'s1',-1),d);
});
test('writing checks expose incomplete scenes and duration stays an estimate from actual text',()=>{
  const d=draft();assert.deepEqual(writingIssues(d,'narration'),[]);assert.ok(estimatedSeconds(d)>0);
  d.scenes[1].narration='';d.scenes[1].visual='';assert.equal(writingIssues(d,'narration').length,2);
});
test('export uses story names and place names instead of internal role IDs',()=>{
  const d=draft();d.scenes[0].narration='';d.scenes[0].dialogue=[{role_id:'girl',text:'Cháu giữ lời ạ.'}];
  const text=screenplayMarkdown(d);assert.ok(text.includes('Cô bé: Cháu giữ lời ạ.'));assert.ok(text.includes('Cảnh 1 — Sân làng ban ngày'));
});
