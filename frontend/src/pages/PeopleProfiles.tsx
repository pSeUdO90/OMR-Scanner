import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../auth';
import PageTitle from '../components/PageTitle';
import PersonProfile from '../components/PersonProfile';
import ReportResponseBar, { type ReportCounts } from '../components/ReportResponseBar';
import { TaskProgress } from '../components/TaskProgress';
import type { Scorecard } from './StudentScorecard';

const StudentPerformance = lazy(() => import('../components/StudentInsights'));
const root = '/api/people-profiles';
type Entry = { id: number; name: string; roll_no: string; class_name: string; section: string; batch: string };
type FilterOptions = { batches: string[]; classes: string[]; sections: string[] };
type Page = { items: Entry[]; has_more: boolean; filters: FilterOptions };
type Result = ReportCounts & { exam_id: number; name: string; exam_date: string; sheet_id: number; score: number; max_score: number; percentage: number | null };
type Results = { items: Result[]; has_more: boolean; next_offset: number; subject: string | null };
type ScopedScorecard = Pick<Scorecard, 'exam' | 'student' | 'sheet_id' | 'overall' | 'subjects' | 'questions'>;
const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 2 });

export function StudentProfiles() {
  const { user } = useAuth();
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [items, setItems] = useState<Entry[]>([]);
  const [hasMore, setMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [offset, setOffset] = useState(0);
  const [batch, setBatch] = useState('');
  const [grade, setGrade] = useState('');
  const [section, setSection] = useState('');
  const [filters, setFilters] = useState<FilterOptions>({ batches: [], classes: [], sections: [] });
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    const params = new URLSearchParams({ offset: String(offset), q: search, batch, class_name: grade, section });
    api.get<Page>(root + '/students?' + params)
      .then(page => { if (active) { setItems(page.items); setMore(page.has_more); setFilters(page.filters); } })
      .catch(error => { if (active) setError(error.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [user?.id, search, offset, batch, grade, section]);

  function find(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (search !== query.trim() || offset !== 0) {
      setItems([]);
      setMore(false);
      setOffset(0);
      setSearch(query.trim());
    }
  }

  return <>
    <PageTitle icon="students" subtitle={user?.role === 'teacher' ? 'Students in your assigned classes and teaching subject.' : 'Manage student profiles and view academic records.'}
      actions={user?.role === 'admin' ? <Link className="btn secondary" to="/students">Add student</Link> : undefined}>Student profiles</PageTitle>
    <section className="card">
      <div className="row-actions">
        <label>Batch<select value={batch} onChange={event => { setBatch(event.target.value); setGrade(''); setSection(''); setOffset(0); }}><option value="">All batches</option>{filters.batches.map(value => <option key={value}>{value}</option>)}</select></label>
        <label>Class<select value={grade} onChange={event => { setGrade(event.target.value); setSection(''); setOffset(0); }}><option value="">All classes</option>{filters.classes.map(value => <option key={value}>{value}</option>)}</select></label>
        <label>Section<select value={section} onChange={event => { setSection(event.target.value); setOffset(0); }}><option value="">All sections</option>{filters.sections.map(value => <option key={value}>{value}</option>)}</select></label>
        <button type="button" className="secondary" onClick={() => { setBatch(''); setGrade(''); setSection(''); setQuery(''); setSearch(''); setOffset(0); }}>Clear filters</button>
      </div>
      <form className="row-actions" onSubmit={find}><label>Find by name or roll number<input value={query} maxLength={150} onChange={event => setQuery(event.target.value)} /></label><button type="submit">Search</button></form>
      {loading && <TaskProgress label="Loading student profiles" />}
      {error && <p className="error" role="alert">{error}</p>}
      {!error && !loading && !items.length && <p className="muted">No students match this view.</p>}
      {!error && items.length > 0 && <div className="table-scroll"><table><thead><tr><th>Student</th><th>Roll number</th><th>Class and section</th><th>Batch</th></tr></thead><tbody>{items.map(row => <tr key={row.id}><td><Link to={'/student-profiles/' + row.id}>{row.name}</Link></td><td>{row.roll_no}</td><td>{[row.class_name, row.section].filter(Boolean).join(' · ') || '—'}</td><td>{row.batch || '—'}</td></tr>)}</tbody></table></div>}
      <div className="row-actions">
        {offset > 0 && <button type="button" className="secondary" disabled={loading} onClick={() => setOffset(Math.max(0, offset - 40))}>Previous page</button>}
        {hasMore && <button type="button" className="secondary" disabled={loading} onClick={() => setOffset(offset + 40)}>Next page</button>}
      </div>
    </section>
  </>;
}

function SubjectResults({ id }: { id: string }) {
  const [results, setResults] = useState<Results | null>(null);
  const [items, setItems] = useState<Result[]>([]);
  const [offset, setOffset] = useState(0);
  const [reportId, setReportId] = useState<number | null>(null);
  const [report, setReport] = useState<ScopedScorecard | null>(null);
  const [dataError, setDataError] = useState('');
  const [reportError, setReportError] = useState('');
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setDataError('');
    api.get<Results>(root + '/students/' + id + '/results?offset=' + offset).then(page => {
      if (!active) return;
      setResults(page);
      setItems(current => offset ? [...current, ...page.items.filter(row => !current.some(item => item.sheet_id === row.sheet_id))] : page.items);
    }).catch(error => { if (active) setDataError(error.message); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [id, offset]);

  useEffect(() => {
    let active = true;
    setReport(null);
    setReportError('');
    if (reportId !== null) api.get<ScopedScorecard>(root + '/students/' + id + '/reports/' + reportId)
      .then(value => { if (active) setReport(value); })
      .catch(error => { if (active) setReportError(error.message); });
    return () => { active = false; };
  }, [id, reportId]);

  const scores = items.flatMap(row => row.percentage === null ? [] : [row.percentage]);
  return <>
    <section className="card">
      <h3>Published results{results?.subject ? ' · ' + results.subject : ''}</h3>
      {dataError && <p className="error" role="alert">{dataError}</p>}
      {busy && <TaskProgress label="Loading published results" />}
      {!dataError && !busy && !items.length && <p className="muted">No published results match your teaching subject and recorded class assignments.</p>}
      {items.length > 0 && <>
        <h4>Performance summary</h4>
        <dl className="person-analytics">
          <div><dt>Published tests shown</dt><dd>{items.length}</dd></div>
          <div><dt>Latest score</dt><dd>{number(items[0].score)} / {number(items[0].max_score)}</dd></div>
          <div><dt>Highest percentage shown</dt><dd>{scores.length ? number(Math.max(...scores)) + '%' : '—'}</dd></div>
        </dl>
        <div className="table-scroll"><table><thead><tr><th>Exam</th><th>Date</th><th>Score</th><th>Responses</th><th>Report</th></tr></thead><tbody>{items.map(row => <tr key={row.sheet_id}>
          <td>{row.name}</td><td>{row.exam_date}</td><td>{number(row.score)} / {number(row.max_score)}{row.percentage !== null ? ' (' + number(row.percentage) + '%)' : ''}</td>
          <td><ReportResponseBar counts={{ ...row, total: row.right + row.wrong + row.left + row.invalid + (row.partial ?? 0) }} advanced={Boolean(row.partial)} /></td>
          <td><button type="button" className="secondary" onClick={() => setReportId(row.sheet_id)}>View report</button></td>
        </tr>)}</tbody></table></div>
      </>}
      {results?.has_more && <button type="button" className="secondary" disabled={busy} onClick={() => setOffset(results.next_offset)}>Load more results</button>}
    </section>
    {reportId !== null && <section className="card person-print-report">
      <div className="person-result-actions no-print">
        {report && <button type="button" className="secondary" onClick={() => window.print()}>Print / Save PDF</button>}
        <button type="button" className="secondary" onClick={() => setReportId(null)}>Close report</button>
      </div>
      {reportError && <p className="error" role="alert">{reportError}</p>}
      {!report && !reportError && <TaskProgress label="Loading student report" />}
      {report && <>
        <h3>{report.exam.name} · {report.subjects[0]?.subject_name ?? 'Student report'}</h3>
        <p>{report.student.name} · {report.student.roll_no} · {report.exam.exam_date}</p>
        <p>Score {number(report.overall.score)} / {number(report.overall.max_score)}</p>
        <div className="table-scroll"><table><thead><tr><th>Question</th><th>Marked</th><th>Key</th><th>Outcome</th><th>Marks</th><th>Topics</th></tr></thead><tbody>{report.questions.map(question => <tr key={question.question_no}><td>{question.question_no}</td><td>{question.marked ?? '—'}</td><td>{question.correct ?? '—'}</td><td>{question.outcome}</td><td>{number(question.marks)}</td><td>{question.concepts.map(concept => concept.path).join(', ') || '—'}</td></tr>)}</tbody></table></div>
      </>}
    </section>}
  </>;
}

export function StudentProfilePage() {
  const { id } = useParams();
  const { user } = useAuth();
  const administrator = user?.role === 'admin';
  const [analytics, setAnalytics] = useState(false);
  return <>
    <PageTitle icon="students" actions={<Link className="btn secondary" to="/student-profiles">All student profiles</Link>}>Student profile</PageTitle>
    <PersonProfile key={id} path={root + '/students/' + id} photoPath={root + '/students/' + id + '/photo'} studentAssignments={administrator} editableEmail={administrator} />
    {administrator ? <>
      <section className="card row-actions">
        <Link className="btn secondary" to={'/students/' + id}>Open full results and reports</Link>
        {user.permissions?.reports?.includes('view') && <button type="button" className="secondary" aria-expanded={analytics} onClick={() => setAnalytics(!analytics)}>{analytics ? 'Hide analytics' : 'View analytics'}</button>}
      </section>
      {analytics && <Suspense fallback={<TaskProgress label="Loading student analytics" />}><StudentPerformance studentId={Number(id)} key={id} /></Suspense>}
    </> : <SubjectResults key={id} id={id ?? ''} />}
  </>;
}

export function TeacherProfilePage() {
  const { id } = useParams();
  return <>
    <PageTitle icon="users" actions={id ? <Link className="btn secondary" to="/teachers">Teacher directory</Link> : undefined}>{id ? 'Teacher profile' : 'My teacher profile'}</PageTitle>
    <PersonProfile key={id ?? 'me'} path={root + (id ? '/teachers/' + id : '/me/teacher')} photoPath={root + '/teachers/' + (id ?? 'me') + '/photo'} editableEmail={Boolean(id)} />
  </>;
}
