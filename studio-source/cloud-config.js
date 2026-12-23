// This file is included only in the hosted staging build.
window.GV_ONLINE_BASE=new URL('./',document.currentScript.src).pathname;
window.GV_ONLINE_CSRF='';
const cloudFetch=window.fetch.bind(window);
window.fetch=async function(input,options={}){
 let url=typeof input==='string'?input:null;
 if(url?.startsWith('/api/admin'))url=GV_ONLINE_BASE+'api.php?route=admin&'+(url.split('?')[1]||'');
 else if(url?.startsWith('/api/omr')){const query=new URLSearchParams(url.split('?')[1]||''),action=query.get('action');url=GV_ONLINE_BASE+(['bootstrap','login','logout'].includes(action)?'api.php':'collector.php')+'?'+query;}
 else if(url?.startsWith('/dist/'))url=GV_ONLINE_BASE+url.slice(6);
 if(url?.startsWith(GV_ONLINE_BASE)&&String(options.method||'GET').toUpperCase()==='POST'&&GV_ONLINE_CSRF)options={...options,headers:{...options.headers,'X-CSRF-Token':GV_ONLINE_CSRF}};
 const response=await cloudFetch(url||input,options);
 if(url?.includes('api.php')&&url.includes('action=bootstrap')&&response.ok){const data=await response.clone().json();if(data.csrf)GV_ONLINE_CSRF=data.csrf;}
 return response;
};
