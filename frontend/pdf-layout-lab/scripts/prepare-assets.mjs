import { cp, mkdir, copyFile } from 'node:fs/promises';
const root=new URL('../',import.meta.url);
await mkdir(new URL('public/pdf-assets/',root),{recursive:true});
for(const directory of ['standard_fonts','cmaps','wasm','iccs']) {
  await cp(new URL(`node_modules/pdfjs-dist/${directory}`,root),new URL(`public/pdf-assets/${directory}`,root),{recursive:true});
}
await copyFile(new URL('node_modules/pdfjs-dist/LICENSE',root),new URL('public/pdf-assets/LICENSE',root));
console.log('PDF fonts and decoders copied locally; no CDN needed.');
