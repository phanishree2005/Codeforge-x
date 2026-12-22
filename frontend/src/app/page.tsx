"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Cpu,
  GitBranch,
  GitPullRequest,
  Play,
  Search,
  ShieldCheck,
  Terminal,
  AlertTriangle,
} from "lucide-react";
import {
  codeforgeApi,
  EngineeringEvent,
  RepositoryCreateResponse,
  RKGQueryResponse,
  TaskApproveResponse,
  TaskResponse,
  VerificationRunResponse,
} from "@/lib/api";

type TabId = "repo" | "patch" | "verify";

export default function CodeforgeMissionControl() {
  const [tab, setTab] = useState<TabId>("repo");
  const [healthOk, setHealthOk] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Step 1: Repository & RKG
  const [repoName, setRepoName] = useState("itsdangerous");
  const [repoUrl, setRepoUrl] = useState("https://github.com/pallets/itsdangerous.git");
  const [branch, setBranch] = useState("main");
  const [snapshot, setSnapshot] = useState<RepositoryCreateResponse | null>(null);
  const [rkgQuery, setRkgQuery] = useState("TimestampSigner unsign max_age");
  const [rkgResult, setRkgResult] = useState<RKGQueryResponse | null>(null);

  // Step 2: Autonomous Engineering
  const [issueTitle, setIssueTitle] = useState(
    "TimestampSigner.unsign should raise ValueError when max_age is negative",
  );
  const [issueBody, setIssueBody] = useState(
    "In src/itsdangerous/timed.py, TimestampSigner.unsign accepts max_age: int | None = None, " +
      "but negative values are not rejected. Raise ValueError('max_age cannot be negative') when max_age < 0.",
  );
  const [task, setTask] = useState<TaskResponse | null>(null);
  const [events, setEvents] = useState<EngineeringEvent[]>([]);

  // Step 3: Verification & Human Approval
  const [verification, setVerification] = useState<VerificationRunResponse | null>(null);
  const [approval, setApproval] = useState<TaskApproveResponse | null>(null);
  const [createDraftPr, setCreateDraftPr] = useState(false);
  const [approverNote, setApproverNote] = useState("Verified via CODEFORGE X Mission Control");

  useEffect(() => {
    codeforgeApi
      .health()
      .then((h) => setHealthOk(h.status === "ok"))
      .catch(() => setHealthOk(false));
  }, []);

  async function handleIngest() {
    setError(null);
    setBusy("Cloning & indexing with Tree-sitter...");
    try {
      const res = await codeforgeApi.ingestRepo(repoName, repoUrl, branch);
      setSnapshot(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ingestion failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleQueryRkg() {
    if (!snapshot) return;
    setError(null);
    setBusy("Querying Repository Knowledge Graph...");
    try {
      const res = await codeforgeApi.queryRkg(snapshot.repo_id, snapshot.snapshot_id, rkgQuery);
      setRkgResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "RKG query failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleRunTask() {
    if (!snapshot) return;
    setError(null);
    setBusy("Running Groq Planner + Implementer + Self-Recovery...");
    try {
      const t = await codeforgeApi.createTask(
        snapshot.repo_id,
        snapshot.snapshot_id,
        issueTitle,
        issueBody,
      );
      setTask(t);
      const ev = await codeforgeApi.getTaskEvents(t.task_id);
      setEvents(ev.events);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Task execution failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleVerify() {
    if (!task) return;
    setError(null);
    setBusy("Running Docker Sandbox & Semgrep SARIF Gate...");
    try {
      const v = await codeforgeApi.verifyTask(task.task_id);
      setVerification(v);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Verification failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleApprove() {
    if (!task) return;
    setError(null);
    setBusy("Recording human approval & audit log...");
    try {
      const a = await codeforgeApi.approveTask(task.task_id, createDraftPr, branch, approverNote);
      setApproval(a);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-200">
      {/* Top Navbar */}
      <header className="border-b border-slate-800/80 bg-[#0d1320]/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/15 ring-1 ring-emerald-400/40">
              <Cpu className="h-5 w-5 text-emerald-400" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white">CODEFORGE X</h1>
              <p className="text-xs text-slate-400">Autonomous Software Engineering Infrastructure</p>
            </div>
          </div>

          <nav className="flex items-center gap-2 rounded-lg bg-slate-900/90 p-1 ring-1 ring-slate-800">
            {(
              [
                ["repo", "1. Repo & RKG", Search],
                ["patch", "2. Groq Patch", Terminal],
                ["verify", "3. Verify & PR", ShieldCheck],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`flex items-center gap-2 rounded-md px-3.5 py-1.5 text-sm font-medium transition ${
                  tab === id
                    ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2 rounded-full bg-slate-900 px-3 py-1 text-xs ring-1 ring-slate-800">
            <span
              className={`h-2 w-2 rounded-full ${
                healthOk ? "bg-emerald-400" : healthOk === false ? "bg-rose-400" : "bg-amber-400"
              }`}
            />
            {healthOk ? "Engine Online" : healthOk === false ? "API Offline" : "Checking..."}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-6 space-y-6">
        {busy && (
          <div className="flex items-center gap-3 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
            <Activity className="h-4 w-4 animate-spin" />
            {busy}
          </div>
        )}

        {error && (
          <div className="flex items-center gap-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
        )}

        {/* TAB 1: REPO & RKG */}
        {tab === "repo" && (
          <div className="grid gap-6 lg:grid-cols-12">
            <section className="lg:col-span-5 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
                <GitBranch className="h-4 w-4 text-emerald-400" />
                Untrusted Repository Ingestion
              </h2>
              <div className="space-y-3">
                <input
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  placeholder="Repository Name"
                />
                <input
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  placeholder="https://github.com/owner/repo.git"
                />
                <input
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  placeholder="Branch (e.g. main)"
                />
                <button
                  onClick={handleIngest}
                  disabled={!!busy}
                  className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  <Play className="h-4 w-4" />
                  Ingest & Index with Tree-sitter
                </button>
              </div>

              {snapshot && (
                <div className="mt-4 space-y-2 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs">
                  <div className="flex justify-between">
                    <span className="text-slate-400">Snapshot ID</span>
                    <span className="font-mono text-emerald-300">{snapshot.snapshot_id.slice(0, 12)}...</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Files / Bytes</span>
                    <span>
                      {snapshot.file_count} files ({(snapshot.total_bytes / 1024).toFixed(1)} KB)
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Secret Scan Findings</span>
                    <span className="text-emerald-400">{snapshot.secret_findings_count}</span>
                  </div>
                </div>
              )}
            </section>

            <section className="lg:col-span-7 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
                <Search className="h-4 w-4 text-cyan-400" />
                Repository Knowledge Graph (RKG) Retrieval
              </h2>
              <div className="flex gap-2">
                <input
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-cyan-500 focus:outline-none"
                  value={rkgQuery}
                  onChange={(e) => setRkgQuery(e.target.value)}
                  placeholder="Query symbols, bugs, or classes..."
                />
                <button
                  onClick={handleQueryRkg}
                  disabled={!snapshot || !!busy}
                  className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
                >
                  Query RKG
                </button>
              </div>

              {rkgResult && (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2 text-xs">
                    <span className="rounded bg-slate-800 px-2.5 py-1 text-slate-300">
                      Chunks: {rkgResult.chunks.length}
                    </span>
                    <span className="rounded bg-slate-800 px-2.5 py-1 text-cyan-300">
                      Impacted Tests: {rkgResult.impacted_tests.length}
                    </span>
                    <span className="rounded bg-slate-800 px-2.5 py-1 text-emerald-300">
                      Tokens: {rkgResult.total_tokens}
                    </span>
                  </div>
                  <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                    {rkgResult.chunks.map((c, idx) => (
                      <div key={idx} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                        <div className="mb-1 flex items-center justify-between text-xs">
                          <span className="font-mono text-cyan-300">{c.symbol_fqn}</span>
                          <span className="text-slate-500">
                            {c.file_path}:{c.start_line}-{c.end_line} (score {c.score})
                          </span>
                        </div>
                        <pre className="overflow-x-auto text-xs text-slate-300">{c.content.slice(0, 400)}</pre>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          </div>
        )}

        {/* TAB 2: GROQ PATCH */}
        {tab === "patch" && (
          <div className="grid gap-6 lg:grid-cols-12">
            <section className="lg:col-span-5 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                Autonomous Issue-to-Patch (Groq)
              </h2>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                value={issueTitle}
                onChange={(e) => setIssueTitle(e.target.value)}
                placeholder="Issue Title"
              />
              <textarea
                rows={5}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                value={issueBody}
                onChange={(e) => setIssueBody(e.target.value)}
                placeholder="Describe the bug or feature..."
              />
              <button
                onClick={handleRunTask}
                disabled={!snapshot || !!busy}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
              >
                <Play className="h-4 w-4" />
                {snapshot ? "Diagnose & Generate Patch" : "Ingest a Repo First (Tab 1)"}
              </button>

              {events.length > 0 && (
                <div className="space-y-1.5 pt-2">
                  <p className="text-xs font-semibold uppercase text-slate-400">Event Timeline</p>
                  {events.map((ev) => (
                    <div
                      key={ev.seq}
                      className="flex items-center justify-between rounded bg-slate-950 px-3 py-1.5 text-xs"
                    >
                      <span className="font-mono text-emerald-300">
                        #{ev.seq} {ev.event_type}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="lg:col-span-7 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                  Diagnosis & Validated Unified Diff
                </h2>
                {task && (
                  <span className="rounded-full bg-emerald-500/15 px-3 py-0.5 text-xs font-medium text-emerald-300">
                    {task.state} • {task.total_tokens} tokens
                  </span>
                )}
              </div>

              {task?.diagnosis_summary && (
                <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300 whitespace-pre-wrap">
                  {task.diagnosis_summary}
                </div>
              )}

              {task?.patch_diff && (
                <pre className="max-h-96 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-4 font-mono text-xs leading-relaxed">
                  {task.patch_diff.split("\n").map((line, i) => (
                    <div
                      key={i}
                      className={
                        line.startsWith("+") && !line.startsWith("+++")
                          ? "bg-emerald-500/15 text-emerald-300"
                          : line.startsWith("-") && !line.startsWith("---")
                            ? "bg-rose-500/15 text-rose-300"
                            : "text-slate-400"
                      }
                    >
                      {line}
                    </div>
                  ))}
                </pre>
              )}
            </section>
          </div>
        )}

        {/* TAB 3: VERIFY & APPROVE */}
        {tab === "verify" && (
          <div className="grid gap-6 lg:grid-cols-12">
            <section className="lg:col-span-6 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
                Sandboxed Verification & Patch Confidence
              </h2>
              <button
                onClick={handleVerify}
                disabled={!task?.patch_diff || !!busy}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
              >
                <ShieldCheck className="h-4 w-4" />
                {task?.patch_diff ? "Run Docker Tests & Semgrep SARIF" : "Generate a Patch First (Tab 2)"}
              </button>

              {verification && (
                <div className="space-y-3 rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Overall Confidence</span>
                    <span
                      className={`font-bold ${
                        verification.confidence.passed_gate ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {(verification.confidence.total * 100).toFixed(1)}% (
                      {verification.confidence.passed_gate ? "GATE PASSED" : "BLOCKED"})
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
                    <div>Tests Passed: {verification.tests_passed}/{verification.tests_selected}</div>
                    <div>Semgrep Blocking: {verification.semgrep_blocking_count}</div>
                  </div>
                </div>
              )}
            </section>

            <section className="lg:col-span-6 space-y-4 rounded-xl border border-slate-800 bg-[#0e1525] p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
                <GitPullRequest className="h-4 w-4 text-emerald-400" />
                Human-in-the-Loop Approval Gate
              </h2>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:border-emerald-500 focus:outline-none"
                value={approverNote}
                onChange={(e) => setApproverNote(e.target.value)}
                placeholder="Approver Note"
              />
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={createDraftPr}
                  onChange={(e) => setCreateDraftPr(e.target.checked)}
                />
                Create GitHub Draft PR (requires GITHUB_TOKEN in .env)
              </label>
              <button
                onClick={handleApprove}
                disabled={!verification?.confidence.passed_gate || !!busy}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
              >
                <CheckCircle2 className="h-4 w-4" />
                Approve & Record Audit Trail
              </button>

              {approval && (
                <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200 space-y-1">
                  <div>State: {approval.state}</div>
                  <div>Branch: {approval.branch}</div>
                  <div>Audit ID: {approval.audit_id}</div>
                  {approval.pr_url && <div>PR: {approval.pr_url}</div>}
                </div>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
