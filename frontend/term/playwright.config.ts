import { defineConfig } from '@playwright/test';
import { join } from 'node:path';

const root = process.env.TERM_DIR;
if (!root) throw Error('Run venv/bin/python scripts/run_parent_term.py');
process.env.TERM_START ??= '2026-09-28T16:00:00+00:00';
console.log('Term evidence', root);
export default defineConfig({
  testDir: '.',
  testMatch: 'parent.spec.ts',
  retries: 0,
  workers: 1,
  timeout: 4 * 60 * 60 * 1000,
  expect: { timeout: 15000 },
  outputDir: join(root, 'browser'),
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:13751', screenshot: 'only-on-failure', actionTimeout: 20000 },
  webServer: [
    {
      command: '../../venv/bin/python server.py',
      url: 'http://127.0.0.1:18751/health',
      timeout: 60000,
      stderr: 'pipe',
    },
    {
      command:
        'cd .. && NEXT_DIST_DIR=.next-e2e-auth AUTH_REQUIRED=1 BACKEND_URL=http://127.0.0.1:18751 node_modules/.bin/next start -H 127.0.0.1 -p 13751',
      url: 'http://127.0.0.1:13751/login',
    },
  ],
});
