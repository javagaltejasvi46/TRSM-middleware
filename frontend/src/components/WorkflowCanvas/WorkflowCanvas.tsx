import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  MarkerType,
  Panel,
  applyNodeChanges,
  applyEdgeChanges,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChange,
  type NodeChange,
  type NodeTypes,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { AgentNode, type AgentFlowNode } from '../AgentNode/AgentNode';
import { GatewayStatus } from '../CommunicationGateway/GatewayNode';
import { NodePalette, ROLE_DRAG_TYPE } from '../NodePalette/NodePalette';
import { AgentRole, WorkflowConfig } from '../../types';
import { routeKey, type NodeRunStatus, type RouteDecision } from '../../lib/runState';
import { AGENT_ROLES, deriveEdges, findFreePosition, getPosition, type Rect, type XYPosition } from '../../lib/workflowGraph';

import { Plus } from 'lucide-react';
import { HandoffEdge } from './HandoffEdge';
import './graph.css';

const NEW_NODE_SIZE = { width: 202, height: 106 };
type FlowNode = AgentFlowNode;
export const GATEWAY_NODE_ID = '__trsm_gateway__';
const nodeTypes: NodeTypes = { agent: AgentNode };
const edgeTypes = { handoff: HandoffEdge };

export interface WorkflowCanvasProps {
  onInspectEdge?: (source:string,target:string) => void;
  activeEdge?: [string,string];
  workflow: WorkflowConfig;
  selectedNodeId: string | null;
  readOnly?: boolean;
  /** Per-node status derived from the last run's audit events; omitted when there is no current run. */
  nodeStatuses?: Record<string, NodeRunStatus>;
  /** Gateway decision per sender->recipient route from the last run's audit events. */
  routeDecisions?: Record<string, RouteDecision>;
  gatewayStats: { mediated: number | null; blocked: number | null };
  enableTrsm?: boolean;
  onToggleTrsm?: () => void;
  onSelectNode: (nodeId: string | null) => void;
  onAddNode: (role: AgentRole, position: XYPosition) => void;
  onMoveNode: (nodeId: string, position: XYPosition) => void;
  onDeleteNodes: (nodeIds: string[]) => void;
  onAddPeer: (sourceId: string, targetId: string) => void;
  onRemovePeer: (sourceId: string, targetId: string) => void;
}

const edgeId = (s: string, t: string) => `route:${s}->${t}`;

function CanvasInner(props: WorkflowCanvasProps) {
  const { workflow, selectedNodeId, readOnly = false, nodeStatuses, routeDecisions, gatewayStats, enableTrsm, onToggleTrsm } = props;
  const { screenToFlowPosition } = useReactFlow();
  const wrapperRef = useRef<HTMLDivElement>(null);
  const [nodes, setNodes] = useState<FlowNode[]>([]);
  const paletteRef = useRef<HTMLDetailsElement>(null);
  const [edges, setEdges] = useState<Edge[]>([]);

  // Rebuild React Flow nodes from the workflow, keeping measured sizes and the
  // gateway's position (the gateway is not part of WorkflowConfig).
  useEffect(() => {
    setNodes((prev) => {
      const prevById = new Map(prev.map((n) => [n.id, n]));
      const routes = deriveEdges(workflow);
      const withOut = new Set(routes.map((r) => r.source_node_id));
      const withIn = new Set(routes.map((r) => r.target_node_id));
      const agents: AgentFlowNode[] = workflow.nodes.map((n) => ({
        id: n.node_id,
        type: 'agent',
        position: getPosition(n),
        measured: prevById.get(n.node_id)?.measured,
        selected: n.node_id === selectedNodeId,
        data: {
          config: n,
          status: nodeStatuses?.[n.node_id] ?? 'idle',
          hasIncoming: withIn.has(n.node_id),
          hasOutgoing: withOut.has(n.node_id),
        },
      }));
      return agents;
    });
  }, [workflow, selectedNodeId, nodeStatuses]);

  useEffect(() => {
    const raw = deriveEdges(workflow);
    const directedSet = new Set(raw.map((e) => `${e.source_node_id}->${e.target_node_id}`));
    const seenPairs = new Set<string>();
    const rank = (d?: string) => (d === 'BLOCK' ? 3 : d === 'QUARANTINE' ? 2 : d === 'REVIEW' ? 1 : d === 'ALLOW' ? 0 : -1);
    const built: Edge[] = [];
    for (const e of raw) {
      const s = e.source_node_id;
      const t = e.target_node_id;
      const pairKey = s < t ? `${s}<->${t}` : `${t}<->${s}`;
      if (seenPairs.has(pairKey)) continue;
      seenPairs.add(pairKey);
      const hasForward = directedSet.has(`${s}->${t}`);
      const hasReverse = directedSet.has(`${t}->${s}`);
      const bidirectional = hasForward && hasReverse;
      const dFwd = routeDecisions?.[routeKey(s, t)];
      const dRev = routeDecisions?.[routeKey(t, s)];
      const d = rank(dRev?.decision) > rank(dFwd?.decision) ? dRev : (dFwd ?? dRev);
      const liveForward = props.activeEdge?.[0] === s && props.activeEdge?.[1] === t;
      const liveReverse = props.activeEdge?.[0] === t && props.activeEdge?.[1] === s;
      const live = liveForward || liveReverse;
      const color = d?.decision === 'ALLOW' || live ? '#259985' : '#79958e';
      built.push({
        id: edgeId(s, t),
        type: 'handoff',
        source: s,
        target: t,
        data: {
          decision: d?.decision,
          live,
          liveReverse,
          bidirectional,
          inspect: () => {
            props.onSelectNode(null);
            props.onInspectEdge?.(s, t);
          },
        },
        markerStart: hasReverse ? { type: MarkerType.ArrowClosed, color } : undefined,
        markerEnd: hasForward ? { type: MarkerType.ArrowClosed, color } : undefined,
        ariaLabel: d
          ? `Route between ${s} and ${t}: gateway decision ${d.decision}${d.reasonCode ? `, reason ${d.reasonCode}` : ''}`
          : bidirectional
            ? `2-way route between ${s} and ${t}`
            : `Configured route from ${s} to ${t}`,
      });
    }
    setEdges(built);
  }, [workflow, routeDecisions, props.activeEdge, props.onInspectEdge, props.onSelectNode]);

  const onNodesChange = useCallback(
    (changes: NodeChange<FlowNode>[]) => {
      const allowed = readOnly
        ? changes.filter((c) => c.type !== 'remove' && c.type !== 'position')
        : changes;
      setNodes((nds) => applyNodeChanges(allowed, nds));
      let newlySelected: string | null = null;
      let deselectedCurrent = false;
      for (const c of allowed) {
        // Keyboard moves (arrow keys) arrive as position changes with no drag in progress;
        // commit them so the next rebuild from the workflow does not snap the node back.
        if (!readOnly && c.type === 'position' && c.position && !c.dragging && c.id !== GATEWAY_NODE_ID) {
          props.onMoveNode(c.id, c.position);
        }
        if (c.type === 'select' && c.id !== GATEWAY_NODE_ID) {
          if (c.selected) newlySelected = c.id;
          else if (c.id === selectedNodeId) deselectedCurrent = true;
        }
      }
      if (newlySelected) props.onSelectNode(newlySelected);
      else if (deselectedCurrent) props.onSelectNode(null);
    },
    [props, readOnly, selectedNodeId],
  );

  // Positions update locally while dragging; commit to the workflow on drop.
  const onNodeDragStop = useCallback(
    (_: unknown, node: FlowNode) => {
      if (!readOnly && node.id !== GATEWAY_NODE_ID) props.onMoveNode(node.id, node.position);
    },
    [props, readOnly],
  );

  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => {
      const allowed = readOnly ? changes.filter((c) => c.type !== 'remove') : changes;
      setEdges((eds) => applyEdgeChanges(allowed, eds));
    },
    [readOnly],
  );

  const onEdgesDelete = useCallback(
    (deleted: Edge[]) => {
      if (!readOnly) deleted.forEach((e) => props.onRemovePeer(e.source, e.target));
    },
    [props, readOnly],
  );

  const onNodesDelete = useCallback(
    (deleted: FlowNode[]) => {
      if (!readOnly) props.onDeleteNodes(deleted.filter((n) => n.id !== GATEWAY_NODE_ID).map((n) => n.id));
    },
    [props, readOnly],
  );

  const onConnect = useCallback(
    (c: Connection) => {
      if (!readOnly && c.source && c.target && c.source !== GATEWAY_NODE_ID && c.target !== GATEWAY_NODE_ID) props.onAddPeer(c.source, c.target);
    },
    [props, readOnly],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      if (readOnly) return;
      const role = e.dataTransfer.getData(ROLE_DRAG_TYPE) as AgentRole;
      if (!AGENT_ROLES.includes(role)) return;
      props.onAddNode(role, screenToFlowPosition({ x: e.clientX, y: e.clientY }));
    },
    [props, readOnly, screenToFlowPosition],
  );

  // Click-to-add: place the node in the free spot nearest the centre of the view.
  const addAtCenter = useCallback(
    (role: AgentRole) => {
      const rect = wrapperRef.current?.getBoundingClientRect();
      if (!rect) return;
      const center = screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
      const topLeft = screenToFlowPosition({ x: rect.left, y: rect.top });
      const bottomRight = screenToFlowPosition({ x: rect.right, y: rect.bottom });
      const visible: Rect = { ...topLeft, width: bottomRight.x - topLeft.x, height: bottomRight.y - topLeft.y };
      const occupied: Rect[] = nodes.map((n) => ({
        ...n.position,
        width: n.measured?.width ?? NEW_NODE_SIZE.width,
        height: n.measured?.height ?? NEW_NODE_SIZE.height,
      }));
      // Fall back to an unbounded search if the visible area has no free spot.
      const inView = findFreePosition(center, NEW_NODE_SIZE, occupied, visible);
      const fits = !occupied.some((o) => o.x < inView.x + NEW_NODE_SIZE.width && o.x + o.width > inView.x && o.y < inView.y + NEW_NODE_SIZE.height && o.y + o.height > inView.y);
      props.onAddNode(role, fits ? inView : findFreePosition(center, NEW_NODE_SIZE, occupied));
    },
    [props, screenToFlowPosition, nodes],
  );

  return (
    <div className="workflow-board">
      <div
        ref={wrapperRef}
        style={{ flex: 1, minHeight: 0 }}
        onDragOver={(e) => {
          if (readOnly) return;
          e.preventDefault();
          e.dataTransfer.dropEffect = 'move';
        }}
        onDrop={onDrop}
      >
      <ReactFlow<FlowNode, Edge>
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        nodesDraggable={!readOnly}
        nodesConnectable={!readOnly}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodesDelete={onNodesDelete}
        onEdgesDelete={onEdgesDelete}
        onNodeDragStop={onNodeDragStop}
        onConnect={onConnect}
        onPaneClick={() => props.onSelectNode(null)}
        // Selecting a route clears the node selection, so Delete removes only the route.
        onEdgeClick={(_,edge) => { props.onSelectNode(null); props.onInspectEdge?.(edge.source, edge.target); }}
        // The gateway is not selectable; clicking it clears the selection like the pane does.
        onNodeClick={(_, n) => n.id === GATEWAY_NODE_ID && props.onSelectNode(null)}
        deleteKeyCode={readOnly ? null : ['Delete', 'Backspace']}

        fitView
        fitViewOptions={{ padding: 0.15 }}
      >
        <Background gap={18} size={1.05} color="var(--graph-dot)" />
        {!readOnly && (
          <Panel position="top-left" className="board-tools">
            <details ref={paletteRef}><summary><Plus size={14}/> Add agent</summary>
              <NodePalette onAdd={role => {
                addAtCenter(role);
                if (paletteRef.current) paletteRef.current.open = false;
              }}/>
            </details>
          </Panel>
        )}
        <Panel position="bottom-right"><GatewayStatus {...gatewayStats} enableTrsm={enableTrsm} onToggleTrsm={onToggleTrsm}/></Panel>
        <Controls showInteractive={false} />
      </ReactFlow>
      </div>
    </div>
  );
}

export const WorkflowCanvas: React.FC<WorkflowCanvasProps> = (props) => (
  <ReactFlowProvider>
    <CanvasInner {...props} />
  </ReactFlowProvider>
);
