import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from '../api';
import { TaskProgress } from './TaskProgress';
import { useConfirm } from './ConfirmProvider';

const root = '/api/notifications';
const channelNames = { email: 'Email', whatsapp: 'WhatsApp', sms: 'SMS' };
type Channel = keyof typeof channelNames;
const channels = Object.keys(channelNames) as Channel[];
type Configuration = {
  revision: number;
  smtp_hosts: string[];
  channels: Record<Channel, Record<string, string | number> | null>;
};
type Message = {
  channel: Channel;
  recipient: string;
  subject?: string;
  body?: string;
  template?: string;
  language?: string;
  parameters?: string[];
};
type Preview = { preview_id: string; message: Message };

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  return (name: string) => String(form.get(name) ?? '').trim();
}

function ProviderForm({ channel, settings, busy, onSave, onRemove }: {
  channel: Channel; settings: Configuration; busy: boolean;
  onSave: (data: object) => void; onRemove: () => void;
}) {
  const existing = settings.channels[channel];
  const secret = useRef<HTMLInputElement>(null);
  function submit(event: FormEvent<HTMLFormElement>) {
    const get = fields(event);
    if (busy) return;
    const details = channel === 'email' ? { host: get('host'), port: Number(get('port')), username: get('username'), sender: get('sender') }
      : channel === 'whatsapp' ? { phone_number_id: get('phone_number_id') }
      : { account_sid: get('account_sid'), sender: get('sender') };
    const credential = secret.current?.value;
    if (secret.current) secret.current.value = '';
    onSave({ ...details, channel, revision: settings.revision, ...(credential ? { secret: credential } : {}) });
  }

  return <form onSubmit={submit}>
    <fieldset className="form-stack" disabled={busy}>
      <legend>{channelNames[channel]} credentials</legend>
      {channel === 'email' && <>
        <label>SMTP server <select name="host" required defaultValue={existing?.host ?? settings.smtp_hosts[0] ?? ''}>
          <option value="" disabled>Choose a server</option>
          {settings.smtp_hosts.map(host => <option key={host}>{host}</option>)}
        </select></label>
        <label>Secure connection <select name="port" defaultValue={existing?.port ?? 587}>
          <option value={587}>587 · STARTTLS</option><option value={465}>465 · TLS</option>
        </select></label>
        <label>SMTP username <input name="username" defaultValue={existing?.username ?? ''} maxLength={254} required autoComplete="off" /></label>
        <label>Sender email <input name="sender" type="email" defaultValue={existing?.sender ?? ''} maxLength={254} required /></label>
      </>}
      {channel === 'whatsapp' && <label>WhatsApp Business phone number ID
        <input name="phone_number_id" inputMode="numeric" defaultValue={existing?.phone_number_id ?? ''} pattern="[0-9]{5,32}" required />
      </label>}
      {channel === 'sms' && <>
        <label>Twilio Account SID <input name="account_sid" defaultValue={existing?.account_sid ?? ''} pattern="AC[0-9a-fA-F]{32}" required autoComplete="off" /></label>
        <label>Twilio sender number <input name="sender" type="tel" defaultValue={existing?.sender ?? ''} placeholder="+91…" required /></label>
      </>}
      <label>{channel === 'email' ? 'SMTP password or app password' : channel === 'whatsapp' ? 'WhatsApp access token' : 'Twilio auth token'}
        <input ref={secret} type="password" autoComplete="new-password" maxLength={4096} required={!existing}
          placeholder={existing ? 'Saved · leave blank to keep it' : undefined} />
      </label>
      <div className="row">
        <button type="submit">Save {channelNames[channel]} credentials</button>
        {existing && <button type="button" className="secondary" onClick={onRemove}>Disconnect {channelNames[channel]}</button>}
      </div>
    </fieldset>
  </form>;
}

function ComposeNotification({ channel, busy, onPreview }: {
  channel: Channel; busy: boolean; onPreview: (message: Message) => void;
}) {
  const [useTemplate, setUseTemplate] = useState(channel === 'whatsapp');
  function submit(event: FormEvent<HTMLFormElement>) {
    const get = fields(event);
    if (busy) return;
    onPreview({ channel, recipient: get('recipient'), ...(channel === 'email' ? { subject: get('subject') } : {}),
      ...(useTemplate ? { template: get('template'), language: get('language'),
        parameters: get('parameters').split(String.fromCharCode(10)).map(line => line.trim()).filter(Boolean) } : { body: get('body') }),
    });
  }

  return <form onSubmit={submit}>
    <fieldset className="form-stack" disabled={busy}>
      <legend>Compose {channelNames[channel]} notification</legend>
      <label>{channel === 'email' ? 'Recipient email' : 'Recipient phone number (with country code)'}
        <input name="recipient" type={channel === 'email' ? 'email' : 'tel'} maxLength={254} required />
      </label>
      {channel === 'email' && <label>Subject <input name="subject" maxLength={160} required /></label>}
      {channel === 'whatsapp' && <label>Message format <select value={useTemplate ? 'template' : 'text'} onChange={event => setUseTemplate(event.target.value === 'template')}>
        <option value="template">Approved template</option><option value="text">Text in an open WhatsApp conversation</option>
      </select></label>}
      {useTemplate ? <>
        <label>Approved template name <input name="template" pattern="[a-z0-9_]+" maxLength={128} required /></label>
        <label>Template language <input name="language" defaultValue="en" placeholder="en or en_US" maxLength={6} required /></label>
        <label>Template body values (one per line, in template order)
          <textarea name="parameters" rows={2} maxLength={2570} />
        </label>
      </> : <label>Message <textarea name="body" rows={4} maxLength={channel === 'sms' ? 1600 : 4000} required /></label>}
      <div><button type="submit">Review notification</button></div>
    </fieldset>
  </form>;
}

export default function NotificationSettings() {
  const confirm = useConfirm();
  const sending = useRef(false);
  const [settings, setSettings] = useState<Configuration | null>(null);
  const [channel, setChannel] = useState<Channel>('email');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState('Loading notification settings…');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [composeVersion, setComposeVersion] = useState(0);

  useEffect(() => {
    let active = true;
    api.get<Configuration>(root + '/settings')
      .then(value => { if (active) setSettings(value); })
      .catch(cause => { if (active) setError(cause.message); })
      .finally(() => { if (active) setBusy(''); });
    return () => { active = false; };
  }, []);

  async function run(label: string, action: () => Promise<void>) {
    if (sending.current) return;
    sending.current = true;
    setBusy(label);
    setError('');
    setNotice('');
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The notification request failed.');
    } finally {
      sending.current = false;
      setBusy('');
    }
  }

  return <section className="card form-stack" aria-labelledby="notifications-heading">
    <h3 id="notifications-heading">Notifications</h3>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {busy && <TaskProgress label={busy} />}
    {!settings && !busy && <div><button type="button" onClick={() => void run('Loading notification settings…', async () => setSettings(await api.get<Configuration>(root + '/settings')))}>Retry</button></div>}
    {settings && <>
      <label>Channel <select value={channel} disabled={Boolean(busy)} onChange={event => {
        setChannel(event.target.value as Channel);
        setPreview(null);
        setError('');
        setNotice('');
      }}>
        {channels.map(option => <option key={option} value={option}>{channelNames[option]}{settings.channels[option] ? ' · configured' : ''}</option>)}
      </select></label>
      <ProviderForm key={channel + settings.revision} channel={channel} settings={settings} busy={Boolean(busy)}
        onSave={data => void run('Saving credentials…', async () => {
          setSettings(await api.put<Configuration>(root + '/settings', data));
          setPreview(null);
          setNotice('Credentials saved.');
        })} onRemove={() => void run('Disconnecting channel…', async () => {
          if (!await confirm({ title: 'Disconnect ' + channelNames[channel], message: 'Remove the saved credentials for this channel?', confirmLabel: 'Disconnect' })) return;
          setSettings(await api.del<Configuration>(root + '/settings/' + channel + '?revision=' + settings.revision));
          setPreview(null);
          setNotice('Channel disconnected.');
        })} />
      {settings.channels[channel] && <>
        <div hidden={Boolean(preview)}><ComposeNotification key={channel + composeVersion} channel={channel} busy={Boolean(busy)} onPreview={message => void run('Preparing preview…', async () => {
          setPreview(await api.post<Preview>(root + '/preview', message));
        })} /></div>
        {preview && <section className="card form-stack" aria-labelledby="notification-preview">
          <h4 id="notification-preview">Review notification</h4>
          <p>{channelNames[preview.message.channel]} to <strong>{preview.message.recipient}</strong></p>
          {preview.message.subject && <p>Subject: {preview.message.subject}</p>}
          {preview.message.template ? <>
            <p>Template: {preview.message.template} ({preview.message.language})</p>
            {Boolean(preview.message.parameters?.length) && <ol>{preview.message.parameters?.map((value, i) => <li key={i}>{value}</li>)}</ol>}
          </> : <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{preview.message.body}</p>}
          <div className="row">
            <button type="button" disabled={Boolean(busy)} onClick={() => void run('Sending notification…', async () => {
              setPreview(null);
              await api.post(root + '/send', { preview_id: preview.preview_id });
              setComposeVersion(version => version + 1);
              setNotice('The provider accepted the notification.');
            })}>Send notification</button>
            <button type="button" className="secondary" disabled={Boolean(busy)} onClick={() => setPreview(null)}>Edit message</button>
          </div>
        </section>}
      </>}
    </>}
  </section>;
}
