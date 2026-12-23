import {useEffect,useSyncExternalStore} from 'react';
export const APP_NAME = "GV OMR App - Designed by SID";
export const LOGO_UPDATED_EVENT = "omr-logo-updated";
const REVISION_KEY='omr_logo_revision';
function initialLogo(){try{const saved=localStorage.getItem(REVISION_KEY);return saved?.startsWith('/api/branding/logo?v=')?saved:'/api/branding/logo';}catch{return '/api/branding/logo';}}
let current=initialLogo(), checked=0;
let pending:Promise<void>|null=null;
const listeners=new Set<()=>void>();
export function brandingLogoUrl(rev?:string|number){return rev==null?current:`/api/branding/logo?v=${encodeURIComponent(rev)}`;}
function publish(url:string){if(!/^\/api\/branding\/logo(?:\?v=[A-Za-z0-9_-]+)?$/.test(url))return;if(url!==current){current=url;try{localStorage.setItem(REVISION_KEY,url);}catch{}listeners.forEach(fn=>fn());}}
export function notifyLogoUpdated(url?:string){
  checked=url?Date.now():0;
  if(url){publish(url);try{localStorage.setItem(REVISION_KEY,url);}catch{}}
  window.dispatchEvent(new Event(LOGO_UPDATED_EVENT));
}
export function refreshBranding(){
  if(pending)return pending;
  if(Date.now()-checked<60000)return Promise.resolve();
  pending=fetch('/api/branding/metadata',{cache:'no-cache'}).then(async response=>{
    if(!response.ok)throw new Error('Branding unavailable');
    const value=await response.json();
    if(typeof value.logo_url==='string')publish(value.logo_url);
    checked=Date.now();
  }).catch(()=>{}).finally(()=>{pending=null;});
  return pending;
}
function refresh(){void refreshBranding();}
function storage(event:StorageEvent){if(event.key===REVISION_KEY){if(event.newValue)publish(event.newValue);checked=0;refresh();}}
function subscribe(listener:()=>void){
  listeners.add(listener);
  if(listeners.size===1){window.addEventListener(LOGO_UPDATED_EVENT,refresh);window.addEventListener('focus',refresh);window.addEventListener('storage',storage);}
  return()=>{listeners.delete(listener);if(!listeners.size){window.removeEventListener(LOGO_UPDATED_EVENT,refresh);window.removeEventListener('focus',refresh);window.removeEventListener('storage',storage);}};
}
export function useBrandingLogo(){
  const value=useSyncExternalStore(subscribe,()=>current,()=>current);
  useEffect(refresh,[]);
  return value;
}
