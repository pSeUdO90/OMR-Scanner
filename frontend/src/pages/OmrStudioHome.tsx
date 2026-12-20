import {Navigate} from 'react-router-dom';
import type {AuthUser} from '../auth';
import {ACADEMIC_MENU_GROUPS,academicMenuAllowed} from '../components/WorkspaceShell';
import Dashboard from './Dashboard';
export default function OmrStudioHome({user}:{user:AuthUser}){
 if((user.permissions?.dashboard||[]).includes('view'))return <Dashboard/>;
 const first=ACADEMIC_MENU_GROUPS[0].items.find(item=>academicMenuAllowed(item,user))||ACADEMIC_MENU_GROUPS.find(group=>group.label==='Question Bank')?.items.find(item=>academicMenuAllowed(item,user));
 return first?<Navigate to={first.to} replace/>:<p>No OMR screens are assigned to this account.</p>;
}
