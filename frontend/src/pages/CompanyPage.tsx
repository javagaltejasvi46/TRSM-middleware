import { FormEvent, useEffect, useState } from 'react';
import { apiRequest } from '../api/client';

import { eventsApi } from '../api/events';
import type { AuditEvent } from '../types';

type Ticket = { id: string; parent_id: string | null; prompt: string; status: keyof typeof stages; result: string; review: string };
const stages = { queued: 'Queued', working: 'Operations is preparing the deliverable', qa: 'QA is reviewing the work', done: 'Completed', review: 'Needs revision', failed: 'Failed' };

function Activity({ ticket }: { ticket: Ticket }) {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!open) return;
    let active = true;
    eventsApi.getEvents(ticket.id).then(rows => {
      if (active) {
        setEvents(rows.filter(row => ['message.delivered', 'resource.executed', 'message.blocked', 'resource.blocked', 'message.quarantined'].includes(row.event_type)));
        setError('');
      }
    }).catch(e => { if (active) setError(String(e)); });
    return () => { active = false; };
  }, [open, ticket.id, ticket.status]);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Team activity</summary>
    {error || (events.length ? <ul>{events.map(row => <li key={row.event_id}>
      {new Date(row.timestamp).toLocaleTimeString()} · {row.actor_id} → {row.target_id} · {row.event_type}
    </li>)}</ul> : 'No events available for this server session.')}
  </details>;
}

export function CompanyPage() {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [prompt, setPrompt] = useState('');
  const [parent, setParent] = useState<Ticket | null>(null);
  const [error, setError] = useState('');
  const [loadingError, setLoadingError] = useState('');
  const [sending, setSending] = useState(false);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const rows = await apiRequest<Ticket[]>('/company/tickets');
        if (active) { setTickets(rows); setLoadingError(''); }
      } catch (e) { if (active) setLoadingError(String(e)); }
      finally { if (active) timer = setTimeout(refresh, 2000); }
    }
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!prompt.trim() || sending) return;
    setSending(true);
    setError('');
    try {
      const ticket = await apiRequest<Ticket>('/company/tickets', { method: 'POST', body: JSON.stringify({ prompt, parent_id: parent?.id }) });
      setTickets(rows => [ticket, ...rows.filter(t => t.id !== ticket.id)]);
      setPrompt('');
      setParent(null);
    } catch (e) { setError(String(e)); }
    finally { setSending(false); }
  }
  return <section className="company">
    <h1>Company operations</h1>
    <form className="surface" onSubmit={submit}>
      <label htmlFor="operation">{parent ? 'Follow up on ' + parent.prompt : 'What should the team work on?'}</label>
      {parent && <button className="btn" type="button" onClick={() => setParent(null)}>Cancel follow-up</button>}
      <textarea className="field-input" id="operation" maxLength={8000} rows={4} value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="Draft a customer onboarding checklist for a three-person support team." />
      <button className="btn btn-primary" disabled={sending || !prompt.trim()}>Assign task</button>
    </form>
    {(error || loadingError) && <p role="alert">{error || loadingError}</p>}
    <h2>Tickets</h2>
    {tickets.length === 0 && !loadingError && <p>Your team’s assignments will appear here.</p>}
    {tickets.map(t => <article className="surface" key={t.id}>
      <small>Ticket {t.id.slice(0,8)}{t.parent_id && ' · Follow-up to ' + t.parent_id.slice(0,8)}</small>
      <h3>{t.prompt}</h3><strong role="status">{stages[t.status]}</strong>
      <Activity ticket={t} />
      {t.result && <p className="deliverable">{t.result}</p>}
      {t.review && <p><b>{t.status === 'failed' ? 'Issue' : 'QA feedback'} </b>{t.review}</p>}
      {['done','review','failed'].includes(t.status) && <button className="btn" onClick={() => { setParent(t); document.getElementById('operation')?.focus(); }}>Follow up</button>}
    </article>)}
  </section>;
}
