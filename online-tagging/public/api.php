<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: no-referrer');
ini_set('display_errors', '0');
function respond(array $data,int $status=200):never{http_response_code($status);echo json_encode($data,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);exit;}
function fail(string $text,int $status=400):never{respond(['ok'=>false,'error'=>$text],$status);}
set_exception_handler(function(Throwable $e){error_log('OMR collection API failure: '.get_class($e).(getenv('GV_TAG_LOCAL_TEST')==='1'?' '.$e->getMessage().' at '.$e->getLine():''));fail('The collection service is unavailable. Retry, or contact the administrator.',503);});
require __DIR__.'/storage.php';
$config=omrConfig();
$origin=rtrim($config['public_origin'],'/');
$secure=(!empty($_SERVER['HTTPS'])&&$_SERVER['HTTPS']!=='off');
if(!$secure && getenv('GV_TAG_LOCAL_TEST')!=='1')fail('Open this form using HTTPS.',400);
session_set_cookie_params(['lifetime'=>0,'path'=>'/','secure'=>$secure,'httponly'=>true,'samesite'=>'Strict']);
ini_set('session.use_strict_mode','1');session_name('gv_tag_session');session_start();
$action=$_GET['action']??'';
$method=$_SERVER['REQUEST_METHOD'];
if(!in_array($action,['login','logout','bootstrap','load','save'],true))fail('Unknown action.',404);
if(($action==='bootstrap'&&$method!=='GET')||($action!=='bootstrap'&&$method!=='POST'))fail('Method not allowed.',405);
$body=[];
if($method==='POST'){
    if(($_SERVER['HTTP_ORIGIN']??'')!==$origin)fail('Origin not allowed.',403);
    $raw=file_get_contents('php://input',false,null,0,524289);
    if(strlen($raw)>524288)fail('Submission is too large.',413);
    try{$body=json_decode($raw,true,32,JSON_THROW_ON_ERROR);}catch(Throwable $e){fail('Invalid request JSON.');}
    if(!is_array($body))fail('Invalid request.');
}
if($action==='login'){
    $directory=$config['rate_dir'];if(!is_dir($directory)&&!mkdir($directory,0700,true))fail('Login service unavailable.',503);
    $key=hash('sha256',$_SERVER['REMOTE_ADDR']??'unknown');$handle=fopen($directory.'/'.$key.'.json','c+');
    if(!$handle||!flock($handle,LOCK_EX))fail('Login service unavailable.',503);
    $attempts=json_decode(stream_get_contents($handle),true)?:[];$attempts=array_values(array_filter($attempts,fn($t)=>is_int($t)&&$t>time()-900));
    if(count($attempts)>=10){flock($handle,LOCK_UN);fclose($handle);fail('Too many attempts. Retry in 15 minutes.',429);}
    $attempts[]=time();rewind($handle);ftruncate($handle,0);fwrite($handle,json_encode($attempts));flock($handle,LOCK_UN);fclose($handle);
    $email=strtolower(trim((string)($body['email']??'')));$teacher=onlineTeacher($config,$email);
    if(!$teacher||!is_string($body['password']??null)||strlen($body['password'])>128||!teacherPasswordMatches($body['password'],$teacher['password_hash']))fail('Email or access password is incorrect.',401);
    @unlink($directory.'/'.$key.'.json');
    session_regenerate_id(true);$_SESSION=['email'=>$email,'password_revision'=>hash('sha256',$teacher['password_hash']),'expires'=>time()+28800,'csrf'=>bin2hex(random_bytes(32))];respond(['ok'=>true]);
}
$email=$_SESSION['email']??'';$teacher=onlineTeacher($config,$email);
if(!$teacher||($_SESSION['expires']??0)<time()||!hash_equals(hash('sha256',$teacher['password_hash']),$_SESSION['password_revision']??'')){$_SESSION=[];fail('Sign in to continue.',401);}
if($method==='POST'&&!hash_equals($_SESSION['csrf'],$_SERVER['HTTP_X_CSRF_TOKEN']??''))fail('Your session changed. Reload and sign in again.',403);
if($action==='logout'){$_SESSION=[];session_destroy();respond(['ok'=>true]);}
$catalogResponse=hostedRequest($config,['action'=>'catalog']);$catalog=$catalogResponse['catalog'];
$allowedSubjects=array_map('intval',$teacher['subject_ids']);$allowedExams=isset($teacher['id'])?array_column($catalog['exams'],'id'):(($teacher['exam_ids']??[])?:array_column($catalog['exams'],'id'));
$catalog['exams']=array_values(array_filter($catalog['exams'],function($e)use($allowedExams,$allowedSubjects,$email){return in_array($email,$e['assigned_teacher_emails']??[],true)&&in_array($e['id'],$allowedExams,true)&&count(array_filter($e['subject_maps'],fn($m)=>in_array($m['subject_id'],$allowedSubjects,true)));}));
foreach($catalog['syllabi'] as &$c)$c['nodes']=array_values(array_filter($c['nodes'],fn($n)=>in_array($n['subject_id'],$allowedSubjects,true)));unset($c);
if($action==='bootstrap')respond(['ok'=>true,'csrf'=>$_SESSION['csrf'],'teacher'=>['name'=>$teacher['name'],'email'=>$email,'subject_ids'=>$allowedSubjects],'catalog'=>$catalog]);
function byId(array $rows,mixed $id):?array{if(!is_int($id))return null;foreach($rows as $row)if($row['id']===$id)return $row;return null;}
$exam=byId($catalog['exams'],$body['exam_id']??null);$syllabus=byId($catalog['syllabi'],$body['syllabus_id']??null);
if(!$exam||!$syllabus)fail('Choose an allotted exam and an active syllabus.',403);
// An exported exam's assigned syllabus is authoritative; unassigned exams can select one.
if(!empty($exam['syllabus_id'])&&$exam['syllabus_id']!==$syllabus['id'])fail('This exam uses a different syllabus. Choose its assigned syllabus.');
$questionSubjects=[];foreach($exam['subject_maps'] as $map){if(in_array($map['subject_id'],$allowedSubjects,true))for($q=$map['start_q'];$q<=$map['end_q'];$q++)$questionSubjects[$q]=$map['subject_id'];}
$payload=['action'=>$action,'teacher_revision'=>teacherRevision($teacher),'exam'=>['id'=>$exam['id'],'name'=>$exam['name'],'total_questions'=>$exam['total_questions']],'syllabus'=>['id'=>$syllabus['id'],'name'=>$syllabus['name'],'version'=>$syllabus['version']],'teacher'=>['email'=>$email,'name'=>$teacher['name']],'allowed_questions'=>array_keys($questionSubjects),'catalog_version'=>$catalog['version']];
if($action==='save'){
    if(!hash_equals($catalog['version'],(string)($body['catalog_version']??'')))fail('The syllabus catalog changed. Download your edits, then reload the page.',409);
    if(!is_int($body['expected_revision']??null)||$body['expected_revision']<0)fail('Invalid revision.');
    if(!is_string($body['submission_id']??null)||!preg_match('/^[a-f0-9-]{36}$/i',$body['submission_id']))fail('Invalid submission ID.');
    $questions=$body['questions']??null;if(!is_array($questions)||!array_is_list($questions)||count($questions)<1||count($questions)>300)fail('Save between 1 and 300 changed questions at a time.');
    $clean=[];$seen=[];
    foreach($questions as $entry){
        $q=$entry['question_no']??null;if(!is_int($q)||!isset($questionSubjects[$q])||isset($seen[$q]))fail('Questions must be unique and belong to your allotted subject.',403);$seen[$q]=true;
        $ids=$entry['concept_ids']??null;if(!is_array($ids)||!array_is_list($ids)||count($ids)>12||count(array_unique($ids,SORT_REGULAR))!==count($ids))fail('Use up to 12 unique concepts per question.');
        $concepts=[];foreach($ids as $id){$node=byId($syllabus['nodes'],$id);if(!$node||$node['subject_id']!==$questionSubjects[$q])fail('Every concept must belong to this question subject and syllabus.',403);$concepts[]=['id'=>$id,'path'=>$node['path'],'subject'=>$node['subject_name']];}
        $primary=$entry['primary_concept_id']??null;if(($ids&&!in_array($primary,$ids,true))||(!$ids&&$primary!==null))fail('Choose a primary concept from the linked concepts.');
        $difficulty=$entry['difficulty']??'unspecified';$skill=$entry['skill']??'unspecified';$note=$entry['note']??'';
        if(!in_array($difficulty,['unspecified','easy','medium','hard'],true)||!in_array($skill,['unspecified','recall','application','analytical'],true)||!is_string($note)||strlen($note)>4000)fail('Invalid question options or note.');
        $suggestion=$entry['suggestion']??'';
        if(!is_string($suggestion)||strlen($suggestion)>2000)fail('The suggested syllabus entry is too long.');
        $clean[]=['question_no'=>$q,'concept_ids'=>$ids,'primary_concept_id'=>$primary,'difficulty'=>$difficulty,'skill'=>$skill,'note'=>$note,'concepts'=>$concepts];
        if(trim($suggestion)!=='')$clean[array_key_last($clean)]['suggestion']=trim($suggestion);
    }
    $payload+=['submission_id'=>$body['submission_id'],'expected_revision'=>$body['expected_revision'],'questions'=>$clean];
}
session_write_close();
$result=hostedRequest($config,$payload);if(!$result['ok'])fail($result['error'],($result['code']??0)===409?409:400);respond($result);
