import {useEffect,useState} from 'react';
export const APP_NAME = "GV OMR App - Designed by SID";
export const LOGO_UPDATED_EVENT = "omr-logo-updated";
const REVISION_KEY='omr_logo_revision';
export function brandingLogoUrl(rev: string|number = Date.now()) { return `/api/branding/logo?v=${rev}`; }
export function notifyLogoUpdated() {
  localStorage.setItem(REVISION_KEY,String(Date.now()));
  window.dispatchEvent(new Event(LOGO_UPDATED_EVENT));
}
export function useBrandingLogo(){
  const [src,setSrc]=useState(brandingLogoUrl());
  useEffect(()=>{
    const refresh=()=>setSrc(brandingLogoUrl());
    const storage=(event:StorageEvent)=>{if(event.key===REVISION_KEY)refresh();};
    const visible=()=>{if(!document.hidden)refresh();};
    window.addEventListener(LOGO_UPDATED_EVENT,refresh);window.addEventListener('focus',refresh);
    window.addEventListener('storage',storage);document.addEventListener('visibilitychange',visible);
    return()=>{window.removeEventListener(LOGO_UPDATED_EVENT,refresh);window.removeEventListener('focus',refresh);
      window.removeEventListener('storage',storage);document.removeEventListener('visibilitychange',visible);};
  },[]);return src;
}
