import http from 'node:http';import {harness,fixture,publisher} from './gas-harness.mjs';
const h=harness();h.post({action:'publish_catalog',catalog:fixture},publisher);
http.createServer(async(req,res)=>{try{let raw='';for await(const chunk of req)raw+=chunk;if(raw.length>15000000)throw Error('Too large');res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(h.envelope(JSON.parse(raw))));}catch{res.writeHead(400);res.end('{}');}}).listen(5199,'127.0.0.1',()=>console.log('Disposable Google protocol mock at 5199'));
