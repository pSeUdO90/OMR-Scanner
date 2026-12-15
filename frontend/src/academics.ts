export type RegisteredClass={id:number;name:string;sections:{id:number;name:string}[]};

const assignmentOrder = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
export function assignmentOptions(registered: string[], selected: string[]): string[] {
  // Keep old selections visible so they can be removed from drafts and templates.
  return [...new Set([...registered, ...selected])].sort(assignmentOrder.compare);
}

export function selectedClasses(scope:{class_names?:string[];class_name?:string}):string[]{
  return scope.class_names ?? (scope.class_name ? [scope.class_name] : []);
}
export function classAssignmentLabel(scope:{class_names?:string[];class_name?:string}):string{
  const classes=selectedClasses(scope);
  return classes.length ? `${classes.length===1 ? 'Class' : 'Classes'} ${classes.join(', ')}` : 'All classes';
}
export function sectionChoices(rows:RegisteredClass[],classNames:string[]|string){
  const names=new Set(typeof classNames==='string' ? selectedClasses({class_name:classNames}) : classNames);
  return [...new Set(rows.filter(row=>!names.size||names.has(row.name)).flatMap(row=>row.sections.map(section=>section.name)))].sort();
}
export function retainedSections(section:string,options:string[]):string{
  const key=(value:string)=>value.normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
  const selected=new Set(section.split(',').map(key));
  return options.filter(option=>selected.has(key(option))).join(', ');
}
