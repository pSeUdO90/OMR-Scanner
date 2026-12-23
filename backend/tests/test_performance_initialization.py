"""The optional initial report reuses the same performance calculation."""
from app.routers import performance
from app import report_evidence

def test_initial_report_reuses_performance_once(monkeypatch):
    document={'history':[],'topics':[],'analytics':{}}
    calls=[]
    def build(*args):
        calls.append(args)
        return document
    def report(db,student_id,source,context):
        assert source is document
        assert student_id==7 and context['cohort']=='same_exam'
        return {'fingerprint':'synthetic'}
    monkeypatch.setattr(performance,'build_performance',build)
    monkeypatch.setattr(report_evidence,'build_report',report)
    result=performance.performance(7,include_report=True,db=object())
    assert len(calls)==1
    assert result['report']=={'fingerprint':'synthetic'}
    assert document=={'history':[],'topics':[],'analytics':{}}

def test_legacy_performance_response_is_unchanged(monkeypatch):
    document={'history':[]}
    monkeypatch.setattr(performance,'build_performance',lambda *args:document)
    monkeypatch.setattr(report_evidence,'build_report',lambda *args:(_ for _ in ()).throw(AssertionError('Unexpected report calculation')))
    assert performance.performance(7,db=object()) is document
