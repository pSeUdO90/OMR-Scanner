import type { LayoutProject } from './model';

function database():Promise<IDBDatabase> {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('omr-layout-lab',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('projects');
    request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);
  });
}
export async function saveDraft(project:LayoutProject) {
  const db=await database();
  try {await new Promise<void>((resolve,reject)=>{
    const transaction=db.transaction('projects','readwrite');
    transaction.objectStore('projects').put(project,'latest');
    transaction.oncomplete=()=>resolve();transaction.onerror=()=>reject(transaction.error);
  });} finally {db.close();}
}
export async function loadDraft():Promise<LayoutProject|null> {
  const db=await database();
  try {return await new Promise((resolve,reject)=>{
    const req=db.transaction('projects').objectStore('projects').get('latest');
    req.onsuccess=()=>resolve(req.result||null);req.onerror=()=>reject(req.error);
  });} finally {db.close();}
}
