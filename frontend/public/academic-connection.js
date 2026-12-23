(()=>{
 if(window.__academicConnection)return;window.__academicConnection=true;
 const direct=window.fetch.bind(window);let banner;
 const readQueue=[];let activeReads=0;const readLimit=2;
 function isRead(req){return req.method==='GET'||req.method==='HEAD';}
 function admitRead(run,signal){if(signal?.aborted)return Promise.reject(new DOMException('Aborted','AbortError'));if(activeReads<readLimit){activeReads++;return run().finally(()=>{activeReads--;drainReads();});}
  return new Promise((resolve,reject)=>{const entry={run,resolve,reject,signal};const abort=()=>{const index=readQueue.indexOf(entry);if(index>=0){readQueue.splice(index,1);reject(new DOMException('Aborted','AbortError'));}};entry.abort=abort;signal?.addEventListener('abort',abort,{once:true});readQueue.push(entry);});
 }
 function drainReads(){while(activeReads<readLimit&&readQueue.length){const entry=readQueue.shift();if(entry.signal?.aborted){entry.reject(new DOMException('Aborted','AbortError'));continue;}entry.signal?.removeEventListener('abort',entry.abort);activeReads++;entry.run().then(entry.resolve,entry.reject).finally(()=>{activeReads--;drainReads();});}}
 function connection(ok,message){if(!banner){banner=document.createElement('div');banner.setAttribute('role','status');banner.style.cssText='position:fixed;bottom:12px;left:12px;right:12px;z-index:99999;padding:12px 18px;border-radius:8px;background:#7f2525;color:white;font:14px system-ui;box-shadow:0 3px 15px #0005';document.body?.append(banner);}banner.textContent=message||'Main computer offline. Full OMR features resume when it reconnects.';banner.hidden=ok;}
 window.fetch=async function(input,options){const req=new Request(input,options);const url=new URL(req.url);if(location.hostname!=='academic.jeeneetprep.in'||url.origin!==location.origin||!url.pathname.startsWith('/api/'))return direct(req);
  const execute=async()=>{const headers=new Headers(req.headers);headers.set('X-Academic-Fetch','1');if(headers.get('Content-Type')?.startsWith('multipart/form-data;')){headers.set('X-Academic-Content-Type',headers.get('Content-Type'));headers.set('Content-Type','application/octet-stream');}let response=await direct(new Request(req,{headers}));
  const started=Date.now();
  while(response.status===202){let pending;try{pending=await response.clone().json();}catch{break;}if(!pending.academic_request||!pending.ticket)break;
   if(Date.now()-started>3600000)throw Error('Processing is taking longer than expected. Check the job before retrying.');
   await new Promise((resolve,reject)=>{let id;const done=()=>{req.signal.removeEventListener('abort',abort);resolve();};const abort=()=>{clearTimeout(id);req.signal.removeEventListener('abort',abort);reject(new DOMException('Aborted','AbortError'));};if(req.signal.aborted){abort();return;}id=setTimeout(done,400);req.signal.addEventListener('abort',abort,{once:true});});
   response=await direct('/connection/academic-rpc.php?bridge=result&id='+encodeURIComponent(pending.academic_request),{cache:'no-store',headers:{'X-Academic-Ticket':pending.ticket},signal:req.signal});
  }
  if(response.status===503){const value=await response.clone().json().catch(()=>({}));
   const suffix=value.error==='queue_full'&&Number.isFinite(value.queue_count)?' ('+value.queue_count+' requests queued)':value.error==='worker_offline'&&Number.isFinite(value.worker_age_seconds)?' (last contact '+value.worker_age_seconds+' seconds ago)':'';
   connection(false,(value.detail||value.error||'Academic connection unavailable.')+suffix);
  }else if(response.ok)connection(true);
  return response;};
  // Only idempotent reads wait for a relay slot. Writes remain one-shot and
  // are never retried or cancelled by this admission queue.
  return isRead(req)?admitRead(execute,req.signal):execute();
 };
 async function status(){if(location.hostname!=='academic.jeeneetprep.in'){connection(true);return;}try{const r=await direct('/connection/academic-rpc.php?bridge=status',{cache:'no-store'});if(r.ok){const v=await r.json();connection(v.online);}}catch{connection(false,'Connection unavailable. Check your internet and the main computer.');}}
 document.readyState==='loading'?document.addEventListener('DOMContentLoaded',status):status();setInterval(status,20000);
})();
