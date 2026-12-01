import test from 'node:test';
import assert from 'node:assert/strict';
import { PassThrough } from 'node:stream';
const m = await import('./key-stdin.mjs').catch(() => ({}));
function tty() {
  const input = new PassThrough(); input.isTTY = true;
  const modes = []; input.setRawMode = value => { modes.push(value); };
  return { input, modes };
}
test('key stdin disables echo before readiness and reads one bounded key without logging it', async () => {
  assert.equal(typeof m.readKeyFromTTY, 'function');
  const { input, modes } = tty(); const events = [];
  const promise = m.readKeyFromTTY(input, () => { assert.deepEqual(modes, [true]); events.push('ready'); });
  input.write('a'.repeat(32)); input.write('b'.repeat(32) + '\r\n');
  assert.equal(await promise, 'a'.repeat(32) + 'b'.repeat(32));
  assert.deepEqual(events, ['ready']); assert.deepEqual(modes, [true, false]);
  assert.equal(input.listenerCount('data'), 0); assert.equal(input.isPaused(), true);
});
test('key stdin rejects non-TTY, invalid, oversized, aborted and unterminated input', async () => {
  assert.equal(typeof m.readKeyFromTTY, 'function');
  await assert.rejects(m.readKeyFromTTY(new PassThrough(), () => assert.fail('not ready')), /INVALID_KEY_INPUT/);
  for (const data of ['short\n', 'z'.repeat(64) + '\n', 'a'.repeat(65), '\x03', 'a'.repeat(64) + '\nextra']) {
    const { input, modes } = tty(); const promise = m.readKeyFromTTY(input, () => {}); input.write(data);
    await assert.rejects(promise, /INVALID_KEY_INPUT/); assert.deepEqual(modes, [true, false]);
  }
  const { input, modes } = tty(); const promise = m.readKeyFromTTY(input, () => {}, 10);
  await assert.rejects(promise, /INVALID_KEY_INPUT/); assert.deepEqual(modes, [true, false]);
});
