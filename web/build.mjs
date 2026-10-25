import { cp, mkdir, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(root, 'dist');
// Publish only reviewed page assets, never local run folders or development files.
const files = ['index.html', 'styles.css', 'app.js', 'demo.json', 'assets/mark.svg'];
await rm(output, { recursive: true, force: true });
await mkdir(path.join(output, 'assets'), { recursive: true });
for (const file of files) await cp(path.join(root, file), path.join(output, file));
console.log(`Built ${files.length} public files in ${path.relative(process.cwd(), output)}`);
