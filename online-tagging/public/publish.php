<?php
declare(strict_types=1);
require __DIR__.'/storage.php';
header('Content-Type: application/json; charset=utf-8');header('Cache-Control: no-store');
function publishReply(array $data,int $status=200):never{http_response_code($status);echo json_encode($data,JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);exit;}
try{
    if($_SERVER['REQUEST_METHOD']!=='POST')publishReply(['ok'=>false,'error'=>'POST required.'],405);
    if(empty($_SERVER['HTTPS'])&&getenv('GV_TAG_LOCAL_TEST')!=='1')publishReply(['ok'=>false,'error'=>'HTTPS required.'],400);
    $config=omrConfig();$raw=file_get_contents('php://input',false,null,0,15000001);
    if(strlen($raw)>15000000)publishReply(['ok'=>false,'error'=>'Payload too large.'],413);
    $envelope=json_decode($raw,true,32,JSON_THROW_ON_ERROR);$timestamp=$envelope['timestamp']??null;$encoded=$envelope['payload']??null;$signature=$envelope['signature']??null;
    if(!is_int($timestamp)||abs(time()-$timestamp)>300||!is_string($encoded)||!is_string($signature)||!hash_equals(hash_hmac('sha256',$timestamp.'.'.$encoded,$config['publish_secret']),$signature))publishReply(['ok'=>false,'error'=>'Unauthorised request.'],401);
    $decoded=base64_decode($encoded,true);if($decoded===false)throw new RuntimeException('Invalid payload.');
    $payload=json_decode($decoded,true,512,JSON_THROW_ON_ERROR);$catalog=$payload['catalog']??null;
    if(($payload['action']??'')==='tagging_status'){
        $result=storeTransaction($config,function(array &$s){$status=[];foreach($s['records'] as $key=>$record)$status[$key]=array_values(array_map(fn($q)=>$q['question_no'],array_filter($record['questions'],fn($q)=>!empty($q['concept_ids']))));return [['ok'=>true,'status'=>(object)$status],false];});publishReply($result);
    }
    if(in_array($payload['action']??'', ['tag_revision_index','pull_tag_record'],true)){
        $key=null;
        if($payload['action']==='pull_tag_record'){
            $exam=$payload['exam_id']??null;$syllabus=$payload['syllabus_id']??null;
            if(!is_int($exam)||$exam<1||!is_int($syllabus)||$syllabus<1)publishReply(['ok'=>false,'error'=>'Invalid exam or syllabus.'],400);
            $key=$exam.':'.$syllabus;
        }
        publishReply(storeTransaction($config,fn(array &$s)=>[tagPullResponse($s,$key),false]));
    }

    $sync=$payload['teacher_sync']??null;
    $action=$payload['action']??'';
    if($action==='publish_catalog'){
        // Older desktop clients may still publish the two metadata lists together.
        $components=$sync===null?['exams','syllabus']:['exams','syllabus','teachers'];
    }elseif($action==='publish_components'){
        $components=$payload['components']??null;
    }else{
        publishReply(['ok'=>false,'error'=>'Unknown sync operation.'],400);
    }
    if(!is_array($components)||!array_is_list($components)||!$components||
       count(array_filter($components,fn($c)=>in_array($c,['exams','syllabus','teachers'],true)))!==count($components)||
       count(array_unique($components))!==count($components))
        publishReply(['ok'=>false,'error'=>'Select one or more distinct sync components.'],400);
    $updateExams=in_array('exams',$components,true);
    $updateSyllabus=in_array('syllabus',$components,true);
    $updateTeachers=in_array('teachers',$components,true);

    if($updateExams||$updateSyllabus){
        $fields=['subjects'];
        if($updateExams)$fields[]='exams';
        if($updateSyllabus)$fields[]='syllabi';
        if(!is_array($catalog)||($catalog['schema']??'')!=='gv-omr-online-catalog-v1'||
           array_diff(array_keys($catalog),['schema',...$fields]))
            publishReply(['ok'=>false,'error'=>'Unexpected catalog fields for this selection.'],400);
        foreach($fields as $field)if(!is_array($catalog[$field]??null)||!array_is_list($catalog[$field]))
            publishReply(['ok'=>false,'error'=>'Invalid catalog lists.'],400);
        foreach($catalog['exams']??[] as $exam)if(!is_int($exam['id']??null)||!is_int($exam['total_questions']??null)||!is_array($exam['subject_maps']??null))
            publishReply(['ok'=>false,'error'=>'Invalid exam.'],400);
    }elseif($catalog!==null){
        publishReply(['ok'=>false,'error'=>'Do not send exam or syllabus data in a Teachers-only sync.'],400);
    }
    $teachers=null;
    if($updateTeachers){
        if(!is_array($sync)||($sync['schema']??'')!=='gv-omr-teachers-v1'||!is_array($sync['accounts']??null)||!array_is_list($sync['accounts']))
            publishReply(['ok'=>false,'error'=>'Invalid teacher account list.'],400);
        $teachers=[];
        foreach($sync['accounts'] as $t){
            if(!is_array($t)||array_diff(array_keys($t),['id','name','email','password_hash','is_active','subject_ids','exam_ids'])||
               !is_int($t['id']??null)||!is_string($t['name']??null)||strlen($t['name'])>640||
               !is_string($t['email']??null)||!filter_var($t['email'],FILTER_VALIDATE_EMAIL)||$t['email']!==strtolower(trim($t['email']))||
               !is_string($t['password_hash']??null)||!preg_match('/^pbkdf2\$[0-9a-f]{32}\$[0-9a-f]{64}$/D',$t['password_hash'])||
               !is_bool($t['is_active']??null)||!is_array($t['subject_ids']??null)||!array_is_list($t['subject_ids']))
                publishReply(['ok'=>false,'error'=>'Invalid teacher account.'],400);
            foreach($t['subject_ids'] as $id)if(!is_int($id)||$id<1)
                publishReply(['ok'=>false,'error'=>'Invalid teacher subject.'],400);
            if(isset($teachers[$t['email']]))publishReply(['ok'=>false,'error'=>'Duplicate teacher email.'],400);
            unset($t['exam_ids']); // Current exam allotments are owned by the Exams component.
            $teachers[$t['email']]=$t;
        }
    }elseif($sync!==null){
        publishReply(['ok'=>false,'error'=>'Do not send teacher accounts unless Teachers is selected.'],400);
    }

    $dryRun=($payload['dry_run']??false)===true;
    $result=storeTransaction($config,function(array &$s)use($catalog,$timestamp,$teachers,$components,$updateExams,$updateSyllabus,$dryRun){
        if($timestamp<$s['published_at'])return [['ok'=>false,'error'=>'A newer catalog has already been published.'],false];
        $existing=$s['catalog'];
        $merged=$existing??['schema'=>'gv-omr-online-catalog-v1','subjects'=>[],'syllabi'=>[],'exams'=>[]];
        unset($merged['version']);
        if($updateExams&&$updateSyllabus)$merged['subjects']=$catalog['subjects'];
        elseif($updateExams||$updateSyllabus){
            // Subjects are a shared lookup. Retain subjects used by unselected catalog rows.
            $subjects=array_column($merged['subjects'],null,'id');
            foreach($catalog['subjects'] as $subject)$subjects[$subject['id']]=$subject;
            ksort($subjects,SORT_NUMERIC);$merged['subjects']=array_values($subjects);
        }
        if($updateExams)$merged['exams']=$catalog['exams'];
        if($updateSyllabus)$merged['syllabi']=$catalog['syllabi'];
        if($updateExams!==$updateSyllabus){
            $syllabusIds=array_column($merged['syllabi'],'id');
            foreach($merged['exams'] as $exam)if(isset($exam['syllabus_id'])&&!in_array($exam['syllabus_id'],$syllabusIds,true))
                return [['ok'=>false,'code'=>$updateExams?'syllabus_required':'exams_required','error'=>'Sync Exams and Syllabus together to preserve their links.'],false];
        }
        $version=$updateExams||$updateSyllabus||!$existing
            ?hash('sha256',json_encode($merged,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR))
            :$existing['version'];
        $changed=($s['catalog']['version']??null)!==$version||$timestamp>$s['published_at'];
        if($teachers!==null){$changed=$changed||($s['teachers']??null)!==$teachers;$s['teachers']=$teachers;}
        $merged['version']=$version;
        $s['catalog']=$merged;$s['published_at']=$timestamp;
        $summary=['ok'=>true,'version'=>$version,'components'=>$components];
        if($updateExams)$summary['exams']=count($merged['exams']);
        if($updateSyllabus){
            $summary['syllabi']=count($merged['syllabi']);
            $summary['concepts']=array_sum(array_map(fn($c)=>count($c['nodes']),$merged['syllabi']));
        }
        if($teachers!==null){$summary['teacher_sync']='gv-omr-teachers-v1';$summary['teachers']=count($teachers);}
        if($dryRun){$summary['dry_run']=true;return [$summary,false];}
        return [$summary,$changed];
    });publishReply($result,$result['ok']?200:409);
}catch(Throwable $error){error_log('OMR publish failure: '.get_class($error));publishReply(['ok'=>false,'error'=>'Hostinger could not save the catalog. Check private configuration and storage permissions.'],503);}
