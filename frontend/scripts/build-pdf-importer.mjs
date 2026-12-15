import { spawnSync } from 'node:child_process';
import { cpSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const importer = path.join(frontend, 'pdf-layout-lab');
const destination = path.join(frontend, 'public', 'layout-lab');
if (!existsSync(path.join(importer, 'node_modules', 'vite', 'bin', 'vite.js'))) {
  throw new Error('Install the importer dependencies first: npm --prefix pdf-layout-lab ci');
}
for (const args of [['scripts/prepare-assets.mjs'], ['node_modules/typescript/bin/tsc', '--noEmit'], ['node_modules/vite/bin/vite.js', 'build']]) {
  const result = spawnSync(process.execPath, args, { cwd: importer, stdio: 'inherit' });
  if (result.status !== 0) process.exit(result.status ?? 1);
}
cpSync(path.join(importer, 'dist'), destination, { recursive: true });
console.log('PDF importer copied to public/layout-lab. Run npm run build to update the OMR app.');
