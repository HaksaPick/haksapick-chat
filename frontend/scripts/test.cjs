// Legacy quality-gate may append --run. This runner safely ignores it.
const { spawnSync } = require('node:child_process');
const path = require('node:path');
// Invoke the JS entry point with Node instead of spawning a Windows .cmd shim.
const bin = require.resolve('tsx/cli');
const result = spawnSync(process.execPath, [bin, '--test', 'src/features/chat/chatApi.test.ts', 'src/features/chat/ChatPanel.test.tsx', 'src/features/chat/ChatExperience.test.tsx', 'src/features/chat/orbGeometry.test.ts', 'src/features/chat/cobaltRenderer.test.ts'], { cwd: path.join(__dirname, '..'), stdio: 'inherit' });
if (result.error) console.error('Frontend test runner failed:', result.error);
process.exit(result.status ?? 1);
