import { cp, mkdir, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const root = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(root, 'dist');
// Publish only reviewed page assets, never local run folders or development files.
export const files = ['index.html', 'styles.css', 'study.css', 'demo.json', 'assets/mark.svg', 'benchmark/index.html',
  'analyze/index.html', 'analyze/styles.css', 'features/index.html', 'features/app.js',
  'features/features.json', 'sources/index.html',
  'tracer/index.html', 'tracer/styles.css', 'tracer/app.js', 'tracer/source-time.mjs',
  'tracer/timeline.mjs', 'tracer/demo.json', 'tracer/whole-video.json', 'tracer/provenance.json', 'tracer/LICENSE.txt',
  'documentary/index.html', 'documentary/styles.css', 'documentary/app.js',
  'documentary/model.mjs', 'documentary/events.mjs', 'documentary/provenance.json', 'documentary/analysis.json',
  'cases/index.html', 'cases/app.js', 'cases/catalog.js', 'cases/model.mjs', 'cases/styles.css', 'cases/catalog.json',
  'benchmark/app.js', 'benchmark/timeline.js', 'benchmark/timeline.css', 'benchmark/jockey/timeline.json',
  'benchmark/results.json',
  'benchmark/jockey/comparison.json',
  'benchmark/jockey/provenance.json',
  'benchmark/jockey/q0-direct_argon.json',
  'benchmark/jockey/q0-tracer_argon.json',
  'benchmark/jockey/q0-tracer_recursive.json',
  'benchmark/jockey/q1-direct_argon.json',
  'benchmark/jockey/q1-tracer_argon.json',
  'benchmark/jockey/q1-tracer_recursive.json',
  'benchmark/jockey/q2-direct_argon.json',
  'benchmark/jockey/q2-tracer_argon.json',
  'benchmark/jockey/q2-tracer_recursive.json',
  'cases/gastrectomy-inspection/analysis.json',
  'cases/gastrectomy-inspection/provenance.json',
  'cases/gastrectomy-inspection/images/clip-001-frame-00.png',
  'cases/gastrectomy-inspection/images/clip-001-frame-01.png',
  'cases/gastrectomy-inspection/images/clip-001-crop.png',
  'cases/gastrectomy/analysis.json',
  'cases/jockey-inspection/analysis.json',
  'cases/jockey-inspection/images/clip-001-crop.png',
  'cases/jockey-inspection/images/clip-001-frame-00.png',
  'cases/jockey-inspection/images/clip-001-frame-01.png',
  'cases/jockey-inspection/images/clip-002-crop.png',
  'cases/jockey-inspection/images/clip-002-frame-00.png',
  'cases/jockey-inspection/images/clip-002-frame-01.png',
  'cases/jockey-inspection/images/clip-003-crop.png',
  'cases/jockey-inspection/images/clip-003-frame-00.png',
  'cases/jockey-inspection/images/clip-003-frame-01.png',
  'cases/jockey-workflow/analysis.json',
  'cases/jockey-workflow/images/clip-001-crop.png',
  'cases/jockey-workflow/images/clip-001-frame-00.png',
  'cases/jockey-workflow/images/clip-001-frame-01.png',
  'cases/jockey-workflow/images/clip-002-crop.png',
  'cases/jockey-workflow/images/clip-002-frame-00.png',
  'cases/jockey-workflow/images/clip-002-frame-01.png',
  'cases/jockey-workflow/images/clip-003-crop.png',
  'cases/jockey-workflow/images/clip-003-frame-00.png',
  'cases/jockey-workflow/images/clip-003-frame-01.png',
  'cases/jockey-workflow/media/clip-001.mp4',
  'cases/jockey-workflow/media/clip-002.mp4',
  'cases/jockey-workflow/media/clip-003.mp4',
  'benchmark/jockey/quality-review.json'];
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
