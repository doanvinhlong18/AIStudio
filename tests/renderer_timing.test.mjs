import assert from 'node:assert/strict';
import test from 'node:test';
import {visibility,cameraZoom} from '../packages/renderer/src/timing.ts';

test('actors and props enter fade and leave at their explicit scene fractions',()=>{
  const track={visible_from:0.2,visible_until:0.8,fade_in:0.1,fade_out:0.1};
  assert.equal(visibility(track,10,100),0);
  assert.ok(Math.abs(visibility(track,25,100)-0.5)<1e-9);
  assert.equal(visibility(track,50,100),1);
  assert.ok(Math.abs(visibility(track,75,100)-0.5)<1e-9);
  assert.equal(visibility(track,80,100),0);
  assert.equal(visibility({},50,100),1);
});
test('camera pull moves smoothly back while push moves forward',()=>{
  assert.equal(cameraZoom('pull',0,100),1.1);
  assert.equal(cameraZoom('pull',100,100),1);
  assert.equal(cameraZoom('push',0,100),1);
  assert.equal(cameraZoom('push',100,100),1.1);
  assert.equal(cameraZoom('static',50,100),1);
});
