import {Icon,iconPaths} from './Icons';
export type RecordView='cards'|'table';
export default function RecordViewToggle({view,onChange}:{view:RecordView;onChange:(view:RecordView)=>void}){
  return <div className="view-toggle" role="group" aria-label="Record display"><button type="button" aria-label="Card view" aria-pressed={view==='cards'} onClick={()=>onChange('cards')}><Icon path={iconPaths.dashboard} size={16}/><span>Cards</span></button><button type="button" aria-label="Table view" aria-pressed={view==='table'} onClick={()=>onChange('table')}><Icon path={iconPaths.menu} size={16}/><span>Table</span></button></div>;
}
