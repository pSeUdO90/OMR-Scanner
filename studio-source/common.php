<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
function cfg():array {
 static $c; if($c===null){$path=getenv('GV_ONLINE_CONFIG')?:dirname(__DIR__,2).'/academic-online-private/config.php';$c=require $path;if(getenv('GV_ONLINE_LOCAL_TEST')!=='1'&&($c['origin']??'')!=='https://academic.jeeneetprep.in')throw new RuntimeException('Only the approved academic deployment origin is allowed.');} return $c;
}
function db():mysqli {
 static $db;if(!$db){$c=cfg()['db'];$db=new mysqli($c['host'],$c['user'],$c['password'],$c['name'],(int)($c['port']??3306));$db->set_charset('utf8mb4');$db->query("SET time_zone = '+00:00'");}return $db;
}
function start_portal_session(bool $test):void {
 $dir=dirname(cfg()['storage']).'/sessions';if(!is_dir($dir)&&!mkdir($dir,0700,true))throw new RuntimeException('Session storage unavailable');
 session_save_path($dir);session_name('gv_online');session_set_cookie_params(['lifetime'=>0,'path'=>'/','secure'=>!$test,'httponly'=>true,'samesite'=>'Strict']);ini_set('session.use_strict_mode','1');if(!session_start())throw new RuntimeException('Session could not start');
}
function query(string $sql,array $params=[]):mysqli_stmt { $s=db()->prepare($sql);if($params){$types='';foreach($params as $p)$types.=is_int($p)?'i':'s';$s->bind_param($types,...$params);}$s->execute();return $s; }
function one(string $sql,array $p=[]):?array {return query($sql,$p)->get_result()->fetch_assoc();}
function all(string $sql,array $p=[]):array {return query($sql,$p)->get_result()->fetch_all(MYSQLI_ASSOC);}
function out(array $data,int $status=200):never {http_response_code($status);header('Content-Type: application/json; charset=utf-8');echo json_encode($data,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);exit;}
function stop(string $message,int $status=400):never {out(['ok'=>false,'error'=>$message],$status);}
function body(int $max=8388608):array {if((int)($_SERVER['CONTENT_LENGTH']??0)>$max)stop('Request too large.',413);$r=file_get_contents('php://input',false,null,0,$max+1);if(strlen($r)>$max)stop('Request too large.',413);try{$v=json_decode($r,true,128,JSON_THROW_ON_ERROR);}catch(Throwable){stop('Invalid JSON.');}if(!is_array($v))stop('Invalid request.');return $v;}
function uuid():string {$b=bin2hex(random_bytes(16));return substr($b,0,8).'-'.substr($b,8,4).'-4'.substr($b,13,3).'-a'.substr($b,17,3).'-'.substr($b,20);}
function valid_uuid(mixed $s):bool {return is_string($s)&&preg_match('/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/D',$s)===1;}
function audit(string $actor,string $action,array $detail=[]):void {query('INSERT INTO portal_audit(actor,action,detail,created_at) VALUES(?,?,?,UTC_TIMESTAMP())',[$actor,$action,json_encode($detail,JSON_THROW_ON_ERROR)]);}
function document(string $name,bool $lock=false):array {$r=one('SELECT * FROM portal_documents WHERE name=?'.($lock?' FOR UPDATE':''),[$name]);return $r?['revision'=>(int)$r['revision'],'body'=>json_decode($r['body'],true,128,JSON_THROW_ON_ERROR)]:['revision'=>0,'body'=>null];}
function put_document(string $name,array $v):void {query('INSERT INTO portal_documents(name,revision,body,updated_at) VALUES(?,1,?,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE revision=revision+1,body=VALUES(body),updated_at=UTC_TIMESTAMP()',[$name,json_encode($v,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE)]);}
function current_user():array {
 $id=$_SESSION['user_id']??null;$u=$id?one('SELECT * FROM portal_users WHERE id=?',[(int)$id]):null;
 if(!$u||!(int)$u['active']||($_SESSION['expires']??0)<time()||!hash_equals($_SESSION['password_revision']??'',hash('sha256',$u['password_hash'])))stop('Sign in to continue.',401);
 $u['role']=$u['role_override']?:$u['source_role'];$u['subject_ids']=json_decode($u['subject_ids'],true);return $u;
}
function require_admin(array $u):void {if($u['role']!=='admin')stop('Administrator access required.',403);}
function public_user(array $u):array {return ['id'=>(int)$u['id'],'email'=>$u['email']?:$u['username'],'username'=>$u['username'],'name'=>$u['name'],'role'=>$u['role_override']??$u['source_role'],'subject_ids'=>is_array($u['subject_ids'])?$u['subject_ids']:json_decode($u['subject_ids'],true)];}
function password_matches(string $password,string $hash):bool {
 if(preg_match('/^pbkdf2\$([a-f0-9]{32})\$([a-f0-9]{64})$/D',$hash,$m))return hash_equals($m[2],hash_pbkdf2('sha256',$password,$m[1],120000,64,false));
 return password_verify($password,$hash);
}
function worker_auth(bool $record=true):string {
 $token=$_SERVER['HTTP_AUTHORIZATION']??'';if(!str_starts_with($token,'Bearer ')||!hash_equals(cfg()['worker_token_hash'],hash('sha256',substr($token,7))))stop('Worker authentication required.',401);
 $id=$_SERVER['HTTP_X_WORKER_ID']??'';if(!preg_match('/^[A-Za-z0-9_.-]{1,100}$/D',$id))stop('Invalid worker ID.');
 if($record)query('INSERT INTO portal_workers(id,last_seen,version) VALUES(?,?,?) ON DUPLICATE KEY UPDATE last_seen=VALUES(last_seen),version=VALUES(version)',[$id,time(),'1.0']);return $id;
}
function require_lease(string $worker,array $b):array {
 $j=one('SELECT * FROM portal_jobs WHERE id=? FOR UPDATE',[(string)($b['job_id']??'')]);
 if(!$j||$j['state']!=='running'||$j['lease_owner']!==$worker||(int)$j['lease_until']<time()||!hash_equals($j['lease_token']??'',(string)($b['lease_token']??'')))stop('Job lease expired or reassigned.',409);return $j;
}
function file_path(array $f):string {if(!preg_match('/^[a-f0-9]{64}$/D',$f['storage_name']))throw new RuntimeException('Invalid stored file');return cfg()['storage'].'/'.$f['storage_name'];}
function download_file(array $f):never {$p=file_path($f);if(!is_file($p))stop('File unavailable.',404);header('Content-Type: '.$f['mime']);header('Content-Length: '.filesize($p));header("Content-Disposition: attachment; filename*=UTF-8''".rawurlencode($f['display_name']));readfile($p);exit;}
function store_upload(string $job,string $category,string $field):array {
 $f=$_FILES[$field]??null;if(!$f||$f['error']!==UPLOAD_ERR_OK||!is_uploaded_file($f['tmp_name']))stop('Upload failed. Check hosting upload size limits.');
 if($f['size']<1||$f['size']>cfg()['max_file_bytes'])stop('File is empty or exceeds the upload limit.',413);
 $mime=(new finfo(FILEINFO_MIME_TYPE))->file($f['tmp_name']);$allowed=$category==='input'?['image/png','image/jpeg','image/tiff','application/pdf']:['application/pdf','application/zip','application/json','text/plain','text/csv','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'];
 if(!in_array($mime,$allowed,true))stop('Unsupported file type.');
 $dir=cfg()['storage'];if(!is_dir($dir)&&!mkdir($dir,0700,true))throw new RuntimeException('Storage unavailable');
 $id=uuid();$name=bin2hex(random_bytes(32));$hash=hash_file('sha256',$f['tmp_name']);$display=mb_substr(preg_replace('/[^\pL\pN ._()-]/u','_',basename($f['name'])),0,180);
 if(!move_uploaded_file($f['tmp_name'],$dir.'/'.$name))throw new RuntimeException('Upload could not be saved');chmod($dir.'/'.$name,0600);
 try{query('INSERT INTO portal_files(id,job_id,category,display_name,storage_name,mime,bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?,?,UTC_TIMESTAMP())',[$id,$job,$category,$display,$name,$mime,(int)$f['size'],$hash]);}catch(Throwable $e){unlink($dir.'/'.$name);throw $e;}return ['id'=>$id,'name'=>$display,'bytes'=>(int)$f['size'],'sha256'=>$hash];
}
