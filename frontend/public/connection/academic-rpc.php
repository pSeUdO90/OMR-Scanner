<?php
declare(strict_types=1);
// Academic-only outbound bridge. Payloads are encrypted in the transient queue.
ini_set('display_errors','0');ini_set('memory_limit','256M');set_time_limit(65);
header('Cache-Control: no-store');header('X-Content-Type-Options: nosniff');
$c=require dirname(__DIR__,2).'/academic-online-private/config.php';
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
function db():mysqli{global $c;static $db;if(!$db){$d=$c['db'];$host=($d['host']??'')==='localhost'?'127.0.0.1':$d['host'];$last=null;for($attempt=0;$attempt<4;$attempt++){try{$db=new mysqli($host,$d['user'],$d['password'],$d['name'],(int)($d['port']??3306));$db->set_charset('utf8mb4');break;}catch(mysqli_sql_exception $e){$last=$e;if(!in_array((int)$e->getCode(),[2002,1040],true)||$attempt===3)throw $e;usleep((100000)*(1<<$attempt));}}if(!$db&&$last)throw $last;}return $db;}
function q(string $sql,array $args=[]):mysqli_stmt{$s=db()->prepare($sql);if($args){$types='';foreach($args as $a)$types.=is_int($a)?'i':'s';$s->bind_param($types,...$args);}$s->execute();return $s;}
function one(string $sql,array $a=[]):?array{return q($sql,$a)->get_result()->fetch_assoc();}
function reply(array $value,int $status=200):never{http_response_code($status);header('Content-Type: application/json');echo json_encode($value,JSON_THROW_ON_ERROR);exit;}
function failure(string $message,int $status):never{reply(['ok'=>false,'detail'=>$message,'error'=>$message],$status);}
function diagnostic_id():string{return bin2hex(random_bytes(8));}
set_exception_handler(function(Throwable $e){
 $id=diagnostic_id();$code=(int)$e->getCode();$state='';
 if(is_callable([$e,'getSqlState'])){$state=(string)$e->getSqlState();}
 error_log('Academic bridge failure id='.$id.' class='.get_class($e).' errno='.$code.' sqlstate='.$state);
 reply(['ok'=>false,'detail'=>'Academic connection is unavailable. Check whether the action completed before retrying.','error'=>'bridge_db_failure','correlation_id'=>$id,'retryable'=>false],503);
});
function seal(array $value,string $id,string $direction):string{global $c;$key=hash_hkdf('sha256',hex2bin($c['worker_token_hash']),32,'academic-http-bridge-v1');$iv=random_bytes(12);$tag='';$cipher=openssl_encrypt(gzencode(json_encode($value,JSON_THROW_ON_ERROR),3),'aes-256-gcm',$key,OPENSSL_RAW_DATA,$iv,$tag,$id.':'.$direction,16);if($cipher===false)throw new RuntimeException('Encryption failed');return base64_encode($iv.$cipher.$tag);}
function unseal(string $payload,string $id,string $direction):array{global $c;$raw=base64_decode($payload,true);if($raw===false||strlen($raw)<28)throw new RuntimeException('Invalid envelope');$key=hash_hkdf('sha256',hex2bin($c['worker_token_hash']),32,'academic-http-bridge-v1');$plain=openssl_decrypt(substr($raw,12,-16),'aes-256-gcm',$key,OPENSSL_RAW_DATA,substr($raw,0,12),substr($raw,-16),$id.':'.$direction);if($plain===false)throw new RuntimeException('Envelope authentication failed');$json=gzdecode($plain,100*1024*1024);return json_decode($json,true,128,JSON_THROW_ON_ERROR);}
function deliver(array $row):never{$r=unseal($row['result'],$row['id'],'response');q('DELETE FROM academic_http_requests WHERE id=? AND state=?',[$row['id'],'done']);http_response_code((int)$r['status']);foreach($r['headers'] as $pair){[$name,$value]=$pair;if(in_array(strtolower($name),['content-type','content-disposition','cache-control','set-cookie','location','etag','last-modified','accept-ranges','content-range','retry-after','x-request-id','server-timing'],true)&&!str_contains($value,"\r")&&!str_contains($value,"\n"))header($name.': '.$value,false);}$body=base64_decode($r['body'],true);$json=false;foreach($r['headers'] as $pair)if(strtolower($pair[0])==='content-type'&&str_contains(strtolower($pair[1]),'application/json'))$json=true;$accept=$_SERVER['HTTP_ACCEPT_ENCODING']??'';if($json&&strlen($body)>65536&&preg_match('/(?:^|,)\s*gzip\s*(?:;\s*q=([0-9.]+))?\s*(?:,|$)/i',$accept,$m)&&(!isset($m[1])||$m[1]===''||(float)$m[1]>0)){header('Content-Encoding: gzip');header('Vary: Accept-Encoding');echo gzencode($body,4);}else echo $body;exit;}
if(($_SERVER['HTTP_HOST']??'')!=='academic.jeeneetprep.in')failure('Host not allowed',403);
$mode=$_GET['bridge']??'';
if($mode==='status'){$w=one('SELECT last_seen FROM academic_http_workers WHERE id=?',['windows']);reply(['online'=>$w&&time()-(int)$w['last_seen']<=30]);}
if(in_array($mode,['claim','complete','heartbeat','worker-heartbeat','studio-export','reset-mail-config','reset-mail-status','reset-email','password-reset-email','login-reset-email'],true)){
 $auth=$_SERVER['HTTP_AUTHORIZATION']??'';
 if(!str_starts_with($auth,'Bearer ')||!hash_equals($c['worker_token_hash'],hash('sha256',substr($auth,7))))failure('Worker authentication required',401);
 if($_SERVER['REQUEST_METHOD']!=='POST')failure('Method not allowed',405);
 $raw=file_get_contents('php://input');if(strlen($raw)>90*1024*1024)failure('Response too large',413);$b=json_decode($raw?:'{}',true,128,JSON_THROW_ON_ERROR);
 q('INSERT INTO academic_http_workers(id,last_seen) VALUES(?,?) ON DUPLICATE KEY UPDATE last_seen=VALUES(last_seen)',['windows',time()]);
 if($mode==='worker-heartbeat')reply(['ok'=>true]);
 if($mode==='login-reset-email'){
  $email=strtolower(trim((string)($b['recipient']??'')));$code=(string)($b['code']??'');
  if(!filter_var($email,FILTER_VALIDATE_EMAIL)||strpbrk($email,"\r\n")||!preg_match('/^[0-9]{6}$/D',$code))failure('Invalid recovery message',400);
  q('CREATE TABLE IF NOT EXISTS academic_login_reset_mail (fingerprint CHAR(64) PRIMARY KEY, last_sent BIGINT NOT NULL DEFAULT 0, window_start BIGINT NOT NULL DEFAULT 0, attempts INT NOT NULL DEFAULT 0)');
  $key=hash('sha256',$email);q('INSERT IGNORE INTO academic_login_reset_mail(fingerprint) VALUES(?)',[$key]);
  db()->begin_transaction();$saved=one('SELECT * FROM academic_login_reset_mail WHERE fingerprint=? FOR UPDATE',[$key]);$now=time();$count=$now-(int)$saved['window_start']<3600?(int)$saved['attempts']:0;
  if($now-(int)$saved['last_sent']<60||$count>=5)failure('Recovery email limit reached; retry later',429);
  q('UPDATE academic_login_reset_mail SET last_sent=?,window_start=?,attempts=? WHERE fingerprint=?',[$now,$count?(int)$saved['window_start']:$now,$count+1,$key]);db()->commit();
  $body="Academic Studio login password reset code: ".$code."\n\nExpires in 5 minutes. Enter it only in the Forgot password form on academic.jeeneetprep.in. No school data is reset. If you did not request this, ignore this message and do not share the code.";
  $accepted=mail($email,'Academic Studio - login password reset verification',$body,"From: Academic Studio <noreply@academic.jeeneetprep.in>\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8");
  if(!$accepted)failure('Email server did not accept the reset code',503);
  reply(['ok'=>true,'accepted'=>true]);
 }
 if(in_array($mode,['reset-mail-config','reset-mail-status','reset-email','password-reset-email','login-reset-email'],true)){
  q('CREATE TABLE IF NOT EXISTS academic_reset_mail (id TINYINT PRIMARY KEY, recipient VARCHAR(254) NOT NULL, last_sent BIGINT NOT NULL DEFAULT 0, window_start BIGINT NOT NULL DEFAULT 0, attempts INT NOT NULL DEFAULT 0)');
  if($mode==='reset-mail-config'){
   $email=strtolower(trim((string)($b['recipient']??'')));
   if(!filter_var($email,FILTER_VALIDATE_EMAIL)||strpbrk($email,"\r\n"))failure('Invalid owner email',400);
   q('INSERT IGNORE INTO academic_reset_mail(id,recipient) VALUES(1,?)',[$email]);
   $saved=one('SELECT recipient FROM academic_reset_mail WHERE id=1');
   if(!hash_equals($saved['recipient'],$email))failure('The owner email is already pinned; change private server configuration to replace it.',409);
   reply(['ok'=>true,'configured'=>true,'mail_available'=>function_exists('mail')]);
  }
  if($mode==='reset-mail-status'){$saved=one('SELECT recipient FROM academic_reset_mail WHERE id=1');reply(['ok'=>true,'configured'=>(bool)$saved,'mail_available'=>function_exists('mail')]);}
  $code=(string)($b['code']??'');$email=strtolower((string)($b['recipient']??''));
  if(!preg_match('/^[0-9]{6}$/D',$code))failure('Invalid reset code format',400);
  db()->begin_transaction();$saved=one('SELECT * FROM academic_reset_mail WHERE id=1 FOR UPDATE');
  if(!$saved||!hash_equals($saved['recipient'],$email))failure('Owner email does not match configured recipient',403);
  $now=time();$count=$now-(int)$saved['window_start']<3600?(int)$saved['attempts']:0;
  if($now-(int)$saved['last_sent']<60||$count>=5)failure('Reset email limit reached; retry later',429);
  q('UPDATE academic_reset_mail SET last_sent=?,window_start=?,attempts=? WHERE id=1',[$now,$count?(int)$saved['window_start']:$now,$count+1]);db()->commit();
  $passwordReset=$mode==='password-reset-email';
  $body=$passwordReset?"Academic Studio main-login password reset code: ".$code."\n\nExpires in 5 minutes. Enter this code only in the main Academic Studio password-reset form. No school data is reset. Do not share this code.":"Academic Studio factory reset code: ".$code."\n\nExpires in 5 minutes. This code authorizes only the reset options previewed in your owner account.\nNo reset happens until you enter the code and confirm on academic.jeeneetprep.in.\nIf you did not request this, do not share this code.";
  $accepted=mail($saved['recipient'],$passwordReset?'Academic Studio - password reset verification':'Academic Studio - factory reset verification',$body,"From: Academic Studio <noreply@academic.jeeneetprep.in>\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8");
  if(!$accepted)failure('Email server did not accept the reset code',503);
  reply(['ok'=>true,'accepted'=>true]);
 }
 if($mode==='studio-export'){$d=one('SELECT revision,body FROM portal_documents WHERE name=?',['studio']);$roles=q('SELECT id,role_override FROM portal_users WHERE role_override IS NOT NULL')->get_result()->fetch_all(MYSQLI_ASSOC);reply(['ok'=>true,'payload'=>seal(['state'=>$d?json_decode($d['body'],true):null,'revision'=>$d?(int)$d['revision']:0,'roles'=>$roles],'migration','request')]);}
 if($mode==='claim'){
  $start=microtime(true);
  do{
   foreach(q('SELECT id FROM academic_http_requests WHERE state IN (?,?) AND expires_at<? LIMIT 10',['queued','running',time()])->get_result()->fetch_all(MYSQLI_ASSOC) as $expired){$response=seal(['status'=>503,'headers'=>[['Content-Type','application/json']],'body'=>base64_encode(json_encode(['detail'=>'Main computer disconnected. Check whether the action completed before retrying.','error'=>'Main computer disconnected.','request_id'=>$expired['id']]))],$expired['id'],'response');q('UPDATE academic_http_requests SET state=?,result=?,payload=NULL,expires_at=? WHERE id=? AND state IN (?,?)',['done',$response,time()+300,$expired['id'],'queued','running']);}
   $r=one('SELECT id FROM academic_http_requests WHERE state=? AND expires_at>? ORDER BY created_at,id LIMIT 1',['queued',time()]);
   if($r){$lease=bin2hex(random_bytes(32));$s=q('UPDATE academic_http_requests SET state=?,lease_token=?,expires_at=? WHERE id=? AND state=?',['running',$lease,time()+90,$r['id'],'queued']);if($s->affected_rows){$r=one('SELECT id,payload FROM academic_http_requests WHERE id=?',[$r['id']]);reply(['ok'=>true,'request'=>$r,'lease'=>$lease]);}}
   usleep(200000);
  }while(microtime(true)-$start<7);
  reply(['ok'=>true,'request'=>null]);
 }
 $id=(string)($b['id']??'');$lease=(string)($b['lease']??'');$r=one('SELECT id FROM academic_http_requests WHERE id=? AND state=? AND lease_token=? AND expires_at>?',[$id,'running',$lease,time()]);
 if(!$r)failure('Request lease expired',409);
 if($mode==='heartbeat'){q('UPDATE academic_http_requests SET expires_at=? WHERE id=?',[time()+90,$id]);reply(['ok'=>true]);}
 $result=(string)($b['result']??'');$decoded=unseal($result,$id,'response');if(!is_int($decoded['status']??null)||$decoded['status']<100||$decoded['status']>599)failure('Invalid status',400);
 q('UPDATE academic_http_requests SET state=?,payload=NULL,result=?,expires_at=? WHERE id=? AND lease_token=?',['done',$result,time()+600,$id,$lease]);reply(['ok'=>true]);
}
if($mode==='result'){
 $id=(string)($_GET['id']??'');$ticket=(string)($_SERVER['HTTP_X_ACADEMIC_TICKET']??'');$r=one('SELECT * FROM academic_http_requests WHERE id=? AND ticket_hash=?',[$id,hash('sha256',$ticket)]);
 if(!$r)failure('Request expired. Check records before retrying.',410);
 if($r['state']==='done')deliver($r);
 reply(['academic_request'=>$id,'ticket'=>$ticket],202);
}
$path=$_SERVER['REQUEST_URI']??'';
if(strtok($path,'?')==='/api/auth/login'&&$_SERVER['REQUEST_METHOD']==='POST'){$key=hash('sha256','login:'.($_SERVER['REMOTE_ADDR']??''));q('INSERT IGNORE INTO academic_http_limits(fingerprint,attempts,window_start) VALUES(?,0,?)',[$key,time()]);q('UPDATE academic_http_limits SET attempts=0,window_start=? WHERE fingerprint=? AND window_start<?',[time(),$key,time()-60]);$limit=one('SELECT attempts FROM academic_http_limits WHERE fingerprint=?',[$key]);if((int)$limit['attempts']>=10)failure('Too many login attempts. Retry in one minute.',429);q('UPDATE academic_http_limits SET attempts=attempts+1 WHERE fingerprint=?',[$key]);}
if(!str_starts_with($path,'/api/')||str_contains($path,"\r")||str_contains($path,"\n"))failure('API route not found',404);
if($_SERVER['REQUEST_METHOD']==='OPTIONS'){http_response_code(204);exit;}
if(!in_array($_SERVER['REQUEST_METHOD'],['GET','HEAD','POST','PUT','PATCH','DELETE'],true))failure('Method not allowed',405);
if(in_array($_SERVER['REQUEST_METHOD'],['POST','PUT','PATCH','DELETE'],true)&&($_SERVER['HTTP_ORIGIN']??'')!=='https://academic.jeeneetprep.in')failure('Origin not allowed',403);
$w=one('SELECT last_seen FROM academic_http_workers WHERE id=?',['windows']);$age=$w?max(0,time()-(int)$w['last_seen']):null;if(!$w||$age>30)reply(['ok'=>false,'detail'=>'Main computer offline. Full OMR features resume when it reconnects.','error'=>'worker_offline','worker_age_seconds'=>$age,'retryable'=>true],503);
if((int)($_SERVER['CONTENT_LENGTH']??0)>32*1024*1024)failure('Upload exceeds the 32 MB connection limit',413);
$queue=one('SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM academic_http_requests WHERE state IN (?,?)',['queued','running']);if((int)$queue['n']>=128)reply(['ok'=>false,'detail'=>'Main computer is busy. Retry shortly.','error'=>'queue_full','queue_count'=>(int)$queue['n'],'oldest_age_seconds'=>$queue['oldest']?max(0,time()-(int)$queue['oldest']):0,'retryable'=>true],503);
q('DELETE FROM academic_http_requests WHERE expires_at<? AND state=? LIMIT 20',[time()-600,'done']);
$headers=[];foreach(['CONTENT_TYPE'=>'content-type','HTTP_AUTHORIZATION'=>'authorization','HTTP_X_CSRF_TOKEN'=>'x-csrf-token','HTTP_ACCEPT'=>'accept','HTTP_RANGE'=>'range','HTTP_IF_NONE_MATCH'=>'if-none-match'] as $server=>$name)if(isset($_SERVER[$server]))$headers[$name]=$_SERVER[$server];
if(isset($_SERVER['HTTP_X_ACADEMIC_CONTENT_TYPE'])){if(!preg_match('/^multipart\/form-data;\s*boundary=[A-Za-z0-9._-]{1,100}$/D',$_SERVER['HTTP_X_ACADEMIC_CONTENT_TYPE']))failure('Invalid upload boundary',400);$headers['content-type']=$_SERVER['HTTP_X_ACADEMIC_CONTENT_TYPE'];}
if(isset($_COOKIE['omr_token']))$headers['cookie']='omr_token='.rawurlencode($_COOKIE['omr_token']);
$headers['origin']='https://academic.jeeneetprep.in';$headers['x-forwarded-for']=$_SERVER['REMOTE_ADDR']??'';
$body=file_get_contents('php://input',false,null,0,32*1024*1024+1);if(strlen($body)>32*1024*1024)failure('Upload too large',413);
$id=bin2hex(random_bytes(16));$ticket=bin2hex(random_bytes(32));$payload=seal(['method'=>$_SERVER['REQUEST_METHOD'],'target'=>$path,'headers'=>$headers,'body'=>base64_encode($body)],$id,'request');
q('INSERT INTO academic_http_requests(id,ticket_hash,state,payload,expires_at,created_at) VALUES(?,?,?,?,?,?)',[$id,hash('sha256',$ticket),'queued',$payload,time()+300,time()]);
$wait=($_SERVER['HTTP_X_ACADEMIC_FETCH']??'')==='1'?1:55;$start=microtime(true);
do{$r=one('SELECT * FROM academic_http_requests WHERE id=?',[$id]);if($r&&$r['state']==='done')deliver($r);usleep(150000);}while(microtime(true)-$start<$wait);
reply(['academic_request'=>$id,'ticket'=>$ticket],202);
