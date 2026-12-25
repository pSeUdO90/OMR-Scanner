import { FormEvent, ReactNode, Suspense, lazy, useState } from "react";
import { Navigate, Route, Routes, useSearchParams, useLocation } from "react-router-dom";
import { api } from "./api";
import { AuthUser, useAuth } from "./auth";
import { useBrandingLogo } from "./branding";
import WorkspaceShell, { NAV_ITEMS, ACADEMIC_MENU_GROUPS } from "./components/WorkspaceShell";
import { showToast } from "./components/ToastProvider";
const Students = lazy(() => import("./pages/Students"));
const StudentView = lazy(() => import("./pages/StudentView"));
const StudentProfiles = lazy(() => import('./pages/PeopleProfiles').then(module => ({ default: module.StudentProfiles })));
const StudentProfilePage = lazy(() => import('./pages/PeopleProfiles').then(module => ({ default: module.StudentProfilePage })));
const TeacherProfilePage = lazy(() => import('./pages/PeopleProfiles').then(module => ({ default: module.TeacherProfilePage })));
const SyllabusLibrary = lazy(() => import("./pages/SyllabusLibrary"));
const SyllabusMapping = lazy(() => import("./pages/SyllabusMapping"));
const Subjects = lazy(() => import("./pages/Subjects"));
const Layouts = lazy(() => import("./pages/Layouts"));
const OmrStudio = lazy(() => import("./pages/OmrStudio"));
const PdfLayoutImport = lazy(() => import("./pages/PdfLayoutImport"));
const LayoutDetail = lazy(() => import("./pages/LayoutDetail"));
const Exams = lazy(() => import("./pages/Exams"));
const Classes = lazy(() => import('./pages/Classes'));
const ExamTemplates = lazy(() => import('./pages/ExamTemplates'));
const ExamDetail = lazy(() => import("./pages/ExamDetail"));
const Evaluation = lazy(() => import("./pages/Evaluation"));
const Results = lazy(() => import("./pages/Results"));
const Settings = lazy(() => import("./pages/Settings"));
const Users = lazy(() => import("./pages/Users"));
import Login from "./pages/Login";
const StudentPortal = lazy(() => import("./pages/StudentPortal"));
const StudioWorkspace = lazy(() => import("./pages/StudioWorkspace"));
import OmrStudioHome from "./pages/OmrStudioHome";
const UserRoles = lazy(() => import("./pages/UserRoles"));
const AcademicMaster = lazy(() => import("./pages/AcademicMaster"));

const FactoryReset = lazy(() => import('./pages/FactoryReset'));
const OldExams = lazy(() => import("./pages/OldExams"));
const Teachers = lazy(() => import("./pages/Teachers"));
const QuestionBank = lazy(() => import("./pages/QuestionBank"));
const StudentScorecard = lazy(() => import("./pages/StudentScorecard"));
const BulkScorecardPrint = lazy(() => import("./pages/BulkScorecardPrint"));
const UpdateHistory = lazy(() => import("./pages/UpdateHistory"));
const BackupRestore = lazy(() => import("./pages/BackupRestore"));
const Analytics = lazy(() => import("./pages/Analytics"));

function can(user: AuthUser, tab: string, action = "view") {
  return (user.permissions?.[tab] || []).includes(action);
}

function Guard({ tab, user, children }: { tab: string; user: AuthUser; children: ReactNode }) {
  if (!can(user, tab, "view")) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function ExamWorkspace({user}:{user:AuthUser}){
  const [params]=useSearchParams();const tab=params.get('tab');
  return <Guard tab={tab==='results'?'reports':tab==='evaluation'?'evaluation':'exams'} user={user}><ExamDetail/></Guard>;
}

function ForcePasswordChange({ user }: { user: AuthUser }) {
  const { logout, refresh } = useAuth();
  const logoSrc=useBrandingLogo();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const mismatch = Boolean(newPassword && confirmPassword) && newPassword !== confirmPassword;
  return (
    <div className="login-screen">
      <form
        className="card login-card"
        onSubmit={async (e: FormEvent) => {
          e.preventDefault();
          setErr("");
          if (newPassword !== confirmPassword) {
            setErr("New passwords do not match.");
            return;
          }
          setBusy(true);
          try {
            await api.put("/api/auth/password", {
              current_password: currentPassword,
              new_password: newPassword,
            });
            await refresh();
          } catch (error) {
            setErr(error instanceof Error ? error.message : "Could not change the password");
          } finally {
            setBusy(false);
          }
        }}
      >
        <img src={logoSrc} alt="Gyana Vikash English Medium School" className="login-logo" />
        <h1>Choose a new password</h1>
        <p className="muted">
          {user.display_name || user.username} is signed in with a temporary password. Set your own password to
          continue.
        </p>
        <label>Temporary password<input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} autoComplete="current-password" required autoFocus /></label>
        <label>New password<input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} autoComplete="new-password" minLength={6} required /></label>
        <label>Confirm new password<input type="password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} autoComplete="new-password" minLength={6} required /></label>
        {mismatch && <p className="error">New passwords do not match.</p>}
        {err && <p className="error">{err}</p>}
        <button type="submit" disabled={busy || mismatch}>{busy ? "Saving…" : "Set Password"}</button>
        <button type="button" className="secondary" onClick={() => logout()}>Sign Out</button>
      </form>
    </div>
  );
}

export default function App() {
  const { user, ready, logout, refresh, connectionError } = useAuth();
  const location = useLocation();
  const logoSrc = useBrandingLogo();
  const [profileOpen, setProfileOpen] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  if (!ready) return <div className="login-screen"><p className="muted">Loading…</p></div>;
  if (!user && connectionError) return <div className="login-screen"><section className="card"><p role="alert">{connectionError}</p><button onClick={()=>void refresh().catch(()=>{})}>Retry connection</button><button className="secondary" onClick={()=>void logout()}>Return to sign in</button></section></div>;
  if (!user) return <Login />;
  if (user.must_change_password) return <ForcePasswordChange user={user} />;
  if(user.role === "student") return <Suspense fallback={<p role="status">Loading page…</p>}><StudentPortal/></Suspense>;
  const isTeacher = user.role === "teacher";
  const home = isTeacher ? "/omr-studio" :
    NAV_ITEMS.find((item) => can(user, item.tab))?.to || (can(user,'evaluation')?'/exams/evaluation':'/');
  return (
    <WorkspaceShell user={user} logoSrc={logoSrc} onProfile={() => setProfileOpen(true)} onLogout={() => void logout()}>
      <Suspense fallback={<p role="status">Loading page…</p>}>
        {user.hidden_menus?.includes(ACADEMIC_MENU_GROUPS.flatMap(group=>group.items).filter(item=>location.pathname===item.to||location.pathname.startsWith(item.to+'/')).sort((a,b)=>b.to.length-a.to.length)[0]?.to||'') ? <div className="card" role="status"><h2>Menu unavailable</h2><p>This submenu is hidden for your role. Select another workspace from the sidebar.</p></div> : <Routes>
          <Route path="/" element={can(user, "dashboard") ? <OmrStudioHome user={user}/> : <Navigate to={home} replace />} />
          <Route path="/omr-studio" element={<OmrStudioHome user={user}/>}/>
          <Route path="/students" element={<Guard tab="students" user={user}><Students /></Guard>} />
          <Route path="/teachers" element={<Guard tab="students" user={user}><Teachers /></Guard>} />
          <Route path="/classes" element={<Guard tab="students" user={user}><Classes /></Guard>} />
          <Route path="/students/:id" element={<Guard tab="students" user={user}><StudentView /></Guard>} />
          <Route path="/student-profiles" element={isTeacher || user.role === 'admin' ? <StudentProfiles /> : <Navigate to="/" replace />} />
          <Route path="/student-profiles/:id" element={isTeacher || user.role === 'admin' ? <StudentProfilePage /> : <Navigate to="/" replace />} />
          <Route path="/teacher-profile" element={isTeacher ? <TeacherProfilePage /> : <Navigate to="/" replace />} />
          <Route path="/teachers/:id/profile" element={user.role === 'admin' ? <TeacherProfilePage /> : <Navigate to="/" replace />} />
          <Route path="/subjects" element={<Guard tab="subjects" user={user}><Subjects /></Guard>} />
          <Route path="/syllabus-mapping" element={<Guard tab="exams" user={user}><SyllabusMapping/></Guard>} />
          <Route path="/syllabus" element={<Guard tab="subjects" user={user}><SyllabusLibrary /></Guard>} />
          <Route path="/question-bank" element={<Guard tab={isTeacher ? "question_bank" : "exams"} user={user}><QuestionBank /></Guard>} />
          <Route path="/layouts" element={<Guard tab="layouts" user={user}><Layouts /></Guard>} />
          <Route path="/layouts/pdf-import" element={<Guard tab="layouts" user={user}><PdfLayoutImport /></Guard>} />
          <Route path="/layouts/pdf-import/:id" element={<Guard tab="layouts" user={user}><PdfLayoutImport /></Guard>} />
          <Route path="/layouts/studio/:id" element={<Guard tab="layouts" user={user}><OmrStudio /></Guard>} />
          <Route path="/layouts/studio" element={<Guard tab="layouts" user={user}><OmrStudio /></Guard>} />
          <Route path="/layouts/:id" element={<Guard tab="layouts" user={user}><LayoutDetail /></Guard>} />
          <Route path="/exams" element={<Guard tab="exams" user={user}><Exams /></Guard>} />
          <Route path="/exams/create" element={can(user,'exams','edit')?<Exams createOnly/>:<Navigate to="/exams" replace/>} />
          <Route path="/exams/history" element={<Guard tab="students" user={user}><OldExams /></Guard>} />
          <Route path="/exams/templates" element={<Guard tab="exams" user={user}><ExamTemplates /></Guard>} />
          <Route path="/exams/evaluation" element={<Guard tab="evaluation" user={user}><Evaluation /></Guard>} />
          <Route path="/exams/:id" element={<ExamWorkspace user={user}/>} />
          <Route path="/exams/:id/results" element={<Guard tab="reports" user={user}><Results /></Guard>} />
          <Route path="/exams/:id/scorecards/bulk-print" element={<Guard tab="reports" user={user}><BulkScorecardPrint /></Guard>} />
          <Route path="/exams/:id/scorecards/:sheetId" element={<Guard tab="reports" user={user}><StudentScorecard /></Guard>} />
          <Route path="/evaluation" element={<Guard tab="evaluation" user={user}><Evaluation /></Guard>} />
          <Route path="/reports" element={<Navigate to="/analytics/reports" replace />} />
          <Route path="/analytics/*" element={<Guard tab="reports" user={user}><Analytics /></Guard>} />
          <Route path="/settings/factory-reset" element={user.role==='admin'?<FactoryReset/>:<Navigate to="/" replace/>}/>
          <Route path="/settings/user-roles" element={user.role==='admin'?<UserRoles/>:<Navigate to="/" replace/>}/>
          <Route path="/settings" element={<Guard tab="settings" user={user}><Settings /></Guard>} />
          <Route path="/settings/update-history" element={<Guard tab="settings" user={user}><UpdateHistory /></Guard>} />
          <Route path="/settings/backup-restore" element={user.role === "admin" ? <BackupRestore /> : <Navigate to="/" replace />} />
          <Route path="/settings/sync" element={user.role === "admin" ? <Guard tab="settings" user={user}><BackupRestore /></Guard> : <Navigate to="/settings" replace />} />
          <Route path="/studio/:view" element={<StudioWorkspace/>}/>
          <Route path="/master/academic" element={<AcademicMaster/>}/>
          <Route path="/master/:section" element={user.role==='admin'?<StudioWorkspace master/>:<Navigate to="/" replace/>}/>
          <Route path="/accounts/students" element={<Guard tab="users" user={user}><Users accountRole="student"/></Guard>}/>
          <Route path="/accounts/teachers" element={<Guard tab="users" user={user}><Users accountRole="teacher"/></Guard>}/>
          <Route path="/users" element={<Guard tab="users" user={user}><Users /></Guard>} />
          {isTeacher && <Route path="*" element={<Navigate to="/question-bank" replace />} />}
        </Routes>}
      </Suspense>
      {profileOpen && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <form
            className="modal"
            onSubmit={async (e: FormEvent) => {
              e.preventDefault();
              if (newPassword !== confirmPassword) {
                showToast("error", "New passwords do not match");
                return;
              }
              await api.put("/api/auth/password", {
                current_password: currentPassword,
                new_password: newPassword,
              });
              setCurrentPassword("");
              setNewPassword("");
              setConfirmPassword("");
              setProfileOpen(false);
            }}
          >
            <h3>Profile</h3>
            <p className="muted">{user.display_name || user.username} · {user.role}</p>
            <label>Current password<input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required /></label>
            <label>New password<input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} minLength={6} required /></label>
            <label>Confirm new password<input type="password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} minLength={6} required /></label>
            {newPassword && confirmPassword && newPassword !== confirmPassword && <p className="error">New passwords do not match.</p>}
            <div className="row-actions">
              <button type="button" className="secondary" onClick={() => setProfileOpen(false)}>Cancel</button>
              <button type="submit" disabled={Boolean(newPassword) && newPassword !== confirmPassword}>Change Password</button>
            </div>
          </form>
        </div>
      )}
    </WorkspaceShell>
  );
}
