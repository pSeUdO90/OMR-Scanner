import { useEffect, useState } from "react";
let versionRead:Promise<string|null>|null=null;
let checked=0;
function readVersion(){
  if(!versionRead||Date.now()-checked>60000){
    checked=Date.now();
    versionRead=fetch('/api/branding/version',{cache:'no-store'}).then(async response=>{
      if(!response.ok)throw new Error('Version unavailable');
      const value=await response.json();return typeof value.version==='string'?value.version:null;
    }).catch(()=>{versionRead=null;return null;});
  }
  return versionRead;
}

export function useAppVersion() {
  const [version, setVersion] = useState<string | null>(null);

  useEffect(() => {
    let active=true;
    void (async () => {
      try {
        const value=await readVersion();
        if(active)setVersion(value);
      } catch {
        // The credit still renders if the release manifest or API is unavailable.
      }
    })();
    return () => {active=false;};
  }, []);
  return version;
}

export default function BrandAttribution() {
  const version = useAppVersion();
  return (
    <span className="brand-attribution">
      <span className="brand-credit">Designed by SID</span>
      {version && <span className="brand-version" title={`App version ${version}`}>v{version}</span>}
    </span>
  );
}
