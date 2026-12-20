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
 const response=await cloudFetch(url||input,options);
 if(url?.startsWith(GV_ONLINE_API)&&response.ok){const data=await response.clone().json();if(data.csrf)GV_ONLINE_CSRF=data.csrf;if(data.token)localStorage.setItem('omr_token',data.token);if(url.includes('action=logout'))localStorage.removeItem('omr_token');}
 return response;
};
