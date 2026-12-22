import PasswordRecovery from '../components/PasswordRecovery';
import {FormEvent,useState} from 'react';
import {useAuth} from '../auth';
import {APP_NAME,useBrandingLogo} from '../branding';
import BrandAttribution from '../components/BrandAttribution';
import {Icon,iconPaths} from '../components/Icons';
export default function Login(){
  const logo=useBrandingLogo(),{login}=useAuth();
  const [recoveryOpen,setRecoveryOpen]=useState(false);
  const [username,setUsername]=useState('admin'),[password,setPassword]=useState(''),[visible,setVisible]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function submit(event:FormEvent){event.preventDefault();if(busy)return;setBusy(true);setError('');try{await login(username,password);}catch(error){setError(error instanceof Error?error.message:'Could not sign in');}finally{setBusy(false);}}
  return <div className="login-workspace">
    <div className="login-brand">
      <img src={logo} alt="Gyana Vikash English Medium School"/>
      <BrandAttribution/>
    </div>
    <div className="login-layout"><section className="login-story"><span className="eyebrow">A connected assessment workspace</span><h1>Every response.<br/>A clearer picture.</h1><p>Design OMR sheets, evaluate assessments and understand student performance in one place.</p><div className="login-feature-cards"><div><span className="feature-icon coral"><Icon path={iconPaths.layouts} size={23}/></span><strong>Design</strong><small>Your sheets, your layout.</small></div><div><span className="feature-icon mint"><Icon path={iconPaths.scan} size={23}/></span><strong>Evaluate</strong><small>From scans to results.</small></div><div><span className="feature-icon yellow"><Icon path={iconPaths.results} size={23}/></span><strong>Understand</strong><small>See student progress.</small></div></div></section><form className="card login-card" aria-label="Sign in" onSubmit={event=>void submit(event)}><span className="login-access-icon"><Icon path={iconPaths.lock} size={23}/></span><span className="eyebrow">{APP_NAME.split(' - ')[0]}</span><h2>Welcome back.</h2><p className="muted">Sign in to your examination workspace.</p><label>Username<input value={username} onChange={event=>setUsername(event.target.value)} autoComplete="username" autoCapitalize="none" spellCheck={false} required/></label><label>Password<div className="password-input"><input type={visible?'text':'password'} value={password} onChange={event=>setPassword(event.target.value)} autoComplete="current-password" required/><button type="button" aria-label={visible?'Hide password':'Show password'} aria-pressed={visible} onClick={()=>setVisible(!visible)}><Icon path={iconPaths.eye}/></button></div></label>{error&&<p className="error" role="alert">{error}</p>}<button className="login-submit" type="submit" disabled={busy}>{busy?'Signing in…':'Sign in to workspace'}<Icon path={iconPaths.arrow}/></button><button type="button" className="secondary" onClick={()=>setRecoveryOpen(true)}>Forgot password?</button><p className="login-security"><Icon path={iconPaths.lock} size={13}/>Access is managed by your administrator.</p></form></div>
    {recoveryOpen&&<PasswordRecovery initialUsername={username} onClose={()=>setRecoveryOpen(false)}/>}
    <footer className="login-copyright">GV OMR App · Designed by SID</footer>
  </div>;
}
