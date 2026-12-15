<?php
declare(strict_types=1);
// Private files sit beside public_html, never under the public web root.
function omrConfig():array{
    $path=getenv('GV_TAG_CONFIG')?:dirname(__DIR__).'/omr-private/config.php';
    if(!is_file($path))throw new RuntimeException('Online tagging is not configured yet.');
    $c=require $path;
    if(strlen($c['publish_secret']??'')<32)throw new RuntimeException('Private publishing connection is not configured.');
    $c['storage_dir']=dirname($path).'/storage';return $c;
}
function storeTransaction(array $config,callable $operation):array{
    $dir=$config['storage_dir'];
    if(!is_dir($dir)&&!mkdir($dir,0700,true))throw new RuntimeException('Private storage unavailable.');
    $handle=fopen($dir.'/state.lock','c');
    if(!$handle||!flock($handle,LOCK_EX))throw new RuntimeException('Private storage is busy. Retry shortly.');
    $temp=null;
    try{
        $file=$dir.'/state.json';
        $state=is_file($file)?json_decode(file_get_contents($file),true,512,JSON_THROW_ON_ERROR):['catalog'=>null,'records'=>[],'receipts'=>[],'revision'=>0,'published_at'=>0];
        [$result,$changed]=$operation($state);
        if($changed){
            $encoded=json_encode($state,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
            $temp=tempnam($dir,'write-');$out=fopen($temp,'wb');
            try{if(fwrite($out,$encoded)!==strlen($encoded))throw new RuntimeException('Storage write failed.');fflush($out);if(function_exists('fsync'))fsync($out);}finally{fclose($out);}
            chmod($temp,0600);
            if(is_file($file)&&!copy($file,$dir.'/state.previous.json'))throw new RuntimeException('Storage backup failed.');
            if(!rename($temp,$file))throw new RuntimeException('Storage commit failed.');$temp=null;
        }
        return $result;
    }finally{if($temp&&is_file($temp))unlink($temp);flock($handle,LOCK_UN);fclose($handle);}
}
function hostedRequest(array $config,array $payload):array{
    return storeTransaction($config,function(array &$s)use($payload){
        if(isset($payload['teacher_revision'])&&array_key_exists('teachers',$s)){
            $teacher=publishedTeacher($s,$payload['teacher']['email']);
            if(!$teacher||!$teacher['is_active']||!hash_equals(teacherRevision($teacher),$payload['teacher_revision']))
                return [['ok'=>false,'code'=>401,'error'=>'Teacher access changed. Sign in again.'],false];
        }
        $catalog=$s['catalog'];if(!$catalog)throw new RuntimeException('Push exam and syllabus data from OMR first.');
        if($payload['action']==='catalog')return [['ok'=>true,'catalog'=>$catalog],false];
        if($payload['catalog_version']!==$catalog['version'])return [['ok'=>false,'code'=>409,'error'=>'The syllabus catalog changed. Download edits and reload.'],false];
        $key=$payload['exam']['id'].':'.$payload['syllabus']['id'];
        $record=$s['records'][$key]??['revision'=>0,'questions'=>[]];
        if($payload['action']==='load'){
            $rows=array_values(array_filter($record['questions'],fn($q)=>in_array($q['question_no'],$payload['allowed_questions'],true)));
            return [['ok'=>true,'revision'=>$record['revision'],'questions'=>$rows],false];
        }
        $id=$payload['submission_id'];
        $digest=hash('sha256',json_encode([$key,$payload['teacher']['email'],$payload['questions']],JSON_THROW_ON_ERROR));
        if(isset($s['receipts'][$id])){
            $prior=$s['receipts'][$id];
            if(!hash_equals($prior['digest'],$digest))return [['ok'=>false,'error'=>'Submission ID conflict.'],false];
            return [['ok'=>true,'revision'=>$record['revision'],'receipt'=>$id,'duplicate'=>true],false];
        }
        if($payload['expected_revision']!==$record['revision'])return [['ok'=>false,'code'=>409,'error'=>'Another teacher updated this exam. Download edits, reload and review.'],false];
        $identity=tagExamIdentity(array_column($catalog['exams'],null,'id')[$payload['exam']['id']]??[]);
        foreach($payload['questions'] as $q){unset($q['concepts']);$q['teacher_email']=$payload['teacher']['email'];$q['saved_at']=gmdate('c');$q['exam_identity']=$identity;$record['questions'][(string)$q['question_no']]=$q;}
        $record['revision']=++$s['revision'];$s['records'][$key]=$record;
        $s['receipts'][$id]=['digest'=>$digest,'revision'=>$record['revision'],'saved_at'=>gmdate('c')];
        return [['ok'=>true,'revision'=>$record['revision'],'receipt'=>$id],true];
    });
}

function tagExamIdentity(array $exam):array{
    return ['name'=>$exam['name']??'','exam_date'=>$exam['exam_date']??'','total_questions'=>$exam['total_questions']??0];
}

function tagPullResponse(array $state,?string $requested):array{
    $exams=array_column($state['catalog']['exams']??[],null,'id');
    $records=$state['records']??[];
    $index=[];$item=null;
    foreach($requested===null?$records:array_intersect_key($records,[$requested=>true]) as $key=>$record){
        [$exam]=explode(':',$key,2);
        $identity=tagExamIdentity($exams[$exam]??[]);
        // Include the legacy identity so re-publishing an exam makes older records re-checkable.
        $version=hash('sha256',json_encode([$record,$identity],JSON_THROW_ON_ERROR));
        if($requested===null){$index[$key]=$version;continue;}
        $questions=[];
        foreach($record['questions'] as $row){
            $questions[]=[
                'question_no'=>$row['question_no'],'concept_ids'=>$row['concept_ids'],
                'primary_concept_id'=>$row['primary_concept_id']??null,
                'suggestion'=>$row['suggestion']??'','identity'=>$row['exam_identity']??$identity,
            ];
        }
        $item=['version'=>$version,'questions'=>$questions];
    }
    return $requested===null?['ok'=>true,'index'=>(object)$index]:['ok'=>true,'record'=>$item];
}

// Account snapshots are private and committed atomically alongside the catalog.
function publishedTeacher(array $state,string $email):?array{
    $teacher=$state['teachers'][$email]??null;
    // Older snapshots copied an exam allowlist from the catalog. Ignore that
    // stale copy; the published exams now hold the authoritative allotments.
    if($teacher)unset($teacher['exam_ids']);
    return $teacher;
}
function onlineTeacher(array $config,string $email):?array{
    return storeTransaction($config,function(array &$s)use($config,$email){
        $teacher=array_key_exists('teachers',$s)?publishedTeacher($s,$email):($config['teachers'][$email]??null);
        if(!$teacher||($teacher['is_active']??true)!==true)$teacher=null;
        return [['teacher'=>$teacher],false];
    })['teacher'];
}
function teacherRevision(array $teacher):string{return hash('sha256',json_encode($teacher,JSON_THROW_ON_ERROR));}
function teacherPasswordMatches(string $password,string $stored):bool{
    if(preg_match('/^pbkdf2\$([0-9a-f]{32})\$([0-9a-f]{64})$/D',$stored,$m))
        return hash_equals($m[2],hash_pbkdf2('sha256',$password,$m[1],120000,64,false));
    return password_verify($password,$stored); // Existing configuration until first account sync.
}
