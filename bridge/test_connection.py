import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
PHP = Path(os.environ.get("OMR_TEST_PHP") or shutil.which("php") or "C:/xampp/php/php.exe")

def _source():
    s=(ROOT / "bridge" / "academic-rpc.php").read_text()
    s=s[s.index("function db():mysqli"):s.index("function q(",s.index("function db():mysqli"))].strip()
    return s.replace("function db():mysqli","function db()").replace("new mysqli(","new FakeMysqli(").replace("mysqli_sql_exception","FakeMysqliException")

def _case(host, failures):
    php = '''<?php
class FakeMysqliException extends Exception {}
class FakeMysqli {
 public static array $hosts=[]; public static array $failures=[];
 public function __construct($host,$user,$password,$name,$port){ self::$hosts[]=$host; if(self::$failures){$code=array_shift(self::$failures); throw new FakeMysqliException("failed",$code);} }
 public function set_charset($charset){return true;}
}
'''
    php += "$c = ['db'=>['host'=>" + json.dumps(host) + ",'user'=>'u','password'=>'p','name'=>'n','port'=>3306]];\n"
    php += "FakeMysqli::$failures = " + json.dumps(failures) + ";\n"
    php += _source() + "\n"
    php += "try { db(); echo json_encode(['ok'=>true,'hosts'=>FakeMysqli::$hosts]); } catch(Throwable $e) { echo json_encode(['ok'=>false,'code'=>$e->getCode(),'hosts'=>FakeMysqli::$hosts]); }\n"
    with tempfile.TemporaryDirectory(prefix="omr-bridge-connection-") as d:
        f=Path(d)/"case.php"; f.write_text(php)
        p=subprocess.run([str(PHP),"-n",str(f)],capture_output=True,text=True,check=True)
    return json.loads(p.stdout)

@pytest.mark.skipif(not PHP.exists(),reason="PHP runtime missing")
def test_localhost_maps_to_tcp_loopback():
    assert _case("localhost",[]) == {"ok":True,"hosts":["127.0.0.1"]}

@pytest.mark.skipif(not PHP.exists(),reason="PHP runtime missing")
def test_retry_then_success():
    assert _case("localhost",[2002,1040]) == {"ok":True,"hosts":["127.0.0.1"]*3}

@pytest.mark.skipif(not PHP.exists(),reason="PHP runtime missing")
def test_retry_stops_at_four_attempts():
    r=_case("db.internal",[2002,2002,1040,2002,2002]); assert r["ok"] is False and r["code"]==2002 and r["hosts"]==["db.internal"]*4

@pytest.mark.skipif(not PHP.exists(),reason="PHP runtime missing")
def test_nonretryable_error_is_not_repeated():
    r=_case("db.internal",[1045,2002]); assert r["ok"] is False and r["code"]==1045 and r["hosts"]==["db.internal"]
