// This cache contains server-confirmed reads only. Unsaved drafts use a separate store.
async function studioReadCache(){
 try{
  const token=localStorage.getItem('omr_token');if(!token||!window.indexedDB||!crypto.subtle)return null;
  const key=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(token)))].map(x=>x.toString(16).padStart(2,'0')).join('');
  const db=await new Promise((resolve,reject)=>{const request=indexedDB.open('academic-studio-read-cache-v1',1);request.onupgradeneeded=()=>request.result.createObjectStore('reads');request.onerror=()=>reject(request.error);request.onsuccess=()=>resolve(request.result);});
  const value=await new Promise((resolve,reject)=>{const tx=db.transaction('reads','readonly'),request=tx.objectStore('reads').get(key);request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);});db.close();return {key,value};
 }catch{return null;}
}
function storeStudioRead(key,workspace){
 if(!key||!workspace.etag||!workspace.state)return;
 try{const request=indexedDB.open('academic-studio-read-cache-v1',1);request.onupgradeneeded=()=>request.result.createObjectStore('reads');request.onsuccess=()=>{const db=request.result;try{const tx=db.transaction('reads','readwrite');tx.objectStore('reads').put({etag:workspace.etag,state:workspace.state},key);tx.oncomplete=()=>db.close();tx.onerror=()=>db.close();}catch{db.close();}};request.onerror=()=>{};}catch{}
}
window.GV_ONLINE_BASE='/studio-v2/';
window.GV_ONLINE_API='/api/academic-studio';
window.GV_ONLINE_CSRF='';
const cloudFetch=window.fetch.bind(window);
window.fetch=async function(input,options={}){
 let url=typeof input==='string'?input:null;
 if(url?.startsWith('/api/admin'))url=GV_ONLINE_API+'?route=admin&'+(url.split('?')[1]||'');
 else if(url?.startsWith('/api/omr')){const query=new URLSearchParams(url.split('?')[1]||''),action=query.get('action');url=GV_ONLINE_API+(['bootstrap','login','logout'].includes(action)?'':'/collector')+'?'+query;}
 else if(url?.startsWith('/dist/'))url=GV_ONLINE_BASE+url.slice(6);
 else if(url?.startsWith(GV_ONLINE_BASE+'api.php'))url=url.replace(GV_ONLINE_BASE+'api.php',GV_ONLINE_API);
 else if(url?.startsWith(GV_ONLINE_BASE+'collector.php'))url=url.replace(GV_ONLINE_BASE+'collector.php',GV_ONLINE_API+'/collector');
 if(url?.startsWith(GV_ONLINE_API)&&String(options.method||'GET').toUpperCase()==='POST'&&GV_ONLINE_CSRF)options={...options,headers:{...options.headers,'X-CSRF-Token':GV_ONLINE_CSRF}};
 if(url?.startsWith(GV_ONLINE_API)){const headers=new Headers(options.headers);const token=localStorage.getItem('omr_token');if(token)headers.set('Authorization','Bearer '+token);options={...options,headers};}
 let cachedRead=null;if(url?.includes('action=bootstrap')&&url.includes('include_state=1')){cachedRead=await Promise.race([studioReadCache(),new Promise(resolve=>setTimeout(()=>resolve(null),40))]);if(cachedRead?.value?.etag)url+='&state_etag='+encodeURIComponent(cachedRead.value.etag);}
 const accountToken=localStorage.getItem('omr_token');
 const response=await cloudFetch(url||input,options);
 if(url?.startsWith(GV_ONLINE_API)&&accountToken!==localStorage.getItem('omr_token'))throw Error('Your account changed. Reopen this workspace.');
 if(url?.startsWith(GV_ONLINE_API)&&response.ok&&/[?&]action=(bootstrap|login|logout)(?:&|$)/.test(url)){const parse=response.json.bind(response);let parsed;response.json=async()=>{const data=await(parsed||(parsed=parse()));if(data.workspace?.not_modified){if(!cachedRead?.value?.state||cachedRead.value.etag!==data.workspace.etag)throw Error('Workspace cache could not be verified. Retry the connection.');data.workspace.state=cachedRead.value.state;}else if(data.workspace)storeStudioRead(cachedRead?.key,data.workspace);if(data.csrf)GV_ONLINE_CSRF=data.csrf;if(data.token)localStorage.setItem('omr_token',data.token);if(url.includes('action=logout'))localStorage.removeItem('omr_token');return data;};}
 return response;
};
