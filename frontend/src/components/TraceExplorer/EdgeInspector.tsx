import { ArrowRight } from 'lucide-react';
import type { AuditEvent } from '../../types';

export function EdgeInspector({source,target,events}: {source:string;target:string;events:AuditEvent[]}) {
  const handoffs = events.filter(e =>
    ((e.actor_id === source && e.target_id === target) || (e.actor_id === target && e.target_id === source)) &&
    ['message.delivered','message.blocked','message.quarantined'].includes(e.event_type));
  return <section className="handoff-inspector" aria-label="Handoff inspection">
    <h3>{source}<ArrowRight size={15} aria-label="to"/>{target}</h3>
    {!handoffs.length && <p>No recorded handoff on this route for the selected run.</p>}
    {handoffs.map(h => {
      const requests = events.filter(e => e.event_type === 'resource.proposed' && e.parent_event_id === h.event_id);
      return <article key={h.event_id}>
        <div><h4>Message authorization ({h.actor_id} → {h.target_id})</h4>
          <strong>{h.policy_decision} · {h.event_type === 'message.delivered' ? 'Delivered' : 'Delivery prevented'}</strong>
          <p>{h.reason_code}</p><small>Evaluated rules: {(h.payload_metadata?.rules ?? []).join(', ') || 'Unavailable'}</small>
        </div>
        <div><h4>Recipient tool actions</h4>
          {requests.length === 0 && <p>No linked resource request.</p>}
          {requests.map(r => {
            const decision = events.find(d => d.event_type === 'resource.policy_decided' && d.parent_event_id === r.event_id);
            const outcome = events.find(e => decision && e.parent_event_id === decision.event_id);
            return <div key={r.event_id}><strong>{decision?.policy_decision ?? 'Pending'} · {r.target_id}</strong>
              <p>{r.safe_payload_summary} · {outcome?.event_type ?? 'No recorded outcome'}</p>
              <small>{decision?.reason_code}</small></div>;
          })}
        </div>
      </article>;
    })}
  </section>;
}
