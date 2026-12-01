import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const mobileDir = path.resolve(import.meta.dirname, '..');
const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'taxpilot-mobile-test-'));

const tscEntry = path.join(mobileDir, 'node_modules', 'typescript', 'bin', 'tsc');

try {
  execFileSync(
    process.execPath,
    [
      tscEntry,
      '--ignoreConfig',
      '--outDir',
      outDir,
      '--module',
      'commonjs',
      '--moduleResolution',
      'node10',
      '--ignoreDeprecations',
      '6.0',
      '--target',
      'es2022',
      '--esModuleInterop',
      '--resolveJsonModule',
      '--skipLibCheck',
      '--strict',
      'tests/offlineEngine.test.ts',
    ],
    { cwd: mobileDir, stdio: 'inherit' },
  );

  execFileSync('node', [path.join(outDir, 'tests', 'offlineEngine.test.js')], {
    cwd: mobileDir,
    stdio: 'inherit',
  });
} finally {
  fs.rmSync(outDir, { recursive: true, force: true });
}
