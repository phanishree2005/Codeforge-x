const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export interface HealthResponse {
  status: string;
  db: string;
  version: string;
}

export interface RepositoryCreateResponse {
  repo_id: string;
  snapshot_id: string;
  commit_sha: string;
  status: string;
  file_count: number;
  total_bytes: number;
  secret_findings_count: number;
}

export interface CodeChunkOut {
  file_path: string;
  symbol_fqn: string;
  kind: string;
  start_line: number;
  end_line: number;
  score: number;
  content: string;
}

export interface SymbolOut {
  fqn: string;
  name: string;
  kind: string;
  file_path: string;
  start_line: number;
  end_line: number;
}

export interface RKGQueryResponse {
  snapshot_id: string;
  chunks: CodeChunkOut[];
  related_symbols: SymbolOut[];
  impacted_tests: SymbolOut[];
  total_tokens: number;
}

export interface TaskResponse {
  task_id: string;
  repo_id: string;
  snapshot_id: string;
  state: string;
  model: string;
  diagnosis_summary: string | null;
  patch_diff: string | null;
  confidence_score: number | null;
  total_tokens: number;
  total_cost_usd: number;
  error_message: string | null;
}

export interface EngineeringEvent {
  schema_version: number;
  seq: number;
  event_type: string;
  payload: Record<string, unknown>;
}

export interface VerificationRunResponse {
  verification_run_id: string;
  task_id: string;
  tests_selected: number;
  tests_passed: number;
  tests_failed: number;
  semgrep_blocking_count: number;
  confidence: {
    s_test: number;
    s_sast: number;
    s_diff: number;
    s_evidence: number;
    total: number;
    passed_gate: boolean;
  };
  findings: {
    rule_id: string;
    severity: string;
    file_path: string;
    start_line: number;
    cwe: string | null;
    message: string;
  }[];
  duration_ms: number;
}

export interface TaskApproveResponse {
  task_id: string;
  state: string;
  branch: string;
  pr_url: string | null;
  audit_id: string;
  review_summary: string;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || body.title || `API ${res.status}`);
  }
  return body as T;
}

export const codeforgeApi = {
  health: () => apiFetch<HealthResponse>("/api/v1/health"),
  ingestRepo: (name: string, remote_url: string, branch: string) =>
    apiFetch<RepositoryCreateResponse>("/api/v1/repositories", {
      method: "POST",
      body: JSON.stringify({ name, remote_url, branch }),
    }),
  queryRkg: (repoId: string, snapshotId: string, query: string, token_budget = 6000) =>
    apiFetch<RKGQueryResponse>(`/api/v1/repositories/${repoId}/snapshots/${snapshotId}/query`, {
      method: "POST",
      body: JSON.stringify({ query, token_budget, include_impact_graph: true }),
    }),
  createTask: (
    repo_id: string,
    snapshot_id: string,
    issue_title: string,
    issue_body: string,
    token_budget = 3000,
  ) =>
    apiFetch<TaskResponse>("/api/v1/tasks", {
      method: "POST",
      body: JSON.stringify({ repo_id, snapshot_id, issue_title, issue_body, token_budget }),
    }),
  getTaskEvents: (taskId: string) =>
    apiFetch<{ task_id: string; events: EngineeringEvent[] }>(`/api/v1/tasks/${taskId}/events`),
  verifyTask: (taskId: string) =>
    apiFetch<VerificationRunResponse>(`/api/v1/tasks/${taskId}/verify`, { method: "POST" }),
  approveTask: (taskId: string, create_draft_pr: boolean, target_branch: string, comment: string) =>
    apiFetch<TaskApproveResponse>(`/api/v1/tasks/${taskId}/approve`, {
      method: "POST",
      body: JSON.stringify({ create_draft_pr, target_branch, comment }),
    }),
};
