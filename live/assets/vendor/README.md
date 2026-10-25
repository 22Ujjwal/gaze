# Pinned browser dependencies

These are unmodified npm distribution files, served locally without a CDN:

| File in `live/assets/` | npm package | Source in package | License |
|---|---|---|---|
| `marked.esm.js` | `marked@18.1.1` | `lib/marked.esm.js` | MIT; `marked-LICENSE` |
| `purify.es.mjs` | `dompurify@3.4.17` | `dist/purify.es.mjs` | Apache-2.0 or MPL-2.0; both notices included |

`live/package-lock.json` pins the exact distributions and their integrity values.
`jsdom` is a development-only DOM used by the security and formatting tests. It is
not served to browsers. The application uses a narrow HTML tag/attribute allowlist,
removes images and non-HTTP(S) links, then adds timestamp buttons with DOM methods.

To refresh after an intentional dependency update:

```bash
npm ci --prefix live --ignore-scripts
cp live/node_modules/marked/lib/marked.esm.js live/assets/marked.esm.js
cp live/node_modules/dompurify/dist/purify.es.mjs live/assets/purify.es.mjs
```

Copy updated licenses as well and run `npm test --prefix live`. Tests verify the
vendored files still match the pinned distributions.
