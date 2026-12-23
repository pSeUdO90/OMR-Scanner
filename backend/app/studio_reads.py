"""Bounded Studio reads. A paged shell is never a writable planning document."""
import hashlib
import json
from fastapi import HTTPException
from fastapi.responses import JSONResponse


class ReadContext:
    def __init__(self, db, user):
        from .routers import academic_studio as api
        self.api, self.user = api, user
        self.document, self.source = api.document(db)
        self.source = self.source or {}
        self.revision = self.document.revision if self.document else 0
        header = {k: v for k, v in self.source.items() if k not in ('rows', 'entries', 'omrSyllabi')}
        header.update(rows=[], entries=[])
        self.header = api.scope(db, header, user)
        self.allowed = None if user.role == 'admin' else {
            (section, item['subject'])
            for section, values in self.header['master']['allocations'].items() for item in values
        }
        self.sections = self.header['sharedSections']
        self.subjects = self.header['sharedSubjects']
        self.section_ids = {name: int(id) for id, name in self.sections.items()}
        self.subject_ids = {name: int(id) for id, name in self.subjects.items()}
        self.section_renames = {old: self.sections[id] for id, old in self.source.get('sharedSections', {}).items() if id in self.sections}
        self.subject_renames = {old: self.subjects[id] for id, old in self.source.get('sharedSubjects', {}).items() if id in self.subjects}

    def normalized(self, records):
        for source in records:
            section = self.sections.get(str(source.get('shared_section_id')), self.section_renames.get(source.get('section'), source.get('section')))
            subject = self.subjects.get(str(source.get('shared_subject_id')), self.subject_renames.get(source.get('subject'), source.get('subject')))
            if self.allowed is not None and (section, subject) not in self.allowed:
                continue
            row = dict(source, section=section, subject=subject)
            if section in self.section_ids:
                row['shared_section_id'] = self.section_ids[section]
            if subject in self.subject_ids:
                row['shared_subject_id'] = self.subject_ids[subject]
            yield row

    def rows(self):
        return self.normalized(self.source.get('rows', []))

    def entries(self):
        names = {teacher['name'] for teacher in self.header['teachers']}
        return [entry for entry in self.normalized(self.source.get('entries', []))
                if self.user.role == 'admin' or entry.get('user_id') == self.user.id or entry.get('teacher') in names]

    def topics(self, query):
        try:
            limit, offset = int(query.get('limit', 50)), int(query.get('offset', 0))
        except (TypeError, ValueError):
            raise HTTPException(400, 'Choose a valid topic page.') from None
        if not 1 <= limit <= 100 or offset < 0:
            raise HTTPException(400, 'Topic pages support 1 to 100 rows.')
        search = str(query.get('search', '')).strip()
        status = query.get('status', 'All')
        if len(search) > 240 or status not in ('All', 'Pending', 'Running', 'Completed'):
            raise HTTPException(400, 'Choose a valid topic filter.')
        rows = list(self.rows())
        section_subjects = {}
        for row in rows:
            section_subjects.setdefault(row['section'], set()).add(row['subject'])
        master_sections = [s['className'] + '-' + s['name'] for s in self.header['master']['sections']]
        sections = list(dict.fromkeys([*section_subjects, *master_sections]))
        section = query.get('section') or (sections[0] if sections else '')
        if section not in sections:
            section = sections[0] if sections else ''
        subject = query.get('subject', 'All Subjects')
        matching = [row for row in rows if row['section'] == section
                    and (subject == 'All Subjects' or row['subject'] == subject)
                    and (status == 'All' or row.get('status') == status)
                    and (not search or search.lower() in ' '.join(str(row.get(k, '')) for k in ('chapter', 'topic', 'subtopic', 'subject')).lower())]
        total = len(matching)
        if not total:
            offset = 0
        elif offset >= total:
            offset = (total - 1) // limit * limit
        return {'rows': matching[offset:offset + limit], 'total': total, 'offset': offset, 'limit': limit,
                'section': section, 'subject': subject, 'search': search, 'status': status,
                'sections': sections, 'section_subjects': {key: sorted(value) for key, value in section_subjects.items()},
                'revision': self.revision}

    def shell(self, sections=()):
        # Section stubs preserve the existing sections() selector's ordering.
        # The marker also makes accidental whole-document writes fail on the server.
        return dict(self.header, rows=[{'section': name} for name in sections], entries=[], __partial_workspace=True)

    def overview(self):
        # Dashboard counts chapters, and displays distinct running topic names.
        # One row per chapter/status (plus running topic) preserves both exactly.
        groups = {}
        for row in self.rows():
            topic = row.get('topic', '') if row.get('status') == 'Running' else ''
            key = (row['section'], row['subject'], row.get('chapter',''), row.get('status'), topic)
            groups.setdefault(key, {field: row.get(field, '') for field in ('section','subject','chapter','status')})['topic'] = topic
        return dict(self.shell(), rows=list(groups.values()))


def response(db, user, action, query, csrf):
    from .routers import academic_studio as api
    if action == 'topics':
        return JSONResponse({'ok': True, 'page': ReadContext(db, user).topics(query)})
    if action == 'preview':
        context = ReadContext(db, user)
        visible = dict(context.header, rows=list(context.rows()), entries=context.entries())
        return JSONResponse({'ok': True, 'role': user.role, 'teacher': api.person(db, user),
                             'revision': context.revision, 'preview': api.preview_state(visible)})
    if action == 'state':
        row, state = api.document(db)
        return JSONResponse({'ok': True, 'revision': row.revision if row else 0, 'state': api.scope(db, state, user)})
    view = query.get('workspace_view')
    if view in ('overview', 'syllabus', 'collector'):
        context = ReadContext(db, user)
        page = context.topics(query) if view == 'syllabus' else None
        if view == 'collector':
            catalog, allowed = api.catalog_for(db, user)
        else:
            allowed = set()
            catalog = {'version': 'topics-' + str(context.revision),
                       'subjects': [{'id': item['sourceId'], 'name': item['name']} for item in context.header['master']['subjects']],
                       'classes': context.header['master']['classes'], 'sections': [], 'syllabi': [], 'exams': [], 'teachers': []}
        return JSONResponse({'ok': True, 'role': user.role, 'teacher': api.person(db, user), 'csrf': csrf,
                             'catalog': catalog, 'workspace_mode': view, 'allowed_subject_ids': sorted(x for x in allowed if x),
                             'workspace': {'revision': context.revision, 'partial': True,
                                           'state': context.overview() if view == 'overview' else context.shell(page['sections'] if page else ()), 'page': page}})
    catalog, _ = api.catalog_for(db, user)
    result = {'ok': True, 'role': user.role, 'teacher': api.person(db, user), 'csrf': csrf, 'catalog': catalog}
    if query.get('include_state') == '1':
        row, state = api.document(db)
        visible = api.scope(db, state, user)
        etag = hashlib.sha256(json.dumps(visible, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()
        cached = query.get('state_etag') == etag
        result['workspace'] = {'revision': row.revision if row else 0, 'etag': etag,
                               'not_modified': cached, 'state': None if cached else visible}
    return JSONResponse(result)


def collector_bootstrap(db, user, csrf):
    from .routers import academic_studio as api
    catalog, subjects = api.catalog_for(db, user)
    person = api.person(db, user)
    return JSONResponse({'ok': True, 'role': user.role, 'account_subject_ids': person['subject_ids'],
                         'teacher': dict(person, subject_ids=sorted(x for x in subjects if x)), 'csrf': csrf, 'catalog': catalog})
