<?php
declare(strict_types=1);
require __DIR__.'/common.php';
header('Cache-Control: no-store');header('X-Content-Type-Options: nosniff');header('Referrer-Policy: no-referrer');
ini_set('display_errors','0');
set_exception_handler(function(Throwable $e){if(isset($GLOBALS['db']))@$GLOBALS['db']->rollback();error_log('OMR online: '.get_class($e).' '.$e->getMessage());out(['ok'=>false,'error'=>'Online service unavailable. Contact the administrator.'],503);});
$test=getenv('GV_ONLINE_LOCAL_TEST')==='1';
if(!$test&&($_SERVER['HTTPS']??'off')==='off')stop('HTTPS required.',400);
$action=(string)($_GET['action']??'');$method=$_SERVER['REQUEST_METHOD'];
if(str_starts_with($action,'worker-')){
 if($action==='worker-install'){
  worker_auth(false);if($method!=='POST')stop('Method not allowed.',405);
  if(one("SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='portal_users'")['n']>0)stop('Database schema already installed.',409);
  $schema=file_get_contents(dirname(cfg()['storage']).'/schema.sql');if(!$schema)stop('Database schema unavailable.',503);
  db()->multi_query($schema);do{if($result=db()->store_result())$result->free();}while(db()->more_results()&&db()->next_result());out(['ok'=>true]);
 }
 $worker=worker_auth();
 if($action==='worker-input'&&$method==='POST'){$b=body();db()->begin_transaction();$j=require_lease($worker,$b);$f=one("SELECT * FROM portal_files WHERE id=? AND job_id=? AND category='input'",[(string)($b['file_id']??''),$j['id']]);db()->commit();if(!$f)stop('File not found.',404);download_file($f);}
 if($method!=='POST')stop('Method not allowed.',405);
 $b=$action==='worker-artifact'?$_POST:body();
 if($action==='worker-tags'){
  require_once __DIR__.'/collector-storage.php';$records=storeTransaction([],function(array &$s){$records=[];foreach(array_keys($s['records']) as $key)$records[$key]=tagPullResponse($s,$key)['record'];return [['records'=>$records],false];});out(['ok'=>true]+$records);
 }
 if($action==='worker-sync'){
  $accounts=$b['accounts']??null;$snapshot=$b['snapshot']??null;
  if(!is_array($accounts)||!count($accounts)||count($accounts)>5000||!is_array($snapshot))stop('Invalid snapshot.');
  foreach($accounts as $u)if(!is_int($u['id']??null)||$u['id']<1||!is_string($u['username']??null)||strlen($u['username'])>254||!preg_match('/^pbkdf2\$[a-f0-9]{32}\$[a-f0-9]{64}$/D',$u['password_hash']??'')||!in_array($u['role']??'', ['admin','teacher','operator'],true))stop('Invalid account snapshot.');
  if(!array_filter($accounts,fn($u)=>$u['role']==='admin'&&!empty($u['active'])))stop('An active source administrator is required.');
  db()->begin_transaction();query('UPDATE portal_users SET active=0');
  foreach($accounts as $u)query('INSERT INTO portal_users(id,username,email,name,password_hash,source_role,active,subject_ids,updated_at) VALUES(?,?,?,?,?,?,?,?,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE username=VALUES(username),email=VALUES(email),name=VALUES(name),password_hash=VALUES(password_hash),source_role=VALUES(source_role),active=VALUES(active),subject_ids=VALUES(subject_ids),updated_at=UTC_TIMESTAMP()',[$u['id'],$u['username'],$u['email']??'',$u['name'],$u['password_hash'],$u['role'],(int)!empty($u['active']),json_encode($u['subject_ids']??[])]);
  put_document('omr',$snapshot);
  if(isset($b['studio_seed'])&&is_array($b['studio_seed'])){query("INSERT IGNORE INTO portal_documents(name,revision,body,updated_at) VALUES('studio',0,'null',UTC_TIMESTAMP())");if(document('studio',true)['body']===null)put_document('studio',$b['studio_seed']);}
  audit('worker:'.$worker,'sync',['accounts'=>count($accounts)]);db()->commit();
  if(isset($b['catalog'])){$catalog=$b['catalog'];if(!is_array($catalog)||!isset($catalog['subjects'],$catalog['syllabi'],$catalog['exams']))stop('Invalid collector catalog.');$catalog['version']=hash('sha256',json_encode($catalog,JSON_THROW_ON_ERROR));require_once __DIR__.'/collector-storage.php';storeTransaction([],function(array &$s)use($catalog){$s['catalog']=$catalog;return [['ok'=>true],true];});put_document('catalog',$catalog);}
  out(['ok'=>true]);
 }
 if($action==='worker-claim'){
  db()->begin_transaction();
  query("UPDATE portal_jobs SET state='failed',error='Worker stopped during processing. Review local sheets before retrying.',lease_token=NULL,lease_until=NULL,updated_at=UTC_TIMESTAMP() WHERE state='running' AND lease_until<?",[time()]);
  query("UPDATE portal_jobs j LEFT JOIN portal_users u ON u.id=j.creator_id SET j.state='failed',j.error='Job creator no longer has administrator access.',j.updated_at=UTC_TIMESTAMP() WHERE j.state='queued' AND (u.id IS NULL OR u.active=0 OR COALESCE(u.role_override,u.source_role)<>'admin')");
  $j=one("SELECT * FROM portal_jobs WHERE state='queued' ORDER BY created_at,id LIMIT 1 FOR UPDATE");
  if(!$j){db()->commit();out(['ok'=>true,'job'=>null]);}
  $token=bin2hex(random_bytes(32));query("UPDATE portal_jobs SET state='running',attempts=attempts+1,lease_owner=?,lease_token=?,lease_until=?,updated_at=UTC_TIMESTAMP() WHERE id=?",[$worker,$token,time()+cfg()['lease_seconds'],$j['id']]);
  $files=all("SELECT id,display_name AS name,bytes,sha256 FROM portal_files WHERE job_id=? AND category='input'",[$j['id']]);audit('worker:'.$worker,'claim',['job'=>$j['id']]);db()->commit();
  out(['ok'=>true,'job'=>['id'=>$j['id'],'kind'=>$j['kind'],'exam_id'=>(int)$j['exam_id'],'creator_id'=>(int)$j['creator_id'],'options'=>json_decode($j['options'],true),'lease_token'=>$token,'files'=>$files]]);
 }
 if(in_array($action,['worker-heartbeat','worker-artifact','worker-complete','worker-fail'],true)){
  db()->begin_transaction();$j=require_lease($worker,$b);
  if($action==='worker-heartbeat')query('UPDATE portal_jobs SET lease_until=? WHERE id=?',[time()+cfg()['lease_seconds'],$j['id']]);
  if($action==='worker-artifact'){$f=store_upload($j['id'],'output','file');db()->commit();out(['ok'=>true,'file'=>$f]);}
  if($action==='worker-complete'||$action==='worker-fail'){
   $success=$action==='worker-complete';$result=json_encode($b['result']??[],JSON_THROW_ON_ERROR);if(strlen($result)>500000)stop('Result too large.');
   query('UPDATE portal_jobs SET state=?,result=?,error=?,lease_token=NULL,lease_until=NULL,updated_at=UTC_TIMESTAMP() WHERE id=?',[$success?'completed':'failed',$result,$success?null:mb_substr((string)($b['error']??'Processing failed.'),0,500),$j['id']]);audit('worker:'.$worker,$success?'complete':'fail',['job'=>$j['id']]);
  }db()->commit();out(['ok'=>true]);
 }
 stop('Unknown worker action.',404);
}
start_portal_session($test);
if($method==='POST'&&($_SERVER['HTTP_ORIGIN']??'')!==cfg()['origin'])stop('Origin not allowed.',403);
if($action==='login'&&$method==='POST'){
 $b=body(4096);$username=trim((string)($b['username']??$b['email']??''));$password=$b['password']??'';if(!is_string($password)||strlen($password)>128)stop('Invalid credentials.',401);
 $fingerprint=hash('sha256',($_SERVER['REMOTE_ADDR']??'unknown'));
 db()->begin_transaction();query('INSERT IGNORE INTO portal_login_attempts(fingerprint,attempts,window_start) VALUES(?,0,?)',[$fingerprint,time()]);$rate=one('SELECT * FROM portal_login_attempts WHERE fingerprint=? FOR UPDATE',[$fingerprint]);
 if((int)$rate['window_start']<time()-900){$rate['attempts']=0;query('UPDATE portal_login_attempts SET attempts=0,window_start=? WHERE fingerprint=?',[time(),$fingerprint]);}
 if((int)$rate['attempts']>=10){db()->commit();stop('Too many attempts. Try again in 15 minutes.',429);}query('UPDATE portal_login_attempts SET attempts=attempts+1 WHERE fingerprint=?',[$fingerprint]);db()->commit();
 $u=one('SELECT * FROM portal_users WHERE username=? OR (email<>\'\' AND email=?) ORDER BY username=? DESC LIMIT 1',[$username,strtolower($username),$username]);
 if(!$u||!(int)$u['active']||!password_matches($password,$u['password_hash']))stop('Username or password is incorrect.',401);
 query('DELETE FROM portal_login_attempts WHERE fingerprint=?',[$fingerprint]);session_regenerate_id(true);$_SESSION=['user_id'=>(int)$u['id'],'expires'=>time()+28800,'password_revision'=>hash('sha256',$u['password_hash']),'csrf'=>bin2hex(random_bytes(32))];audit($u['username'],'login');out(['ok'=>true,'role'=>$u['role_override']?:$u['source_role']]);
}
$u=current_user();$route=$_GET['route']??'';if($route==='admin'&&$action!=='logout')require_admin($u);
if($method==='POST'&&!hash_equals($_SESSION['csrf'],$_SERVER['HTTP_X_CSRF_TOKEN']??''))stop('Session changed. Reload and try again.',403);
if($action==='logout'&&$method==='POST'){$_SESSION=[];session_destroy();setcookie('gv_online','',['expires'=>time()-3600,'path'=>'/','secure'=>!$test,'httponly'=>true,'samesite'=>'Strict']);out(['ok'=>true]);}
if($action==='bootstrap'&&$method==='GET'){
 $catalog=document('catalog')['body']??[];
 if($u['role']==='admin')$catalog['teachers']=array_map(fn($t)=>public_user($t),all('SELECT * FROM portal_users WHERE active=1'));
 else{unset($catalog['teachers']);$allowed=$u['subject_ids'];$catalog['syllabi']=$catalog['syllabi']??[];foreach($catalog['syllabi'] as &$syllabus)$syllabus['nodes']=array_values(array_filter($syllabus['nodes'],fn($n)=>in_array($n['subject_id'],$allowed,true)));unset($syllabus);$catalog['exams']=array_values(array_filter($catalog['exams']??[],fn($e)=>in_array(strtolower($u['username']),$e['assigned_teacher_emails']??[],true)||in_array(strtolower($u['email']??''),$e['assigned_teacher_emails']??[],true)));}
 out(['ok'=>true,'role'=>$u['role'],'teacher'=>public_user($u),'csrf'=>$_SESSION['csrf'],'catalog'=>$catalog]);
}
if($action==='users'&&$method==='GET'){require_admin($u);out(['ok'=>true,'users'=>array_map(fn($r)=>public_user($r)+['locked'=>(int)$r['id']===(int)$u['id']],all('SELECT * FROM portal_users ORDER BY name'))]);}
if($action==='set-role'&&$method==='POST'){
 require_admin($u);$b=body(4096);$target=one('SELECT * FROM portal_users WHERE username=? OR email=? LIMIT 1',[(string)($b['email']??''),(string)($b['email']??'')]);$role=$b['role']??'';
 if(!$target||!in_array($role,['admin','teacher','operator'],true))stop('Choose an existing account and role.');if((int)$target['id']===(int)$u['id'])stop('Your own administrator role is protected.');
 query('UPDATE portal_users SET role_override=? WHERE id=?',[$role,(int)$target['id']]);audit($u['username'],'set-role',['user_id'=>$target['id'],'role'=>$role]);out(['ok'=>true]);
}
if($action==='state'&&$method==='GET'){$d=document('studio');out(['ok'=>true,'revision'=>$d['revision'],'state'=>studio_scope($d['body'],$u)]);}
if($action==='save-state'&&$method==='POST'){
 require_admin($u);$b=body();$s=$b['state']??null;if(!is_array($s)||!is_array($s['master']??null)||!is_array($s['rows']??null)||!is_array($s['entries']??null)||!is_array($s['teachers']??null))stop('Invalid Studio state.');
 db()->begin_transaction();query("INSERT IGNORE INTO portal_documents(name,revision,body,updated_at) VALUES('studio',0,'null',UTC_TIMESTAMP())");$old=document('studio',true);if(($b['revision']??null)!==$old['revision']){db()->rollback();stop('Another user changed the workspace. Reload before saving.',409);}put_document('studio',$s);audit($u['username'],'save-studio',['rows'=>count($s['rows'])]);db()->commit();out(['ok'=>true,'revision'=>$old['revision']+1]);
}
if($action==='submit-progress'&&$method==='POST'){
 if($u['role']!=='teacher')stop('Teacher access required.',403);$b=body(8192);db()->begin_transaction();$d=document('studio',true);$s=$d['body'];if(!$s)stop('The administrator must set up the workspace.',409);$scope=studio_scope($s,$u);$row=null;foreach($scope['rows'] as $r)if((string)$r['id']===(string)($b['row_id']??''))$row=$r;
 if(!$row)stop('This topic is not assigned to you.',403);$date=(new DateTimeImmutable('now',new DateTimeZone('Asia/Kolkata')))->format('Y-m-d');if(($b['date']??'')!==$date)stop('Progress must be entered for today.');
 $duration=$b['durationHours']??null;$period=$b['period']??null;$status=$b['status']??null;if(!in_array($duration,[1,2],true)||!is_int($period)||$period<1||$period>24||!in_array($status,['Pending','Running','Completed'],true)||!valid_uuid($b['submission_id']??null))stop('Choose a valid period and status.');
 foreach($s['entries'] as $e){if(($e['submission_id']??'')===$b['submission_id']){db()->rollback();out(['ok'=>true,'duplicate'=>true]);}if(($e['user_id']??null)===(int)$u['id']&&$e['date']===$date&&$period<(int)$e['period']+(int)($e['durationHours']??1)&&$period+$duration>(int)$e['period'])stop('These periods already have a submission.',409);}
 $campus=$s['sectionCampuses'][$row['section']]??'GOV';$timing=$s['campusTimings'][$campus]??['start'=>'08:00','end'=>'16:00'];$minutes=fn($v)=>(int)substr($v,0,2)*60+(int)substr($v,3,2);$slots=intdiv($minutes($timing['end'])-$minutes($timing['start']),60);if($period+$duration-1>$slots)stop('The selected periods do not fit the class timings.');
 $entry=['id'=>$b['submission_id'],'submission_id'=>$b['submission_id'],'user_id'=>(int)$u['id'],'teacher'=>$u['name'],'subject'=>$row['subject'],'section'=>$row['section'],'chapter'=>$row['chapter'],'topic'=>$row['topic'],'subtopic'=>$row['subtopic'],'date'=>$date,'period'=>(string)$period,'durationHours'=>$duration,'status'=>$status,'remarks'=>mb_substr((string)($b['remarks']??''),0,1500),'campus'=>$campus];
 array_unshift($s['entries'],$entry);foreach($s['rows'] as &$r)if($r['id']===$row['id'])$r['status']=$status;unset($r);put_document('studio',$s);audit($u['username'],'progress',['row_id'=>$row['id']]);db()->commit();out(['ok'=>true]);
}
if($action==='dashboard'&&$method==='GET'){
 if(!in_array($u['role'],['admin','operator'],true))stop('Staff administration access required.',403);$d=document('omr');out(['ok'=>true,'revision'=>$d['revision'],'snapshot'=>$d['body'],'workers'=>all('SELECT id,last_seen,version FROM portal_workers'),'jobs'=>all('SELECT id,kind,exam_id,state,attempts,error,created_at,updated_at FROM portal_jobs ORDER BY created_at DESC LIMIT 100'),'files'=>all("SELECT f.id,f.job_id,f.display_name,f.bytes FROM portal_files f JOIN portal_jobs j ON j.id=f.job_id WHERE f.category='output' AND j.state='completed' ORDER BY f.created_at DESC LIMIT 100")]);
}
if($action==='create-job'&&$method==='POST'){
 require_admin($u);$b=body(4096);$id=$b['request_key']??null;$kind=$b['kind']??'';$exam=$b['exam_id']??null;if(!valid_uuid($id)||!in_array($kind,['scan','evaluate','export-results','report-student','report-admin'],true)||!is_int($exam)||$exam<1)stop('Choose an exam and supported task.');
 $known=document('omr')['body']['tables']['exams']??[];if(!array_filter($known,fn($e)=>(int)$e['id']===$exam))stop('Exam is not in the synchronized catalog.');
 $options=[];if(str_starts_with($kind,'report-')){$sheet=$b['sheet_id']??null;if(!is_int($sheet)||!array_filter(document('omr')['body']['tables']['exam_sheets']??[],fn($s)=>(int)$s['id']===$sheet&&(int)$s['exam_id']===$exam))stop('Choose a sheet from this exam.');$options=['sheet_id'=>$sheet];}
 $existing=one('SELECT * FROM portal_jobs WHERE request_key=?',[$id]);if($existing){if((int)$existing['creator_id']!==(int)$u['id']||$existing['kind']!==$kind||(int)$existing['exam_id']!==$exam||json_decode($existing['options'],true)!==$options)stop('Request key conflict.',409);out(['ok'=>true,'id'=>$existing['id']]);}
 $job=uuid();query('INSERT INTO portal_jobs(id,request_key,creator_id,kind,exam_id,state,options,created_at,updated_at) VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())',[$job,$id,(int)$u['id'],$kind,$exam,$kind==='scan'?'draft':'queued',json_encode($options)]);audit($u['username'],'create-job',['job'=>$job,'kind'=>$kind]);out(['ok'=>true,'id'=>$job]);
}
if($action==='upload'&&$method==='POST'){require_admin($u);$id=(string)($_POST['job_id']??'');db()->begin_transaction();$j=one("SELECT * FROM portal_jobs WHERE id=? AND state='draft' AND creator_id=? FOR UPDATE",[$id,(int)$u['id']]);if(!$j)stop('Upload job unavailable.',409);$f=store_upload($id,'input','file');db()->commit();out(['ok'=>true,'file'=>$f]);}
if($action==='enqueue'&&$method==='POST'){require_admin($u);$b=body(4096);db()->begin_transaction();$j=one("SELECT * FROM portal_jobs WHERE id=? AND state='draft' AND creator_id=? FOR UPDATE",[(string)($b['job_id']??''),(int)$u['id']]);if(!$j||!one('SELECT id FROM portal_files WHERE job_id=?',[$j['id']]))stop('Upload at least one sheet first.');query("UPDATE portal_jobs SET state='queued',updated_at=UTC_TIMESTAMP() WHERE id=?",[$j['id']]);db()->commit();out(['ok'=>true]);}
if($action==='download'&&$method==='GET'){if(!in_array($u['role'],['admin','operator'],true))stop('Access denied.',403);$f=one("SELECT f.* FROM portal_files f JOIN portal_jobs j ON j.id=f.job_id WHERE f.id=? AND f.category='output' AND j.state='completed'",[(string)($_GET['id']??'')]);if(!$f)stop('File not found.',404);download_file($f);}
stop('Unknown action or method.',404);
function studio_scope(?array $s,array $u):?array {
 if(!$s||$u['role']==='admin')return $s;
 $teachers=array_values(array_filter($s['teachers']??[],fn($t)=>strtolower($t['email']??'')===strtolower($u['email']?:$u['username'])));
 $allowed=[];foreach($teachers as $t)foreach($t['sections']??[] as $sec){$mapping=$s['master']['allocations'][$sec]??[];foreach($mapping as $a)if($a['subject']===$t['subject']&&in_array($t['id'],$a['teacherIds']??[$a['teacherId']??null],true))$allowed[$sec.'|'.$t['subject']]=true;}
 $s['rows']=array_values(array_filter($s['rows'],fn($r)=>isset($allowed[$r['section'].'|'.$r['subject']])));$s['teachers']=$teachers;
 $s['entries']=array_values(array_filter($s['entries'],fn($e)=>isset($allowed[$e['section'].'|'.$e['subject']])&&(($e['user_id']??null)===(int)$u['id']||in_array($e['teacher'],array_column($teachers,'name'),true))));
 $s['master']['allocations']=$s['master']['allocations']??[];foreach($s['master']['allocations'] as $sec=>&$list)$list=array_values(array_filter($list,fn($a)=>isset($allowed[$sec.'|'.$a['subject']])));unset($list);
 unset($s['deletedTeachers'],$s['deletedMaster']);return $s;
}
