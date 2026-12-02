// Legacy quality-gate may append --run. This runner safely ignores it.
const { spawnSync } = require('node:child_process');
const path = require('node:path');
// Invoke the JS entry point with Node instead of spawning a Windows .cmd shim.
const bin = require.resolve('tsx/cli');
const result = spawnSync(process.execPath, [bin, '--test', 'src/features/chat/*.test.ts', 'src/features/chat/*.test.tsx', 'src/recommendationProgress.test.ts'], { cwd: path.join(__dirname, '..'), stdio: 'inherit' });
if (result.error) console.error('Frontend test runner failed:', result.error);
process.exit(result.status ?? 1);
