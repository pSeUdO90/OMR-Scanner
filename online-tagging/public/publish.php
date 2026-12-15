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

    if(($payload['action']??'')!=='publish_catalog'||($catalog['schema']??'')!=='gv-omr-online-catalog-v1')throw new RuntimeException('Invalid catalog.');
    foreach(['subjects','exams','syllabi'] as $field)if(!is_array($catalog[$field]??null)||!array_is_list($catalog[$field]))throw new RuntimeException('Invalid catalog lists.');
    // Reject unrelated fields: this endpoint stores curriculum metadata only.
    if(array_diff(array_keys($catalog),['schema','subjects','exams','syllabi']))throw new RuntimeException('Unexpected catalog fields.');
    foreach($catalog['exams'] as $exam)if(!is_int($exam['id']??null)||!is_int($exam['total_questions']??null)||!is_array($exam['subject_maps']??null))throw new RuntimeException('Invalid exam.');
    $version=hash('sha256',json_encode($catalog,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR));$catalog['version']=$version;
    $result=storeTransaction($config,function(array &$s)use($catalog,$timestamp,$version){
        if($timestamp<$s['published_at'])return [['ok'=>false,'error'=>'A newer catalog has already been published.'],false];
        $changed=($s['catalog']['version']??null)!==$version||$timestamp>$s['published_at'];
        $s['catalog']=$catalog;$s['published_at']=$timestamp;
        return [['ok'=>true,'version'=>$version,'exams'=>count($catalog['exams']),'syllabi'=>count($catalog['syllabi']),'concepts'=>array_sum(array_map(fn($c)=>count($c['nodes']),$catalog['syllabi']))],$changed];
    });publishReply($result,$result['ok']?200:409);
}catch(Throwable $error){error_log('OMR publish failure: '.get_class($error));publishReply(['ok'=>false,'error'=>'Hostinger could not save the catalog. Check private configuration and storage permissions.'],503);}
