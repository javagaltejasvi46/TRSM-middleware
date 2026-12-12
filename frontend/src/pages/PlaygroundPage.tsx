import { PlaygroundChat, type ChatActivity } from './PlaygroundChat';
import React, { useCallback, useMemo, useState } from 'react';
import { Activity, Boxes, Clock3, GitBranch, MessageSquare, Network, ShieldCheck, ShieldOff, SlidersHorizontal, X } from 'lucide-react';
import './workspace.css';
import { WorkflowCanvas } from '../components/WorkflowCanvas/WorkflowCanvas';
import { NodeConfigPanel } from '../components/NodeConfigPanel/NodeConfigPanel';
import { WorkflowToolbar } from '../components/WorkflowToolbar/WorkflowToolbar';
import { RunControls } from '../components/RunControls/RunControls';
import { TraceExplorer } from '../components/TraceExplorer/TraceExplorer';
import { MetricsPanel } from '../components/MetricsPanel/MetricsPanel';
import { RunStatusPanel, type RunPanelState } from '../components/RunStatusPanel/RunStatusPanel';
import { ApiError } from '../api/client';
import { EdgeInspector } from '../components/TraceExplorer/EdgeInspector';
import { workflowsApi } from '../api/workflows';
import { runsApi } from '../api/runs';
import { eventsApi } from '../api/events';
import { metricsApi } from '../api/metrics';
import { AgentNodeConfig, AgentRole, AuditEvent, RunMetrics, RunSummary, WorkflowConfig } from '../types';
import {
  addNode,
  addPeer,
  createAgentNode,
  deleteNode,
  executionSignature,
  moveNode,
  removePeer,
  toWorkflowConfig,
  updateNode,
  type XYPosition,
} from '../lib/workflowGraph';
import { PRELOADED_WORKFLOWS } from '../lib/preloadedWorkflows';
import { runPreChecks } from '../lib/workflowChecks';
import { deriveNodeStates, deriveRouteDecisions, runTiming } from '../lib/runState';

/** Everything known about the last run, as returned by the backend. */
interface RunRecord {
  summary: RunSummary;
  /** executionSignature() of the workflow that was sent, to detect later edits. */
  signature: string;
  nodeIds: string[];
  events: AuditEvent[] | null;
  eventsError: string | null;
  metrics: RunMetrics | null;
  metricsError: string | null;
}

/** Stable empty list so effects keyed on `events` don't fire on every render. */
const NO_EVENTS: AuditEvent[] = [];

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : (e as Error)?.message ?? String(e));

export const PlaygroundPage: React.FC = () => {
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>(PRELOADED_WORKFLOWS[0].id);
  const [workflow, setWorkflow] = useState<WorkflowConfig>(PRELOADED_WORKFLOWS[0].workflow);
  const [enableTrsm, setEnableTrsm] = useState(true);
  const [task, setTask] = useState<string>(PRELOADED_WORKFLOWS[0].defaultTask);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [pending, setPending] = useState<{ enableTrsm: boolean; sentAt: string } | null>(null);
  const [runError, setRunError] = useState<Extract<RunPanelState, { kind: 'blocked' | 'error' }> | null>(null);
  const [run, setRun] = useState<RunRecord | null>(null);
  const [focusAgent, setFocusAgent] = useState<{ id: string; nonce: number } | null>(null);

  const [chat, setChat] = useState<ChatActivity | null>(null);
  const [inspected, setInspected] = useState<[string, string] | null>(null);
  const [chatEvents, setChatEvents] = useState<AuditEvent[]>([]);
  const lastChatRunId = React.useRef<string | undefined>(undefined);
  React.useEffect(() => {
    let current = true;
    if (!chat?.runId) {
      lastChatRunId.current = undefined;
      setChatEvents([]);
      return () => { current = false; };
    }
    if (chat.runId !== lastChatRunId.current) {
      lastChatRunId.current = chat.runId;
      setChatEvents([]);
    }
    eventsApi.getEvents(chat.runId).then(rows => {
      if (current) setChatEvents(rows);
    }).catch(error => {
      if (current && chat.status !== 'running') setRunError({ kind: 'error', message: errorText(error) });
    });
    return () => { current = false; };
  }, [chat]);
  const preChecks = useMemo(() => runPreChecks(workflow), [workflow]);
  const selectedNode = workflow.nodes.find((n) => n.node_id === selectedNodeId) ?? null;
  const [snapshot, setSnapshot] = useState<WorkflowConfig | null>(null);
  const [tab, setTab] = useState<'canvas' | 'chat' | 'trace'>(() => window.matchMedia('(max-width:820px)').matches ? 'chat' : 'canvas');
  const [controls, setControls] = useState(false);
  const revision = React.useRef(0);
  const graph = snapshot ?? workflow;
  const signature = useMemo(() => executionSignature(graph), [graph]);
  const stale = run !== null && run.signature !== signature;
  const events = chat?.signature === signature ? chatEvents : run?.events ?? NO_EVENTS;

  const nodeStates = useMemo(
    () => (run?.events ? deriveNodeStates(run.events, run.nodeIds, run.summary.status) : null),
    [run],
  );
  const routeDecisions = useMemo(() => deriveRouteDecisions(events), [events]);
  const nodeStatuses = useMemo(
    () => (nodeStates && !stale ? Object.fromEntries(Object.entries(nodeStates).map(([id, s]) => [id, s.status])) : undefined),
    [nodeStates, stale],
  );

  // Gateway counts come only from audit events the backend returned for the last run.
  const gatewayStats = useMemo(() => {
    if (!events.length || stale) return { mediated: null, blocked: null };
    return {
      mediated: events.filter((e) => e.event_type === 'message.policy_decided').length,
      blocked: events.filter((e) => e.event_type === 'message.blocked' || e.event_type === 'message.quarantined').length,
    };
  }, [events, stale]);

  const panelState: RunPanelState = pending
    ? { kind: 'running', ...pending }
    : runError
      ? runError
      : run
        ? {
          kind: 'done',
          summary: run.summary,
          timing: runTiming(run.events ?? []),
          nodeStates,
          eventsError: run.eventsError,
          metricsError: run.metricsError,
          stale,
        }
        : { kind: 'idle' };

  const handleSelectPreloadedWorkflow = useCallback((id: string) => {
    setSelectedWorkflowId(id);
    const preloaded = PRELOADED_WORKFLOWS.find((p) => p.id === id);
    if (preloaded) {
      setWorkflow(preloaded.workflow);
      setTask(preloaded.defaultTask);
      setSelectedNodeId(null);
    }
  }, []);

  const handleAddNode = useCallback(
    (role: AgentRole, position: XYPosition) => {
      const node = createAgentNode(role, workflow.nodes.map((n) => n.node_id), position);
      setSelectedWorkflowId('custom');
      setWorkflow((wf) => addNode(wf, node));
      setSelectedNodeId(node.node_id);
    },
    [workflow.nodes],
  );

  const handleDeleteNodes = useCallback((ids: string[]) => {
    setSelectedWorkflowId('custom');
    setWorkflow((wf) => ids.reduce(deleteNode, wf));
    setSelectedNodeId((cur) => (cur && ids.includes(cur) ? null : cur));
    setInspected((cur) => (cur && (ids.includes(cur[0]) || ids.includes(cur[1])) ? null : cur));
  }, []);

  const handleApply = useCallback(
    (next: AgentNodeConfig) => {
      if (!selectedNodeId) return;
      setSelectedWorkflowId('custom');
      setWorkflow((wf) => updateNode(wf, selectedNodeId, next));
      setSelectedNodeId(next.node_id);
    },
    [selectedNodeId],
  );

  const handleStartRun = async (task: string, enableTrsm: boolean) => {
    const token = ++revision.current;
    setSnapshot(null); setInspected(null);
    setChat(null);
    const sent = toWorkflowConfig(workflow);
    setPending({ enableTrsm, sentAt: new Date().toISOString() });
    setRunError(null);
    setRun(null);
    setFocusAgent(null);
    try {
      // Run the workflow drawn on the canvas, not the backend's built-in default.
      const version = await workflowsApi.create(sent);
      if (revision.current !== token) return;
      const summary = await runsApi.start({ task, enable_trsm: enableTrsm, workflow_id: version.workflow_id });
      if (revision.current !== token) return;
      // Events and metrics are fetched independently: one failing must not hide the other
      // or make the run look like something it was not.
      const [ev, mt] = await Promise.allSettled([eventsApi.getEvents(summary.run_id), metricsApi.getRunMetrics(summary.run_id)]);
      if (revision.current !== token) return;
      setRun({
        summary,
        signature: executionSignature(sent),
        nodeIds: sent.nodes.map((n) => n.node_id),
        events: ev.status === 'fulfilled' ? ev.value : null,
        eventsError: ev.status === 'rejected' ? errorText(ev.reason) : null,
        metrics: mt.status === 'fulfilled' ? mt.value : null,
        metricsError: mt.status === 'rejected' ? errorText(mt.reason) : null,
      });
    } catch (err) {
      if (revision.current !== token) return;
      setRunError(err instanceof ApiError && err.status === 403
        ? { kind: 'blocked', message: err.detail }
        : { kind: 'error', message: errorText(err) });
    } finally {
      if (revision.current === token) setPending(null);
    }
  };

  async function selectRun(id: string, original: WorkflowConfig) {
    const token = ++revision.current;
    setSnapshot(original); setControls(false); setChat(null); setRun(null); setRunError(null); setInspected(null); setSelectedNodeId(null); setFocusAgent(null);
    try {
      const summary = await runsApi.get(id);
      if (revision.current !== token) return;
      const [ev, mt] = await Promise.allSettled([eventsApi.getEvents(id), metricsApi.getRunMetrics(id)]);
      if (revision.current === token) {
        setRun({
          summary,
          signature: executionSignature(original),
          nodeIds: original.nodes.map(n => n.node_id),
          events: ev.status === 'fulfilled' ? ev.value : null,
          eventsError: ev.status === 'rejected' ? errorText(ev.reason) : null,
          metrics: mt.status === 'fulfilled' ? mt.value : null,
          metricsError: mt.status === 'rejected' ? errorText(mt.reason) : null,
        });
      }
    } catch (err) { if (revision.current === token) setRunError({ kind: 'error', message: errorText(err) }); }
  }
  const status = runError?.kind === 'blocked' ? 'blocked_before_execution' : runError ? 'failed' : pending ? 'running' : chat?.status ?? run?.summary.status ?? 'idle';
  const labels: Record<string, string> = { idle: 'Ready', running: 'Running', completed: 'Completed', blocked_before_execution: 'Blocked before execution', failed: 'Failed', needs_team: 'Team required', needs_input: 'Input needed', review: 'Needs review', blocked: events.some(e => e.event_type === 'message.blocked' || e.event_type === 'message.quarantined') ? 'Stopped at handoff' : 'Tool action blocked' };
  const at = pending?.sentAt ?? chat?.sentAt ?? runTiming(events).startedAt;
  const busy = !!pending || chat?.status === 'running';
  function clearSelection() { ++revision.current; setSnapshot(null); setRun(null); setChat(null); setRunError(null); setInspected(null); setSelectedNodeId(null); setFocusAgent(null); }
  return <div className="studio" data-tab={tab}>
    <header className="studio-title"><div><div className="studio-path"><Boxes size={14} /> Workspace <span>/</span> Playground</div><h1>Agent playground</h1></div>
      <button className="studio-action" disabled={busy || !!snapshot} aria-expanded={controls} onClick={() => setControls(!controls)}><SlidersHorizontal size={16} />Run controls</button></header>
    {controls && <div className="studio-settings"><WorkflowToolbar
      workflow={workflow}
      preChecks={preChecks}
      selectedWorkflowId={selectedWorkflowId}
      onSelectPreloadedWorkflow={handleSelectPreloadedWorkflow}
      onRename={(name) => {
        setSelectedWorkflowId('custom');
        setWorkflow((wf) => ({ ...wf, name }));
      }}
      onImport={(wf) => {
        setWorkflow(wf);
        setSelectedWorkflowId('custom');
        setSelectedNodeId(null);
      }}
    />
      <RunControls
        isRunning={busy}
        enableTrsm={enableTrsm}
        task={task}
        onTaskChange={setTask}
        selectedWorkflowId={selectedWorkflowId}
        onSelectWorkflowId={handleSelectPreloadedWorkflow}
        onStartRun={(t, trsm) => handleStartRun(t, trsm)}
        blockedReason={preChecks.errors.length ? `Fix ${preChecks.errors.length} pre-check error${preChecks.errors.length > 1 ? 's' : ''} above before running.` : null}
      /></div>}
    <div className="studio-status" role="status"><span className={'status-dot ' + status} /><strong>{labels[status] ?? status}</strong><span className="studio-request">{runError?.message ?? chat?.prompt ?? run?.summary.task ?? (pending ? task : 'Waiting for a request')}</span>{at && <time><Clock3 size={13} />{new Date(at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time>}
      {status === 'blocked' && !stale && events.some(e => (e.event_type === 'message.blocked' || e.event_type === 'message.quarantined') && e.target_id) && <button className="btn" onClick={() => {
        const edge = events.find(e => (e.event_type === 'message.blocked' || e.event_type === 'message.quarantined') && e.target_id)!;
        setInspected([edge.actor_id, edge.target_id!]); setTab('canvas');
        requestAnimationFrame(() => document.querySelector('.studio-inspection')?.scrollIntoView({ block: 'nearest' }));
      }}>Inspect decision</button>}
      {snapshot && <button className="btn" onClick={clearSelection}>Return to live team</button>}</div>
    <nav className="studio-tabs" aria-label="Workspace views">{([['canvas', Network, 'Canvas'], ['chat', MessageSquare, 'Chat'], ['trace', Activity, 'Trace']] as const).map(([id, Icon, label]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}><Icon size={15} />{label}</button>)}</nav>
    <div className="studio-grid">
      <section className="studio-board">
        <header className="board-head"><div className="board-icon"><Network size={20} /></div><div><h2>Workflow canvas</h2><p>{graph.name}</p></div>
          <button
            type="button"
            role="switch"
            aria-checked={enableTrsm}
            aria-label="TRSM Node Guard"
            disabled={busy || !!snapshot}
            className={'guard-switch' + (enableTrsm ? ' is-on' : ' is-off')}
            onClick={() => setEnableTrsm((v) => !v)}
            title={enableTrsm ? 'TRSM Node Guard is ON (click to bypass enforcement)' : 'TRSM Node Guard is OFF (click to enable enforcement)'}
          >
            {enableTrsm ? <ShieldCheck size={14} aria-hidden="true" /> : <ShieldOff size={14} aria-hidden="true" />}
            <span>TRSM Node Guard</span>
            <span className="guard-track" aria-hidden="true"><span className="guard-thumb" /></span>
            <strong>{enableTrsm ? 'ON' : 'OFF'}</strong>
          </button>
          <span className="board-count"><Boxes size={14} />{graph.nodes.length} agents</span></header>
        <div className="studio-flow" aria-label="Workflow canvas"><WorkflowCanvas
          key={graph.workflow_id}
          onInspectEdge={(source, target) => { setInspected([source, target]); setSelectedNodeId(null); }}
          activeEdge={chat?.signature === signature ? chat.edge : undefined}
          workflow={graph}
          selectedNodeId={selectedNodeId}
          readOnly={Boolean(snapshot)}
          gatewayStats={gatewayStats}
          enableTrsm={enableTrsm}
          onToggleTrsm={snapshot || busy ? undefined : () => setEnableTrsm((v) => !v)}
          nodeStatuses={chat?.signature === signature ? chat.states : nodeStatuses}
          routeDecisions={stale ? undefined : routeDecisions}
          onSelectNode={id => { setSelectedNodeId(id); setInspected(null); }}
          onAddNode={snapshot ? () => { } : handleAddNode}
          onMoveNode={snapshot ? () => { } : (id, pos) => setWorkflow((wf) => moveNode(wf, id, pos))}
          onDeleteNodes={snapshot ? () => { } : handleDeleteNodes}
          onAddPeer={snapshot ? () => { } : (s, t) => { setSelectedWorkflowId('custom'); setWorkflow((wf) => addPeer(wf, s, t)); }}
          onRemovePeer={snapshot ? () => { } : (s, t) => { setSelectedWorkflowId('custom'); setWorkflow((wf) => removePeer(wf, s, t)); setInspected((cur) => (cur && cur[0] === s && cur[1] === t ? null : cur)); }}
        /></div>
        <footer className="board-foot"><GitBranch size={14} />{graph.edges.length} configured routes <span>Select a route to inspect its decision</span></footer>
      </section>
      <aside className="studio-chat"><PlaygroundChat workflow={workflow} disabled={!!pending} enableTrsm={enableTrsm} selectedRunId={chat?.runId ?? run?.summary.run_id} onSelectRun={selectRun}
        onReset={() => {
          clearSelection();
          setWorkflow(PRELOADED_WORKFLOWS[0].workflow);
          setSelectedWorkflowId(PRELOADED_WORKFLOWS[0].id);
          setTask(PRELOADED_WORKFLOWS[0].defaultTask);
          setControls(false);
        }}
        activity={state => { ++revision.current; setSnapshot(null); setRun(null); setRunError(null); setFocusAgent(null); setChat(state); }}
        replace={next => { clearSelection(); setWorkflow(next); setSelectedWorkflowId('custom'); }} /></aside>
      <section className="studio-inspection" aria-label="Selection details">
        {inspected && <EdgeInspector source={inspected[0]} target={inspected[1]} events={stale ? NO_EVENTS : events} />}
        {selectedNode && !snapshot && <div className="node-edit"><button aria-label="Close node editor" className="studio-action" onClick={() => setSelectedNodeId(null)}><X size={14} /></button><NodeConfigPanel
          key={`${selectedNode.node_id}:${JSON.stringify({ ...selectedNode, metadata: { ...selectedNode.metadata, ui_position: undefined } })}`}
          node={selectedNode}
          otherNodeIds={workflow.nodes.map((n) => n.node_id).filter((id) => id !== selectedNode.node_id)}
          onApply={handleApply}
          onDelete={() => handleDeleteNodes([selectedNode.node_id])}
        /></div>}
      </section>
      <section className="studio-trace"><div className="trace-heading"><Activity size={18} /><h2>Run evidence</h2></div>
        <details open={tab === 'trace' || undefined}><summary>Execution trace <span>{events.length} events</span></summary><TraceExplorer events={events} focusAgent={focusAgent} /></details>
        {(run || runError || pending) && <details><summary>Run details and metrics</summary><RunStatusPanel state={panelState} onViewAgentEvents={id => { setFocusAgent({ id, nonce: Date.now() }); setTab('trace'); }} /><MetricsPanel metrics={run?.metrics ?? null} /></details>}</section>
    </div></div>;
};
