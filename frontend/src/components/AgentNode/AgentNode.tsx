import { Handle, Position, type Node, type NodeProps } from '@xyflow/react';
import { Activity, Box, Check, Circle, Clock3, Database, Layers3, ScanLine, Server, ShieldAlert, X } from 'lucide-react';
import type { AgentNodeConfig } from '../../types';
import type { NodeRunStatus } from '../../lib/runState';
import { ROLE_LABELS } from '../../lib/workflowGraph';

export type AgentFlowNode = Node<
  { config: AgentNodeConfig; status: NodeRunStatus; hasIncoming: boolean; hasOutgoing: boolean },
  'agent'
>;

const roleIcons = { backend: Server, db_manager: Database, qa: ScanLine, devops: Layers3, custom: Box };
const statuses = {
  idle: { text: 'Idle', Icon: Circle }, running: { text: 'Working', Icon: Activity },
  completed: { text: 'Completed', Icon: Check }, blocked: { text: 'Blocked', Icon: ShieldAlert },
  quarantined: { text: 'Quarantined', Icon: ShieldAlert }, failed: { text: 'Failed', Icon: X },
  review_required: { text: 'Awaiting review', Icon: Clock3 }, not_reached: { text: 'Not reached', Icon: Circle },
};

export function AgentNode({data, selected}: NodeProps<AgentFlowNode>) {
  const {config, status, hasIncoming, hasOutgoing} = data;
  const RoleIcon = roleIcons[config.role] ?? roleIcons.custom;
  const {text, Icon} = statuses[status] ?? statuses.idle;
  return <div className={'graph-agent agent-node' + (selected ? ' selected' : '')} data-role={config.role} data-status={status}>
    <header className="graph-agent-head">
      <span className="graph-agent-icon"><RoleIcon size={19} strokeWidth={1.7} /></span>
      <div><div className="graph-agent-role">{ROLE_LABELS[config.role] ?? config.role}</div>
        <h4 title={config.name}>{config.name || config.node_id}</h4></div>
    </header>
    <footer><span className="graph-agent-state" role="status" aria-label={(config.name || config.node_id) + ': ' + text}><Icon size={12}/>{text}</span>
    </footer>
    <Handle type="target" position={Position.Left} className={'graph-port' + (hasIncoming ? ' attached' : '')} aria-label={'Incoming routes to ' + config.node_id} />
    <Handle type="source" position={Position.Right} className={'graph-port' + (hasOutgoing ? ' attached' : '')} aria-label={'Add a route from ' + config.node_id} />
  </div>;
}
