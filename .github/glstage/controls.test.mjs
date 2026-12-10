import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const runner = fileURLToPath(new URL('./check.mjs', import.meta.url));
const source = 'examples/ribbed-bracket.glb';
const original = await readFile(source);
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
await mkdir('reports/glstage', { recursive: true });
const root = await mkdtemp('reports/glstage/controls-');
const damaged = Buffer.from(original);
damaged[0] = 0;
const jsonLength = original.readUInt32LE(12);
const document = JSON.parse(original.subarray(20, 20 + jsonLength).toString('utf8'));
document.extensionsUsed = [...(document.extensionsUsed ?? []), 'EXT_shipgate_unsupported_control'];
document.extensionsRequired = [...(document.extensionsRequired ?? []), 'EXT_shipgate_unsupported_control'];
const json = Buffer.from(JSON.stringify(document));
const padded = Buffer.concat([json, Buffer.alloc((4 - json.length % 4) % 4, 0x20)]);
const header = Buffer.from(original.subarray(0, 20));
const tail = original.subarray(20 + jsonLength);
header.writeUInt32LE(20 + padded.length + tail.length, 8);
header.writeUInt32LE(padded.length, 12);
const unsupported = Buffer.concat([header, padded, tail]);
const cases = [
  { name: 'normal', bytes: original, exit: 0, status: 'pass', category: null },
  { name: 'damaged', bytes: damaged, exit: 1, status: 'fail', category: 'content' },
  { name: 'unsupported', bytes: unsupported, exit: 2, status: 'unable', category: 'unsupported' }
];
await writeFile(path.join(root, 'provenance.json'), JSON.stringify({
  source, sourceSha256: sha256(original),
  note: 'Derived controls, not additional real assets or compressed-payload coverage.',
  cases: cases.map(({ bytes, ...entry }) => ({ ...entry, sha256: sha256(bytes) }))
}, null, 2) + '\n');

for (const entry of cases) {
  test(`expected control: ${entry.name} is ${entry.exit}/${entry.status}`, async () => {
    const input = path.join(root, `${entry.name}.glb`);
    const out = path.join(root, entry.name);
    await writeFile(input, entry.bytes);
    const result = spawnSync(process.execPath, [runner, input, out], {
      encoding: 'utf8', timeout: 120000, windowsHide: true
    });
    await writeFile(path.join(root, `${entry.name}.test-stdout.log`), result.stdout ?? '');
    await writeFile(path.join(root, `${entry.name}.test-stderr.log`), result.stderr ?? '');
    assert.equal(result.error, undefined, result.error?.message);
    assert.equal(result.status, entry.exit, result.stderr);
    const processRecord = JSON.parse(await readFile(path.join(out, 'process.json'), 'utf8'));
    const report = JSON.parse(await readFile(path.join(out, 'report/report.json'), 'utf8'));
    assert.equal(processRecord.exitCode, entry.exit);
    assert.equal(report.status, entry.status);
    assert.equal(report.exitCode, entry.exit);
    assert.equal(report.input.sha256Before, sha256(entry.bytes));
    assert.equal(report.input.sha256After, sha256(entry.bytes));
    assert.equal(report.views.length, entry.exit === 0 ? 7 : 0);
    assert.equal(report.network.externalRequests.length, 0);
    if (entry.category) assert.ok(report.errors.some(error => error.category === entry.category));
    assert.equal(sha256(await readFile(input)), sha256(entry.bytes));
    assert.equal(sha256(await readFile(source)), sha256(original));
  });
}
