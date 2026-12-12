export type RegisteredClass={id:number;name:string;sections:{id:number;name:string}[]};
export function sectionChoices(rows:RegisteredClass[],className:string){
  return [...new Set(rows.filter(row=>!className||row.name===className).flatMap(row=>row.sections.map(section=>section.name)))].sort();
}
