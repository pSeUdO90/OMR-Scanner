<?php
declare(strict_types=1);
require __DIR__.'/common.php';
header('Cache-Control: no-store');header('X-Content-Type-Options: nosniff');
ini_set('display_errors','0');
function respond(array $data,int $status=200):never {out($data,$status);}
function fail(string $text,int $status=400):never {stop($text,$status);}
set_exception_handler(function(Throwable $e){error_log('Online collector: '.get_class($e));stop('Collector unavailable. Retry or contact the administrator.',503);});
$test=getenv('GV_ONLINE_LOCAL_TEST')==='1';if(!$test&&($_SERVER['HTTPS']??'off')==='off')stop('HTTPS required.');
start_portal_session($test);
$u=current_user();if($u['role']==='operator')stop('Operators cannot access question mapping.',403);
$action=$_GET['action']??'';if(!in_array($action,['bootstrap','load','save'],true))stop('Unknown collector action.',404);
if(($action==='bootstrap'&&$_SERVER['REQUEST_METHOD']!=='GET')||($action!=='bootstrap'&&$_SERVER['REQUEST_METHOD']!=='POST'))stop('Method not allowed.',405);
if($_SERVER['REQUEST_METHOD']==='POST'&&(!hash_equals($_SESSION['csrf'],$_SERVER['HTTP_X_CSRF_TOKEN']??'')||($_SERVER['HTTP_ORIGIN']??'')!==cfg()['origin']))stop('Reload and sign in again.',403);
$body=$_SERVER['REQUEST_METHOD']==='POST'?body(524288):[];
require __DIR__.'/collector-storage.php';$config=[];
$email=strtolower($u['username']);$teacher=['id'=>(int)$u['id'],'name'=>$u['name'],'subject_ids'=>$u['subject_ids']];
$catalogResponse=hostedRequest($config,['action'=>'catalog']);$catalog=$catalogResponse['catalog'];
$allowedSubjects=$u['role']==='admin'?array_column($catalog['subjects'],'id'):array_map('intval',$teacher['subject_ids']);$allowedExams=isset($teacher['id'])?array_column($catalog['exams'],'id'):(($teacher['exam_ids']??[])?:array_column($catalog['exams'],'id'));
$catalog['exams']=array_values(array_filter($catalog['exams'],function($e)use($allowedExams,$allowedSubjects,$email){return ($GLOBALS['u']['role']==='admin'||in_array($email,$e['assigned_teacher_emails']??[],true)||in_array(strtolower($GLOBALS['u']['email']??''),$e['assigned_teacher_emails']??[],true))&&in_array($e['id'],$allowedExams,true)&&count(array_filter($e['subject_maps'],fn($m)=>in_array($m['subject_id'],$allowedSubjects,true)));}));
foreach($catalog['syllabi'] as &$c)$c['nodes']=array_values(array_filter($c['nodes'],fn($n)=>in_array($n['subject_id'],$allowedSubjects,true)));unset($c);
if($action==='bootstrap')respond(['ok'=>true,'csrf'=>$_SESSION['csrf'],'role'=>$u['role'],'account_subject_ids'=>$u['subject_ids'],'teacher'=>array_replace(public_user($u),['subject_ids'=>$allowedSubjects]),'catalog'=>$catalog]);
function byId(array $rows,mixed $id):?array{if(!is_int($id))return null;foreach($rows as $row)if($row['id']===$id)return $row;return null;}
$exam=byId($catalog['exams'],$body['exam_id']??null);$syllabus=byId($catalog['syllabi'],$body['syllabus_id']??null);
if(!$exam||!$syllabus)fail('Choose an allotted exam and an active syllabus.',403);
// An exported exam's assigned syllabus is authoritative; unassigned exams can select one.
if(!empty($exam['syllabus_id'])&&$exam['syllabus_id']!==$syllabus['id'])fail('This exam uses a different syllabus. Choose its assigned syllabus.');
$questionSubjects=[];foreach($exam['subject_maps'] as $map){if(in_array($map['subject_id'],$allowedSubjects,true))for($q=$map['start_q'];$q<=$map['end_q'];$q++)$questionSubjects[$q]=$map['subject_id'];}
$payload=['action'=>$action,'exam'=>['id'=>$exam['id'],'name'=>$exam['name'],'total_questions'=>$exam['total_questions']],'syllabus'=>['id'=>$syllabus['id'],'name'=>$syllabus['name'],'version'=>$syllabus['version']],'teacher'=>['email'=>$email,'name'=>$teacher['name']],'allowed_questions'=>array_keys($questionSubjects),'catalog_version'=>$catalog['version']];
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
