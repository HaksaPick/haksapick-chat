// Legacy quality-gate may append --run. This runner safely ignores it.
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const bin = path.join(__dirname, '..', 'node_modules', '.bin', process.platform === 'win32' ? 'tsx.cmd' : 'tsx');
const result = spawnSync(bin, ['--test', 'src/features/chat/chatApi.test.ts', 'src/features/chat/ChatPanel.test.tsx', 'src/features/chat/ChatExperience.test.tsx', 'src/features/chat/orbGeometry.test.ts', 'src/features/chat/cobaltRenderer.test.ts'], { cwd: path.join(__dirname, '..'), stdio: 'inherit' });
process.exit(result.status ?? 1);
