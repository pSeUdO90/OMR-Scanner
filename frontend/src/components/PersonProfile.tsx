import { useEffect, useState, type FormEvent } from 'react';
import { api, type StudentOptions, type Subject } from '../api';
import { useAuth } from '../auth';
import { localDateISO } from '../dates';
import { TaskProgress, UploadBar, useUpload } from './TaskProgress';
import './personProfile.css';

export type Person = {
  id: number;
  name: string;
  roll_no?: string;
  dob?: string | null;
  email?: string;
  contact_email?: string;
  phone?: string;
  batch?: string;
  class_name?: string;
  section?: string;
  avatar: string;
  has_photo: boolean;
  editable: boolean;
  can_edit_email?: boolean;
  subjects: { id: number; name: string }[];
};

const avatars = [
  { key: 'initials', label: 'Default' }, { key: 'blue', label: 'Blue' }, { key: 'green', label: 'Green' },
  { key: 'violet', label: 'Violet' }, { key: 'orange', label: 'Orange' },
];
const profileFields = (person: Person) => ({
  name: person.name, dob: person.dob ?? '', email: person.email ?? '', phone: person.phone ?? '', contact_email: person.contact_email ?? '',
  batch: person.batch ?? '', class_name: person.class_name ?? '', section: person.section ?? '',
  subject_ids: person.subjects.map(subject => subject.id), avatar: person.avatar,
});

export function PersonSummary({ person, photoPath, revision = 0 }: { person: Person; photoPath: string; revision?: number }) {
  const [failedPhoto, setFailedPhoto] = useState('');
  const photo = photoPath + '?revision=' + revision;
  const initials = person.name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase();
  const avatar = avatars.some(option => option.key === person.avatar) ? person.avatar : 'initials';
  const fields = [
    ['Roll number', person.roll_no], ['Date of birth', person.dob], ['Contact email', person.contact_email],
    ['Login or recovery email', person.email], ['Phone number', person.phone],
    ['Batch', person.batch], ['Class', person.class_name], ['Section', person.section],
    ['Subjects', person.subjects.map(subject => subject.name).join(', ')],
  ].filter(([, value]) => Boolean(value));
  return <div className="person-summary">
    {person.has_photo && failedPhoto !== photo
      ? <img className="person-avatar" src={photo} alt={person.name} referrerPolicy="no-referrer" onError={() => setFailedPhoto(photo)} />
      : <span className="person-avatar" data-avatar={avatar} aria-hidden="true">{initials}</span>}
    <div><h3>{person.name}</h3><dl>{fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl></div>
  </div>;
}

export default function PersonProfile({ path, photoPath, studentAssignments = false, editableEmail = false }: {
  path: string;
  photoPath: string;
  studentAssignments?: boolean;
  editableEmail?: boolean;
}) {
  const { user, refresh } = useAuth();
  const [person, setPerson] = useState<Person | null>(null);
  const [draft, setDraft] = useState<ReturnType<typeof profileFields> | null>(null);
  const [options, setOptions] = useState<StudentOptions | null>(null);
  const [subjectOptions, setSubjectOptions] = useState<Subject[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [revision, bumpRevision] = useState(0);
  const upload = useUpload();

  useEffect(() => {
    let active = true;
    setPerson(null);
    setDraft(null);
    setError('');
    api.get<Person>(path).then(record => { if (active) setPerson(record); })
      .catch(error => { if (active) setError(error.message); });
    return () => { active = false; };
  }, [path, user?.id]);

  function openEditor() {
    if (!person) return;
    setError('');
    setDraft(profileFields(person));
    if (studentAssignments && !options) {
      setBusy('Loading class and subject choices');
      Promise.all([api.get<StudentOptions>('/api/students/options'), api.get<Subject[]>('/api/subjects')])
        .then(([classes, subjects]) => { setOptions(classes); setSubjectOptions(subjects); })
        .catch(error => setError(error.message))
        .finally(() => setBusy(''));
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft || busy) return;
    setBusy('Saving profile');
    setError('');
    try {
      const { name, dob, phone, avatar, email, contact_email, batch, class_name, section, subject_ids } = draft;
      const saved = await api.put<Person>(path, {
        name, dob: dob || null, phone, avatar, contact_email, ...(editableEmail ? { email } : {}),
        ...(studentAssignments ? { batch, class_name, section, subject_ids } : {}),
      });
      setPerson(saved);
      setDraft(null);
      if (path.includes('/me/')) await refresh();
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not save the profile');
    } finally { setBusy(''); }
  }

  async function changePhoto(file?: File) {
    if (!person?.editable || busy) return;
    setError('');
    if (file && file.size >= 200_000) { setError('Choose a photo smaller than 200 KB.'); return; }
    setBusy(file ? 'Uploading photo' : 'Removing photo');
    try {
      if (file) {
        const body = new FormData();
        body.append('file', file);
        await upload.send(photoPath, body, 'PUT');
      } else await api.del(photoPath);
      setPerson(current => current && { ...current, has_photo: Boolean(file) });
      bumpRevision(current => current + 1);
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not update the photo');
    } finally { setBusy(''); }
  }

  if (!person) return error ? <p className="error" role="alert">{error}</p> : <TaskProgress label="Loading profile" />;
  const sections = draft?.class_name ? options?.by_class?.[draft.class_name]?.sections ?? [] : [];
  return <section className="card person-card">
    <PersonSummary person={person} photoPath={photoPath} revision={revision} />
    {error && <p className="error" role="alert">{error}</p>}
    {busy && !upload.progress && <TaskProgress label={busy} />}
    <UploadBar progress={upload.progress} label="Uploading profile photo" processing="Checking profile photo" />
    {person.editable && !editableEmail && <p className="muted">Contact an administrator to change your login or recovery email.</p>}
    {person.editable && !draft && <div className="row-actions"><button type="button" className="secondary" disabled={Boolean(busy)} onClick={openEditor}>Edit profile</button></div>}
    {draft && <form className="form-stack person-form" onSubmit={save}>
      <div className="person-fields">
        <label>Full name<input value={draft.name} maxLength={path.includes('teacher') ? 160 : 200} required disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, name: event.target.value })} /></label>
        <label>Date of birth<input type="date" min="1900-01-01" max={localDateISO()} value={draft.dob} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, dob: event.target.value })} /></label>
        <label>Contact email<input type="email" maxLength={254} value={draft.contact_email} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, contact_email: event.target.value })} /></label>
        {editableEmail && <label>Login or recovery email<input type="email" maxLength={person.can_edit_email ? 80 : 254} value={draft.email} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, email: event.target.value })} /></label>}
        <label>Phone number<input type="tel" value={draft.phone} maxLength={40} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, phone: event.target.value })} /></label>
        <label>Avatar colour<select value={draft.avatar} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, avatar: event.target.value })}>{avatars.map(option => <option key={option.key} value={option.key}>{option.label}</option>)}</select></label>
        {studentAssignments && <>
          <label>Batch<input value={draft.batch} maxLength={40} list="profile-batches" disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, batch: event.target.value })} /></label>
          <datalist id="profile-batches">{options?.batches.map(batch => <option key={batch} value={batch} />)}</datalist>
          <label>Class<select value={draft.class_name} disabled={Boolean(busy) || !options} onChange={event => setDraft({ ...draft, class_name: event.target.value, section: '' })}><option value="">Choose class</option>{[...new Set([...(options?.classes ?? []), draft.class_name].filter(Boolean))].map(name => <option key={name}>{name}</option>)}</select></label>
          <label>Section<select value={draft.section} disabled={Boolean(busy) || !draft.class_name || !options} onChange={event => setDraft({ ...draft, section: event.target.value })}><option value="">Choose section</option>{[...new Set([...sections, draft.section].filter(Boolean))].map(name => <option key={name}>{name}</option>)}</select></label>
        </>}
      </div>
      {studentAssignments && options && <fieldset className="person-subjects"><legend>Subjects</legend>{subjectOptions.length === 0 && <p className="muted">Register subjects before assigning them to a student.</p>}{subjectOptions.map(subject => <label key={subject.id}><input type="checkbox" checked={draft.subject_ids.includes(subject.id)} disabled={Boolean(busy)} onChange={event => setDraft({ ...draft, subject_ids: event.target.checked ? [...draft.subject_ids, subject.id] : draft.subject_ids.filter(id => id !== subject.id) })} />{subject.name}</label>)}</fieldset>}
      <div className="row-actions"><button type="submit" disabled={Boolean(busy) || (studentAssignments && !options)}>Save profile</button><button type="button" className="secondary" onClick={() => setDraft(null)} disabled={Boolean(busy)}>Cancel</button></div>
    </form>}
    {person.editable && <div className="person-photo-controls no-print">
      <label>Profile photo <span className="muted">JPEG, PNG or WebP under 200 KB</span><input type="file" accept="image/jpeg,image/png,image/webp" disabled={Boolean(busy)} onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void changePhoto(file); }} /></label>
      {person.has_photo && <button type="button" className="secondary" disabled={Boolean(busy)} onClick={() => void changePhoto()}>Use avatar instead</button>}
    </div>}
  </section>;
}
