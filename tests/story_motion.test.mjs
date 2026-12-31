import assert from 'node:assert/strict';
import test from 'node:test';
import {isSpeaking,mouthOpen,mouthAmount,performanceMotion,storyLayout,actorX,actorFacing,activeSpeaker,facingBlend,mirrorFor,speechActor} from '../packages/renderer/src/storyMotion.ts';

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
  assert.equal(mouthOpen(true,3,30),true);
});

test('mouth follows speech without a periodic full-body strobe',()=>{
  const actor={character:{id:'an'},motion:'idle'};
  const windows=[{start:0.3,end:2.0,speaker_id:'an'}];
  assert.equal(mouthAmount(actor,windows,0,30),0);
  assert.ok(mouthAmount(actor,windows,10,30)>0&&mouthAmount(actor,windows,10,30)<1);
  for(let frame=12;frame<60;frame++)assert.equal(mouthAmount(actor,windows,frame,30),1);
  assert.ok(mouthAmount(actor,windows,61,30)>0&&mouthAmount(actor,windows,61,30)<1);
  assert.equal(mouthAmount(actor,windows,64,30),0);
  assert.equal(mouthAmount({...actor,character:{id:'binh'}},windows,30,30),0);
  assert.equal(performanceMotion('idle',30,30,true),performanceMotion('idle',30,30,false));
});

const person=(id,x,extra={})=>({character:{id},x,motion:'idle',...extra});

test('partners face one another and listeners track the actual speaker',()=>{
  const left=person('left',0.2),middle=person('middle',0.5),right=person('right',0.8);
  const actors=[left,middle,right],windows=[{start:0,end:1,speaker_id:'left'},{start:2,end:3,speaker_id:'right'}];
  assert.equal(actorFacing(left,[left,right],[],0,30,120),'right');
  assert.equal(actorFacing(right,[left,right],[],0,30,120),'left');
  assert.equal(actorFacing(middle,actors,windows,15,30,120),'left');
  assert.equal(actorFacing(middle,actors,windows,75,30,120),'right');
  assert.equal(activeSpeaker(windows,45,30),'left'); // pause between turns
  assert.equal(actorFacing({...middle,look_at:'left'},actors,windows,75,30,120),'left');
  assert.equal(actorFacing({...middle,facing:'left'},actors,windows,75,30,120),'left');
});

test('orientation respects native drawings and never mirrors protected side details',()=>{
  assert.equal(mirrorFor('left','right'),true);
  assert.equal(mirrorFor('right','left'),true);
  assert.equal(mirrorFor('left','left'),false);
  assert.equal(mirrorFor('left','front'),false);
  assert.equal(mirrorFor('left','back'),false);
  assert.equal(mirrorFor('left','right',false),false);
});

test('movement and gaze changes are deterministic when rendering frames out of order',()=>{
  const walker=person('walker',0.2,{positions:[{at:0,x:0.2},{at:0.5,x:0.4}],gaze:[{at:0.5,facing:'auto',look_at:'right'}]});
  const actors=[person('left',0.1),walker,person('right',0.8)];
  assert.equal(actorX(walker,0,120),0.2);
  assert.ok(Math.abs(actorX(walker,30,120)-0.3)<1e-6);
  assert.equal(actorX(walker,110,120),0.4);
  assert.equal(actorFacing(walker,actors,[],30,30,120),'left');
  assert.equal(actorFacing(walker,actors,[],70,30,120),'right');
  const changed=facingBlend(walker,actors,[],62,30,120);
  assert.equal(changed.previous,'left');assert.equal(changed.current,'right');assert.ok(changed.mix>0&&changed.mix<1);
  facingBlend(walker,actors,[],100,30,120);
  assert.deepEqual(facingBlend(walker,actors,[],62,30,120),changed);
});

test('hidden actors are not selected as dialogue partners and listening affects only motion',()=>{
  const a=person('a',0.5),hidden=person('hidden',0.2,{visible_until:0.3}),visible=person('visible',0.8);
  assert.equal(actorFacing(a,[a,hidden,visible],[],80,30,120),'right');
  assert.notEqual(performanceMotion('idle',11,30,false,true),performanceMotion('idle',11,30,false,false));
  assert.equal(mouthOpen(false,11,30),false);
});

test('landscape staging fits its canvas and preserves portrait layout',()=>{
  const layout=storyLayout(1920,1080);
  assert.equal(layout.horizontal,true);
  assert.ok(layout.foot<1080&&layout.actorSize<1080);
  assert.ok(layout.propTop+layout.propSize<1080);
  assert.equal(storyLayout(1080,1920).foot,1440);
  assert.notEqual(performanceMotion('nod',0,30,true),performanceMotion('nod',9,30,true));
});


test('offscreen narration never moves an actor mouth or selects an unseen character speaker',()=>{
  const actor={character:{id:'an'},motion:'idle',narrates:true};
  const windows=[{start:0,end:3,speaker_id:null},{start:3,end:5,speaker_id:'an'},{start:5,end:7,speaker_id:null}];
  assert.equal(isSpeaking(speechActor(actor,true),windows,30,30),false);
  assert.equal(mouthAmount(speechActor(actor,true),windows,30,30),0);
  assert.equal(isSpeaking(speechActor(actor,true),windows,105,30),true);
  assert.equal(activeSpeaker(windows,30,30),null);
  assert.equal(activeSpeaker(windows,105,30),'an');
  assert.equal(activeSpeaker(windows,180,30),null);
  assert.equal(isSpeaking(speechActor(actor,false),windows,30,30),true); // Existing on-camera narrators retain behavior.
});
