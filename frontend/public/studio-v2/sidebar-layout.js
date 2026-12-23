const sidebar=document.querySelector('aside'),sidebarNavigation=document.createElement('div');sidebarNavigation.className='sidebar-navigation';
const sidebarFooter=sidebar.querySelector('.sidebar-bottom');
[...sidebar.children].filter(el=>el.matches('.nav-label,nav')).forEach(el=>sidebarNavigation.append(el));sidebar.insertBefore(sidebarNavigation,sidebarFooter);
const sidebarLayoutStyles=document.createElement('style');sidebarLayoutStyles.textContent=`
@media(min-width:801px){aside{height:100dvh;overflow:hidden;padding:22px 18px 16px}.sidebar-navigation{flex:1;min-height:0;overflow-y:auto;scrollbar-width:thin;scrollbar-color:var(--line) transparent;padding-right:3px}.sidebar-bottom{flex-shrink:0;margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}aside .school{margin-bottom:14px}aside .nav-label{margin:17px 12px 8px}aside nav button{padding-top:11px;padding-bottom:11px;margin-bottom:3px}aside nav button.active{padding-top:10px;padding-bottom:10px}.sidebar-bottom .workspace{padding:11px;margin-bottom:12px}.sidebar-bottom .workspace-role-switch{margin-bottom:11px}.sidebar-bottom .unified-identity{padding:0 0 9px}.sidebar-bottom .profile{font-size:12px}}
@media(max-width:800px){.sidebar-navigation{display:block}.sidebar-navigation .nav-label{display:none}.sidebar-navigation nav{margin-top:9px}.sidebar-bottom{padding:0;border:0}}
.subject-row .running-topic+.running-topic:before{content:' · '}
`;document.head.append(sidebarLayoutStyles);
// One account block in the footer; the header already carries the signed-in name.
const compactSidebarStyles=document.createElement('style');compactSidebarStyles.textContent=`
@media(min-width:801px){
aside{padding:18px 15px 12px;gap:0}.brand{font-size:18px;flex-shrink:0;gap:9px}.brand .logo{width:32px;height:33px;font-size:21px}.school{margin:6px 0 13px 41px!important;font-size:10px;letter-spacing:1.7px;flex-shrink:0}
.sidebar-navigation{padding-right:2px}.sidebar-navigation .nav-label{margin:12px 10px 6px;font-size:10px;line-height:1.2;letter-spacing:1.5px}.sidebar-navigation nav{margin:0}.sidebar-navigation nav button{min-height:37px;margin:0 0 2px;padding:8px 10px;font-size:14px;line-height:20px;gap:10px}.sidebar-navigation nav button.active{padding:7px 9px}.sidebar-navigation .nav-icon{font-size:17px;width:18px}
.sidebar-bottom{margin-top:8px;padding-top:10px}.sidebar-bottom>.profile{display:none}.sidebar-bottom .unified-identity{padding:0 3px 7px;line-height:1.3}.sidebar-bottom .unified-identity span{margin-bottom:0;font-size:12px}.sidebar-bottom .unified-identity:has(>span:only-child:empty){display:none}.sidebar-bottom .workspace-role-switch{margin-bottom:8px;padding:3px;gap:2px}.workspace-role-switch button{padding:7px 3px;font-size:12px;line-height:17px}.sidebar-bottom .workspace{padding:10px 11px;margin:0;font-size:12px;line-height:1.3;border-radius:8px}.sidebar-bottom .workspace small{font-size:11px;line-height:1.3;margin-top:4px}
}
@media(min-width:801px) and (max-height:760px){aside{padding-top:13px;padding-bottom:10px}.school{margin-bottom:7px!important}.sidebar-navigation .nav-label{margin-top:9px;margin-bottom:5px}.sidebar-navigation nav button{min-height:34px;padding-top:6px;padding-bottom:6px}.sidebar-navigation nav button.active{padding-top:5px;padding-bottom:5px}.sidebar-bottom{margin-top:5px;padding-top:7px}.sidebar-bottom .workspace small{display:none}.sidebar-bottom .workspace{padding:8px 10px}.sidebar-bottom .unified-identity{padding-bottom:6px}}
@media(min-width:801px) and (max-height:620px){aside .school{display:none}.brand{margin-bottom:5px}.sidebar-navigation nav button{min-height:30px;padding-top:4px;padding-bottom:4px;font-size:13px}.sidebar-navigation nav button.active{padding-top:3px;padding-bottom:3px}.sidebar-navigation .nav-label{margin-top:7px;font-size:9px}.sidebar-bottom .unified-identity{display:none}.workspace-role-switch button{padding-top:5px;padding-bottom:5px}}
`;document.head.append(compactSidebarStyles);

const singleAccountStyles=document.createElement('style');singleAccountStyles.textContent='.sidebar-bottom .unified-identity,.sidebar-bottom>.profile{display:none!important}';document.head.append(singleAccountStyles);

const teacherDashboardItem=document.querySelector('[data-view=teacherdashboard]'),collectorItem=document.querySelector('[data-view=collector]');if(teacherDashboardItem&&collectorItem)collectorItem.before(teacherDashboardItem);
const teacherMenuComfortStyles=document.createElement('style');teacherMenuComfortStyles.textContent=`
@media(min-width:801px){
body.teacher-workspace aside{padding:22px 16px 16px}
body.teacher-workspace aside .brand{font-size:20px;gap:11px}
body.teacher-workspace aside .brand .logo{width:36px;height:38px;font-size:24px}
body.teacher-workspace aside .school{display:block;margin:9px 0 24px 47px!important;font-size:11px;letter-spacing:2px}
body.teacher-workspace .sidebar-navigation nav button{font-size:16px;line-height:22px;min-height:50px;padding:13px 12px;margin-bottom:6px;gap:12px}
body.teacher-workspace .sidebar-navigation nav button.active{padding:12px 11px}
body.teacher-workspace .sidebar-navigation .nav-icon{font-size:20px;width:20px}
body.teacher-workspace .sidebar-bottom{padding-top:12px;margin-top:12px}
body.teacher-workspace .sidebar-bottom .workspace{padding:13px;font-size:14px}
body.teacher-workspace .sidebar-bottom .workspace small{display:block;font-size:12px;margin-top:6px}
}
`;document.head.append(teacherMenuComfortStyles);
const spaciousMenuStyles=document.createElement('style');spaciousMenuStyles.textContent=`
@media(min-width:801px){
body aside{padding:25px 18px 16px}
body aside .brand{font-size:20px;gap:11px}
body aside .brand .logo{width:36px;height:38px;font-size:24px}
body aside .school{display:block!important;margin:10px 0 27px 47px!important;font-size:11px;letter-spacing:2px}
body .sidebar-navigation .nav-label{font-size:11px;letter-spacing:1.7px;line-height:1.4;margin:20px 12px 10px}
body .sidebar-navigation nav button,body.teacher-workspace .sidebar-navigation nav button{font-size:16px;line-height:23px;min-height:52px;padding:14px 12px;margin-bottom:7px;gap:12px}
body .sidebar-navigation nav button.active,body.teacher-workspace .sidebar-navigation nav button.active{padding:13px 11px}
body .sidebar-navigation .nav-icon,body.teacher-workspace .sidebar-navigation .nav-icon{font-size:20px;width:20px}
body .sidebar-bottom{padding-top:12px;margin-top:10px}
body .sidebar-bottom .workspace-role-switch button{font-size:13px;padding:9px 5px}
body .sidebar-bottom .workspace{font-size:13px;padding:12px}
body .sidebar-bottom .workspace small{display:block;font-size:11px;margin-top:5px}
body.teacher-workspace aside .school{margin-bottom:24px!important}
}
`;document.head.append(spaciousMenuStyles);
const academicYearBox=document.querySelector('.sidebar-bottom .workspace');
if(academicYearBox){
 const yearHeader=document.createElement('span');yearHeader.className='header-academic-year';yearHeader.innerHTML='Academic Year <b>2026–27</b>';
 document.querySelector('header .header-right').prepend(yearHeader);
 academicYearBox.remove();
}
const academicYearStyles=document.createElement('style');academicYearStyles.textContent=`.header-academic-year{font-size:12px;color:var(--muted);white-space:nowrap;padding:7px 10px;border:1px solid var(--line);border-radius:7px}.header-academic-year b{color:var(--ink);font-weight:600;margin-left:4px}@media(max-width:600px){.header-academic-year{font-size:11px;padding:5px 7px}.header-academic-year b{margin-left:2px}header .header-right>.avatar{display:none}}`;document.head.append(academicYearStyles);

const topToastStyle=document.createElement('style');topToastStyle.textContent='.toast{top:90px;bottom:auto;right:24px;max-width:min(580px,calc(100vw - 32px));z-index:1000}@media(max-width:600px){.toast{top:70px;right:16px}}';document.head.append(topToastStyle);
