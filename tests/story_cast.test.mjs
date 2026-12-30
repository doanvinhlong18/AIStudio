import assert from 'node:assert/strict';
import test from 'node:test';
import {storyName} from '../apps/web/app/storyNames.ts';

const characters=[{id:'female-01',name:'Hà My'},{id:'female-02',name:'Lan'}];
const role=(name,id)=>({name,character:{id,version:1}});

test('episode role names override renamed library names and remain local to the story',()=>{
  const first={script:{cast:[role('Tấm','female-01'),role('Cám','female-02')]}};
  const second={script:{cast:[role('Công chúa','female-01')]}};
  assert.equal(storyName(first,characters,'female-01'),'Tấm');
  assert.equal(storyName(second,characters,'female-01'),'Công chúa');
  assert.equal(storyName(first,[{id:'female-01',name:'Tên mới'}],'female-01'),'Tấm');
  assert.equal(storyName(first,characters,'female-02'),'Cám');
});

test('old episodes, missing scripts and unknown speakers retain readable fallbacks',()=>{
  assert.equal(storyName({script:{cast:[]}},characters,'female-01'),'Hà My');
  assert.equal(storyName({script:{}},characters,'female-01'),'Hà My');
  assert.equal(storyName({script:null},characters,'female-01'),'Hà My');
  assert.equal(storyName({script:null},characters,'unknown'),'unknown');
});
