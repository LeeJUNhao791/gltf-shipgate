import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('./node_modules/glstage/bin/glstage.js', import.meta.url));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

try {
  assert.equal(process.argv.length, 4, 'Usage: node .github/glstage/check.mjs INPUT.glb NEW_OUTPUT');
  const [input, out] = process.argv.slice(2);
  const before = sha256(await readFile(input));
  await mkdir(path.dirname(out), { recursive: true });
  await mkdir(out);
  const args = [cli, input, '--out', path.join(out, 'report')];
  const startedAt = new Date().toISOString();
  const result = spawnSync(process.execPath, args, {
    encoding: 'utf8', timeout: 120000, windowsHide: true, maxBuffer: 16 * 1024 * 1024
  });
  await writeFile(path.join(out, 'stdout.json'), result.stdout ?? '');
  await writeFile(path.join(out, 'stderr.log'), result.stderr ?? '');
  await writeFile(path.join(out, 'process.json'), JSON.stringify({
    executable: process.execPath, arguments: args, cwd: process.cwd(), startedAt,
    finishedAt: new Date().toISOString(), exitCode: result.status,
    signal: result.signal, error: result.error?.message ?? null
  }, null, 2) + '\n');
  assert.equal(result.error, undefined, result.error?.message);
  assert.ok([0, 1, 2].includes(result.status), 'CLI did not return a classified exit');
  const report = JSON.parse(result.stdout);
  const saved = JSON.parse(await readFile(path.join(out, 'report/report.json'), 'utf8'));
  assert.deepEqual(saved, report, 'Saved report differs from raw CLI stdout');
  assert.equal(report.tool.version, '0.1.0-preview.1');
  assert.equal(report.exitCode, result.status);
  assert.equal(report.status, ['pass', 'fail', 'unable'][result.status]);
  assert.equal(report.input.sha256Before, before);
  assert.equal(report.input.sha256After, before);
  assert.equal(report.input.unchanged, true);
  assert.equal(sha256(await readFile(input)), before);
  await readFile(path.join(out, 'report/report.html'));
  assert.equal(report.network.externalRequests.length, 0);
  if (result.status === 0) {
    assert.equal(report.errors.length, 0);
    assert.equal(report.views.length, 7);
    for (const view of report.views) {
      assert.equal(sha256(await readFile(path.join(out, 'report', view.file))), view.sha256);
    }
  }
  console.log(`glstage ${report.status} (exit ${result.status}); evidence: ${out}`);
  process.exitCode = result.status;
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}
