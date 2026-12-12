import { type Node, type NodeProps } from '@xyflow/react';
import { ShieldCheck, ShieldOff } from 'lucide-react';

type GatewayData = { mediated: number | null; blocked: number | null; enableTrsm?: boolean; onToggleTrsm?: () => void };
export type GatewayFlowNode = Node<GatewayData, 'gateway'>;

export function GatewayStatus({mediated, blocked, enableTrsm = true, onToggleTrsm}: GatewayData) {
  const Icon = enableTrsm ? ShieldCheck : ShieldOff;
  return <div className="graph-gateway">
    <span className="graph-gateway-icon"><Icon size={18}/></span>
    <div><strong>TRSM Gateway</strong>
      <small>{enableTrsm ? mediated === null ? 'Enforcement active' : mediated + ' mediated · ' + blocked + ' stopped' : 'TRSM enforcement is bypassed'}</small></div>
    {onToggleTrsm && <button className="btn nodrag nopan" type="button" onClick={onToggleTrsm} aria-pressed={enableTrsm}
      aria-label={'TRSM is ' + (enableTrsm ? 'ON' : 'OFF') + '. Toggle enforcement.'}>TRSM: {enableTrsm ? 'ON' : 'OFF'}</button>}
  </div>;
}

export function GatewayNode({data}: NodeProps<GatewayFlowNode>) {
  return <GatewayStatus {...data}/>;
}
