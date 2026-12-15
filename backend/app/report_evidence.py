"""Transparent report observations. Marks-only imports are never question evidence."""
import hashlib
import json
from collections import defaultdict
from .historical_marks import canonical
from .report_models import HistoricalTest, ReportReview
from .syllabus_models import ExamSyllabus


def evidence_label(answers, tests):
    if not answers:
        return 'No direct answers'
    return 'Repeated evidence' if answers >= 10 and tests >= 3 else 'Limited evidence'


def build_report(db, student_id, performance, context):
    topics = performance['topics']
    history = performance['history']
    analytics = performance['analytics']
    rows = db.query(HistoricalTest).filter_by(student_id=student_id).all()
    imported = []
    for row in rows:
        item = json.loads(row.data_json)
        if context.get('curriculum_id'):
            continue  # Free-text historical syllabi cannot establish curriculum membership.
        if context.get('exam_type') and item['exam_type'] != context['exam_type']:
            continue
        if context.get('from_date') and item['exam_date'] < str(context['from_date']):
            continue
        if context.get('to_date') and item['exam_date'] > str(context['to_date']):
            continue
        imported.append({**item, 'id': row.id, 'percentage': round(100 * item['score'] / item['max_score'], 2)})
    imported.sort(key=lambda h: (h['exam_date'], h['external_id']), reverse=True)
    items = []

    def add(identifier, category, text, evidence, confidence, node_id=None):
        items.append({'id': identifier, 'category': category, 'text': text, 'evidence': evidence,
                      'confidence': confidence, 'node_id': node_id})

    # Prefer the deepest tested concept so the same responses do not appear twice.
    ancestors = {a for t in topics if t['direct']['total'] for a in t['ancestors']}
    eligible = [t for t in topics if t['id'] not in ancestors and not t['effective_archived'] and t['teaching_status'] != 'not_taught']
    for t in eligible:
        valid = t['direct']['right'] + t['direct']['wrong'] + t['direct'].get('partial', 0)
        evidence = f"{valid} valid direct answers across {t['direct_tests']} tests; {t['valid_accuracy']}% fully correct. Linked answers excluded."
        if t.get('accuracy_interval'):
            low, high = t['accuracy_interval']
            evidence += f' Observed-accuracy interval: {low}–{high}% (95% Wilson interval; not a mastery estimate).'
        confidence = evidence_label(valid, t['direct_tests'])
        if valid >= 10 and t['direct_tests'] >= 3:
            if t['valid_accuracy'] >= 80:
                add(f"strength-{t['id']}", 'strengths', f"High observed direct accuracy in {t['path']}.", evidence, confidence, t['id'])
            elif t['valid_accuracy'] < 60 and t['wrong_tests'] >= 2:
                add(f"practice-{t['id']}", 'practice', f"Repeated practice need in {t['path']}.", evidence, confidence, t['id'])
        if t['teaching_status'] in ('taught', 'revised') and not t['direct']['total']:
            add(f"untested-{t['id']}", 'opportunities', f"Check learning in {t['path']} after teaching.", 'Teaching recorded; no direct assessment evidence. This is not a weakness.', 'Coverage gap', t['id'])
        elif t['retest_due']:
            add(f"retest-{t['id']}", 'opportunities', f"Plan a short retest for {t['path']}.", f"Last assessed {t['last_tested']}; 30+ days ago. Revision effects are not yet established.", 'Retest due', t['id'])
    if analytics['unmapped_questions']:
        add('mapping', 'watchouts', 'Complete mapping before drawing detailed topic conclusions.',
            f"{analytics['unmapped_questions']} learning questions have no concept mapping.", 'Coverage gap')
    if performance['duplicate_attempts']:
        add('duplicates', 'watchouts', 'Review duplicate scans before relying on combined results.',
            f"{len(performance['duplicate_attempts'])} exams have duplicate-attempt records; unresolved results are excluded.", 'Review needed')
    invalid = performance['overall']['invalid']
    if invalid:
        add('invalid', 'watchouts', 'Review invalid responses against the original sheets.',
            f'{invalid} invalid responses. The scan alone does not establish carelessness, guessing or time pressure.', 'Observed responses')
    items = [item for category in ['strengths', 'practice', 'opportunities', 'watchouts']
             for item in sorted([i for i in items if i['category'] == category], key=lambda i: i['id'])[:3]]
    story = []
    trend = analytics['trends'][0] if analytics['trends'] else None
    if trend and trend['change_points'] is not None:
        delta = trend['change_points']
        story.append(f"Recent comparable-test percentage {'rose' if delta >= 0 else 'fell'} by {abs(delta):.2f} points (three tests versus the previous three). Difficulty is not equated.")
    else:
        story.append('Six comparable tests are needed for a three-versus-three progress comparison. No improvement or decline is inferred yet.')
    valid = performance['overall']['right'] + performance['overall']['wrong'] + performance['overall'].get('partial', 0)
    coverage = {'valid_answers': valid, 'accepted_tests': len(history), 'mapped_percentage': analytics['mapping_percentage'],
                'confidence': evidence_label(valid, len(history)), 'excluded_grace': performance['excluded_grace_questions'],
                'historical_tests': len(imported), 'imported_question_evidence': False}
    timeline = [{'id': f"omr-{h['exam_id']}", 'name': h['exam_name'], 'exam_date': h['exam_date'], 'score': h['score'],
                 'max_score': h['max_score'], 'percentage': h['percentage'], 'source': 'OMR', 'syllabus': '',
                 'exam_type': h['exam_type']} for h in history]
    timeline += [{'id': f"past-{h['id']}", 'source': 'Imported marks', **{k: h[k] for k in ['name', 'exam_date', 'score', 'max_score', 'percentage', 'syllabus', 'exam_type']}} for h in imported]
    timeline.sort(key=lambda h: (h['exam_date'], h['id']), reverse=True)
    groups = defaultdict(list)
    for h in imported:
        if h['comparison_group']:
            groups[(h['comparison_group'], h['exam_type'], h['max_score'], h['syllabus'])].append(h)
    historical_trends = []
    for key, tests in groups.items():
        delta = round(sum(t['percentage'] for t in tests[:3]) / 3 - sum(t['percentage'] for t in tests[3:6]) / 3, 2) if len(tests) >= 6 else None
        historical_trends.append({'group': key[0], 'exam_type': key[1], 'max_score': key[2], 'syllabus': key[3], 'tests': len(tests), 'change_points': delta, 'history': tests[:12]})
    baseline = {'results': {t['id']: [t['score'], t['max_score']] for t in timeline},
                'completed_tasks': sorted(t['id'] for t in performance['actions'] if t['status'] == 'completed')}
    mapping_revisions = sorted(db.query(ExamSyllabus.exam_id, ExamSyllabus.revision).filter(ExamSyllabus.exam_id.in_([h['exam_id'] for h in history])).all()) if history else []
    fingerprint = hashlib.sha256(canonical({'baseline': baseline, 'items': items, 'coverage': coverage, 'story': story, 'topic_evidence': [(t['id'],t['direct'],t['linked'],t['teaching_status']) for t in topics], 'history_evidence': [(h['exam_id'],h['learning'],h.get('curriculum_id')) for h in history], 'mapping_revisions': [list(v) for v in mapping_revisions]}).encode()).hexdigest()
    context_key = hashlib.sha256(canonical({k: str(v) if v is not None else None for k, v in context.items()}).encode()).hexdigest()
    review = db.query(ReportReview).filter_by(student_id=student_id, context_key=context_key).one_or_none()
    review_out = None
    since = None
    if review:
        previous = json.loads(review.baseline_json)
        since = {'new_tests': len(set(baseline['results']) - set(previous.get('results', {}))),
                 'changed_tests': sum(previous.get('results', {}).get(k) != v for k, v in baseline['results'].items() if k in previous.get('results', {})),
                 'completed_tasks': len(set(baseline['completed_tasks']) - set(previous.get('completed_tasks', [])))}
        review_out = {'fingerprint': review.fingerprint, 'current': review.fingerprint == fingerprint,
                      'items': json.loads(review.items_json), 'teacher_summary': review.teacher_summary,
                      'reviewed_by': review.reviewed_by, 'reviewed_at': review.reviewed_at.isoformat()}
    return {'student_id': student_id, 'identity': analytics['identity'], 'coverage': coverage, 'story': story,
            'items': items, 'timeline': timeline, 'historical_tests': imported, 'historical_trends': historical_trends, 'review': review_out,
            'since_review': since, 'fingerprint': fingerprint, 'context_key': context_key, 'baseline': baseline,
            'next_actions': analytics['revision_priorities'][:3], 'explanation': 'SWOT observations use transparent rules, not a diagnosis or prediction. Imported marks describe test performance only; they do not establish question accuracy or topic mastery. Peer ranks remain based on accepted OMR results in the same paper.'}
