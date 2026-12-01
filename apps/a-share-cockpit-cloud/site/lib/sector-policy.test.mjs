import {test} from 'node:test';
import assert from 'node:assert/strict';
import {v2Target} from './v2-policy.mjs';
test('exact industry-members GET path requires one canonical code and no extra query',()=>{
  assert.deepEqual(v2Target('/v2/api/cockpit/industry-members?code=881101.TI'),{kind:'api',route:'/api/cockpit/industry-members'});
  for(const q of ['', '?code=881101.TI&code=881102.TI','?code=881101.TI&url=https://evil.invalid','?code=881101','?code=../secret','?code=881101.TI%0A'])assert.equal(v2Target('/v2/api/cockpit/industry-members'+q),null,q);
});
