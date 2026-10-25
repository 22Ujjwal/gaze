import { cp, mkdir, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const root = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(root, 'dist');
// Publish only reviewed page assets, never local run folders or development files.
export const files = ['index.html', 'styles.css', 'study.css', 'demo.json', 'assets/mark.svg', 'assets/shell.js', 'benchmark/index.html',
  'analyze/index.html', 'analyze/styles.css', 'features/index.html', 'features/app.js',
  'features/features.json', 'sources/index.html',
  'tracer/index.html', 'tracer/styles.css', 'tracer/app.js', 'tracer/source-time.mjs',
  'tracer/timeline.mjs', 'tracer/demo.json', 'tracer/whole-video.json', 'tracer/provenance.json', 'tracer/LICENSE.txt',
  'documentary/index.html', 'documentary/styles.css', 'documentary/app.js',
  'documentary/model.mjs', 'documentary/events.mjs', 'documentary/provenance.json', 'documentary/analysis.json'];
await rm(output, { recursive: true, force: true });
await mkdir(path.join(output, 'assets'), { recursive: true });
for (const file of files) {
  await mkdir(path.dirname(path.join(output, file)), { recursive: true });
  await cp(path.join(root, file), path.join(output, file));
}
for (const file of ['state.mjs', 'marked.esm.js', 'purify.es.mjs']) {
  await cp(path.join(root, '../live/assets', file), path.join(output, 'assets', file));
}
for (const file of ['marked-LICENSE', 'DOMPurify-LICENSE', 'DOMPurify-LICENSE-MPL', 'README.md']) {
  await mkdir(path.join(output, 'assets/vendor'), { recursive: true });
  await cp(path.join(root, '../live/assets/vendor', file), path.join(output, 'assets/vendor', file));
}
await build({ entryPoints: [path.join(root, 'analyze/app.js')], outfile: path.join(output, 'analyze/app.js'),
  bundle: true, format: 'esm', platform: 'browser', target: ['es2022'], minify: true,
  legalComments: 'eof', sourcemap: false });
console.log(`Built reviewed public assets in ${path.relative(process.cwd(), output)}`);
