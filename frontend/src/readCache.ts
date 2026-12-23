// Memory-only cache, isolated by exact session and invalidated by every mutation.
export function createReadCache(now:()=>number=Date.now){
  const entries=new Map<string,{expires:number;value:unknown}>();
  const pending=new Map<string,Promise<unknown>>();
  let epoch=0;
  return {
    clear(){epoch++;entries.clear();pending.clear();},
    read<T>(scope:string,path:string,ttl:number,load:()=>Promise<T>):Promise<T>{
      const key=scope+'\n'+path, cached=entries.get(key);
      if(cached&&cached.expires>now())return Promise.resolve(cached.value as T);
      const active=pending.get(key);if(active)return active as Promise<T>;
      const generation=epoch;
      const request=load().then(value=>{if(generation===epoch&&ttl>0){
        if(entries.size>=100)entries.delete(entries.keys().next().value!);
        entries.set(key,{expires:now()+ttl,value});
      }return value;})
        .finally(()=>{if(pending.get(key)===request)pending.delete(key);});
      pending.set(key,request);return request;
    },
  };
}
