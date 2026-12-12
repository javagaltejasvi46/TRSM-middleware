import { apiRequest } from './client';
import { RunSummary, WorkflowConfig } from '../types';

export interface StartRunParams {
  scenario_id?: string;
  workflow_id?: string;
  workflow?: WorkflowConfig;
  task: string;
  enable_trsm: boolean;
}

export const runsApi = {
  /** Synchronous on the backend: resolves only after the whole run has finished. */
  start: (params: StartRunParams) =>
    apiRequest<RunSummary>(params.scenario_id ? '/api/runs/evaluation/fixture' : '/api/runs', {
      method: 'POST',
      body: JSON.stringify(params.scenario_id ? {scenario_id:params.scenario_id,enable_trsm:params.enable_trsm} : params),
    }),
  get: (runId: string) => apiRequest<RunSummary>(`/api/runs/${encodeURIComponent(runId)}`),
};
