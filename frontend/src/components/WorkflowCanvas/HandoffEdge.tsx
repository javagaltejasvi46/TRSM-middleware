import { BaseEdge, EdgeLabelRenderer, getBezierPath, type Edge, type EdgeProps } from '@xyflow/react';
import { Check, Shield, ShieldAlert } from 'lucide-react';
import type { PolicyDecisionEnum } from '../../types';

export type HandoffData = {
  decision?: PolicyDecisionEnum;
  live: boolean;
  liveReverse?: boolean;
  bidirectional?: boolean;
  inspect?: () => void;
};
type Handoff = Edge<HandoffData>;

export function HandoffEdge({id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerStart, markerEnd, selected}: EdgeProps<Handoff>) {
  const [path, x, y] = getBezierPath({sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition});
  const live = Boolean(data?.live);
  const reverse = Boolean(data?.liveReverse);
  const delivered = data?.decision === 'ALLOW' || (!data?.decision && live);
  const stopped = Boolean(data?.decision && data.decision !== 'ALLOW');
  const state = stopped ? 'stopped' : delivered ? 'delivered' : 'configured';
  const text = stopped
    ? 'Delivery ' + ({BLOCK:'blocked',QUARANTINE:'quarantined',REVIEW:'held for review'}[data!.decision as 'BLOCK' | 'QUARANTINE' | 'REVIEW'])
    : delivered
      ? (live && !data?.decision ? 'Passing' : 'Delivered')
      : data?.bidirectional
        ? '2-way handoff'
        : 'Inspect handoff';
  const Icon = stopped ? ShieldAlert : delivered ? Check : Shield;
  const animKey = `${state}-${String(live)}-${String(reverse)}-${path}`;
  const motionPoints = stopped ? '0;0.5;0.5;0.5' : reverse ? '1;0.5;0.5;0' : '0;0.5;0.5;1';
  return <g className={'handoff-edge ' + state + (live ? ' is-live' : '') + (reverse ? ' is-reverse' : '') + (selected ? ' selected' : '')}>
    <BaseEdge id={id} path={path} markerStart={stopped ? undefined : markerStart} markerEnd={stopped ? undefined : markerEnd} interactionWidth={24}/>
    {(delivered || stopped) && (
      <path
        key={`flow-${animKey}`}
        className={'handoff-flow ' + state + (live ? ' is-live' : '') + (reverse ? ' is-reverse' : '')}
        d={path}
        pathLength={1}
      />
    )}
    {stopped && <path className="handoff-stop-line" d={path} pathLength={1} strokeDasharray="0.5 1" />}
    {(delivered || stopped) && (
      <g key={`pkt-${animKey}`}>
        <circle
          className={'handoff-packet-halo ' + state + (live ? ' is-live' : '') + (reverse ? ' is-reverse' : '')}
          r="9"
          aria-hidden="true"
          style={{ offsetPath: `path("${path}")` }}
        />
        <circle
          className={'handoff-packet ' + state + (live ? ' is-live' : '') + (reverse ? ' is-reverse' : '')}
          r="5"
          aria-hidden="true"
          style={{ offsetPath: `path("${path}")` }}
        >
          <animateMotion path={path} keyTimes="0;0.48;0.62;1" keyPoints={motionPoints} calcMode="linear" dur="900ms" repeatCount={live ? 'indefinite' : '1'} fill="freeze" />
        </circle>
      </g>
    )}
    <EdgeLabelRenderer>
      <button type="button" className={'handoff-marker nodrag nopan ' + state} style={{transform:'translate(-50%, -50%) translate(' + x + 'px,' + y + 'px)'}}
        onClick={data?.inspect} aria-label={text} title={text}>
        <Icon size={13}/>{(delivered || stopped) && <span>{text}</span>}
      </button>
    </EdgeLabelRenderer>
  </g>;
}
