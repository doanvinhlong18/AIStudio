import assert from 'node:assert/strict';
import test from 'node:test';
import {isSpeaking,mouthOpen,performanceMotion,storyLayout} from '../packages/renderer/src/storyMotion.ts';

test('only the actual speaker or designated narrator moves their mouth',()=>{
  const actor={character:{id:'an'},motion:'nod',narrates:false};
  const windows=[{start:0.3,end:0.9,speaker_id:'an'},{start:1,end:2,speaker_id:'binh'},{start:3,end:4,speaker_id:null}];
  assert.equal(isSpeaking(actor,windows,3,30),false);
  assert.equal(isSpeaking(actor,windows,12,30),true);
  assert.equal(isSpeaking(actor,windows,40,30),false);
  assert.equal(isSpeaking(actor,windows,100,30),false);
  assert.equal(isSpeaking({...actor,narrates:true},windows,100,30),true);
  assert.equal(mouthOpen(false,0,30),false);
  assert.equal(mouthOpen(true,0,30),true);
  assert.equal(mouthOpen(true,3,30),false);
});

test('landscape staging fits its canvas and preserves portrait layout',()=>{
  const layout=storyLayout(1920,1080);
  assert.equal(layout.horizontal,true);
  assert.ok(layout.foot<1080&&layout.actorSize<1080);
  assert.ok(layout.propTop+layout.propSize<1080);
  assert.equal(storyLayout(1080,1920).foot,1440);
  assert.notEqual(performanceMotion('nod',0,30,true),performanceMotion('nod',9,30,true));
});
