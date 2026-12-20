(()=>{
 if(window.__academicConnection)return;window.__academicConnection=true;
 const direct=window.fetch.bind(window);let banner;
 function connection(ok,message){if(!banner){banner=document.createElement('div');banner.setAttribute('role','status');banner.style.cssText='position:fixed;bottom:12px;left:12px;right:12px;z-index:99999;padding:12px 18px;border-radius:8px;background:#7f2525;color:white;font:14px system-ui;box-shadow:0 3px 15px #0005';document.body?.append(banner);}banner.textContent=message||'Main computer offline. Full OMR features resume when it reconnects.';banner.hidden=ok;}
 window.fetch=async function(input,options){const req=new Request(input,options);const url=new URL(req.url);if(location.hostname!=='academic.jeeneetprep.in'||url.origin!==location.origin||!url.pathname.startsWith('/api/'))return direct(req);
  const headers=new Headers(req.headers);headers.set('X-Academic-Fetch','1');if(headers.get('Content-Type')?.startsWith('multipart/form-data;')){headers.set('X-Academic-Content-Type',headers.get('Content-Type'));headers.set('Content-Type','application/octet-stream');}let response=await direct(new Request(req,{headers}));
  const started=Date.now();
  while(response.status===202){let pending;try{pending=await response.clone().json();}catch{break;}if(!pending.academic_request||!pending.ticket)break;
   if(Date.now()-started>3600000)throw Error('Processing is taking longer than expected. Check the job before retrying.');
   await new Promise((resolve,reject)=>{const id=setTimeout(resolve,400);if(req.signal.aborted){clearTimeout(id);reject(new DOMException('Aborted','AbortError'));}});
   response=await direct('/connection/academic-rpc.php?bridge=result&id='+encodeURIComponent(pending.academic_request),{cache:'no-store',headers:{'X-Academic-Ticket':pending.ticket},signal:req.signal});
  }
  if(response.status===503){const value=await response.clone().json().catch(()=>({}));connection(false,value.detail||value.error);}else if(response.ok)connection(true);
  return response;
 };
 async function status(){if(location.hostname!=='academic.jeeneetprep.in'){connection(true);return;}try{const r=await direct('/connection/academic-rpc.php?bridge=status',{cache:'no-store'});if(r.ok){const v=await r.json();connection(v.online);}}catch{connection(false,'Connection unavailable. Check your internet and the main computer.');}}
 document.readyState==='loading'?document.addEventListener('DOMContentLoaded',status):status();setInterval(status,20000);
})();
