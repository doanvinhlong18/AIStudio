import assert from 'node:assert/strict';
import test from 'node:test';
import {EnvironmentRenderRequests} from '../apps/web/app/environmentRenderRequests.ts';

function fixture(){
  let calls=0;
  const values=new Map();
  const create=()=>`request-${++calls}`;
  const storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
  return {create,storage,values};
}
const input={asset_id:'room-main-day',camera_id:'main',variant_id:'day',reference:{id:'room',version:1}};

test('repeated clicks and retries keep the same request key',()=>{
  const f=fixture(),requests=new EnvironmentRenderRequests(f.create,f.storage);
  const first=requests.keyFor('room',input);
  assert.equal(requests.keyFor('room',structuredClone(input)),first);
  assert.equal(requests.keyFor('room',input),first);
});

test('reload and switching camera back recover the original key',()=>{
  const f=fixture(),requests=new EnvironmentRenderRequests(f.create,f.storage);
  const first=requests.keyFor('room',input);
  assert.notEqual(requests.keyFor('room',{...input,camera_id:'side'}),first);
  assert.equal(requests.keyFor('room',input),first);
  assert.equal(new EnvironmentRenderRequests(f.create,f.storage).keyFor('room',input),first);
});

test('changed references and different environments get separate requests',()=>{
  const f=fixture(),requests=new EnvironmentRenderRequests(f.create,f.storage);
  const first=requests.keyFor('room',input);
  assert.notEqual(requests.keyFor('room',{...input,reference:{id:'room',version:2}}),first);
  assert.notEqual(requests.keyFor('office',input),first);
});

test('only an explicit variation replaces the request key for unchanged input',()=>{
  const f=fixture(),requests=new EnvironmentRenderRequests(f.create,f.storage);
  const first=requests.keyFor('room',input);
  const variation=requests.keyFor('room',input,true);
  assert.notEqual(variation,first);
  assert.equal(requests.keyFor('room',input),variation);
  assert.equal(new EnvironmentRenderRequests(f.create,f.storage).keyFor('room',input),variation);
});

test('disabled browser storage still keeps retries idempotent',()=>{
  const f=fixture(),storage={getItem(){throw Error('disabled');},setItem(){throw Error('disabled');}};
  const requests=new EnvironmentRenderRequests(f.create,storage);
  assert.equal(requests.keyFor('room',input),requests.keyFor('room',input));
});

test('invalid stored request keys are replaced',()=>{
  const f=fixture(),storage={getItem:()=>'',setItem:f.storage.setItem};
  const requests=new EnvironmentRenderRequests(f.create,storage);
  assert.match(requests.keyFor('room',input),/^request-\d+$/);
});
