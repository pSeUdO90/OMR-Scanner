// Update only explicitly selected modules in the existing embedded runtime.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const root=path.resolve(import.meta.dirname,'../public/studio-v2');
const indexPath=path.join(root,'index.html');
let html=fs.readFileSync(indexPath,'utf8');
const filename=html.match(/src="(studio-runtime.[a-f0-9]+.js)(?:\?[^"]*)?"/)?.[1];
if(!filename)throw new Error('Embedded runtime reference is missing');
const original=fs.readFileSync(path.join(root,filename),'utf8');
const start=original.indexOf('const modules=')+'const modules='.length;
const end=original.indexOf(';for(const module of modules)',start);
if(start<14||end<start)throw new Error('Unexpected embedded runtime format');
const modules=JSON.parse(original.slice(start,end));
const selected=process.argv.slice(2);
if(!selected.length)throw new Error('Specify the modules to update');
for(const file of selected){
  if(path.basename(file)!==file)throw new Error('Only module filenames are accepted');
  const entry=modules.find(module=>module.file===file);
  if(!entry)throw new Error(`Module not found: ${file}`);
  entry.source=fs.readFileSync(path.join(root,file),'utf8');
}
const output=original.slice(0,start)+JSON.stringify(modules)+original.slice(end);
const revision=crypto.createHash('sha256').update(output).digest('hex').slice(0,12);
const target=`studio-runtime.${revision}.js`;
fs.writeFileSync(path.join(root,target),output);
html=html.replace(/studio-runtime[.][a-f0-9]+[.]js(?:[?][^"]*)?/,`${target}?v=${revision}`);
const cloud=crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'cloud-config.js'))).digest('hex').slice(0,12);
html=html.replace(/cloud-config.js(?:\?[^"]*)?/,`cloud-config.js?v=${cloud}`);
fs.writeFileSync(indexPath,html);
console.log(`Updated embedded runtime: ${selected.join(', ')} (${revision})`);
