"use client";

import { useEffect, useState } from "react";
import { Play, Terminal, Trash2, RefreshCw, CheckCircle2, Clock } from "lucide-react";
import {
  subscribeToAgentEvents,
  runFullPipeline,
  fetchPipelineStatus,
  AgentEvent,
  PipelineRunResult,
} from "@/lib/api";

export default function ActivityPage() {
  const [events, setEvents] = useState<AgentEvent[]>([
    {
      timestamp: new Date().toISOString(),
      session_id: "default-session",
      event_type: "system_init",
      message: "Agent Orchestration Pipeline initialized. Ready for execution.",
      data: { orchestrator: "StateGraph", nodes_registered: 4 },
    },
  ]);
  const [connected, setConnected] = useState<boolean>(false);
  const [runningPipeline, setRunningPipeline] = useState<boolean>(false);
  const [pipelineResult, setPipelineResult] = useState<PipelineRunResult | null>(null);

  useEffect(() => {
    const unsubscribe = subscribeToAgentEvents("default-session", (event) => {
      setEvents((prev) => [event, ...prev]);
      setConnected(true);
    });

    fetchPipelineStatus("default-session")
      .then((res) => {
        if (res) setPipelineResult(res);
      })
      .catch(() => {});

    return () => unsubscribe();
  }, []);

  const handleRunPipeline = async () => {
    setRunningPipeline(true);
    try {
      const res = await runFullPipeline({ sessionId: "default-session" });
      setPipelineResult(res);
    } catch (err) {
      console.error("Pipeline run failed:", err);
    } finally {
      setRunningPipeline(false);
    }
  };

  const simulateStep = async (type: string, message: string) => {
    try {
      await fetch("http://127.0.0.1:8000/api/stream/test-event/default-session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_type: type,
          message,
          data: { triggered_by: "Manual Test", time: new Date().toLocaleTimeString() },
        }),
      });
    } catch {
      setEvents((prev) => [
        {
          timestamp: new Date().toISOString(),
          session_id: "default-session",
          event_type: type,
          message,
        },
        ...prev,
      ]);
    }
  };

  const getEventBadge = (type: string) => {
    switch (type) {
      case "node_enter":
      case "node_exit":
        return "bg-blue-50 text-blue-700 border-blue-200";
      case "pipeline_started":
      case "pipeline_complete":
        return "bg-slate-900 text-white border-slate-900";
      case "guardrail_check":
        return "bg-emerald-50 text-emerald-700 border-emerald-200";
      case "guardrail_alert":
        return "bg-amber-50 text-amber-800 border-amber-200";
      case "interview_coach":
        return "bg-purple-50 text-purple-700 border-purple-200";
      default:
        return "bg-slate-100 text-slate-700 border-slate-200";
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200 mb-2">
            <span>Orchestration & Observability</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Pipeline Orchestrator & Activity Log
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Run the full 4-agent StateGraph workflow and inspect real-time execution traces and node latencies.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white border border-slate-200 text-xs text-slate-600 shadow-xs font-medium">
            <span className={`w-2 h-2 rounded-full ${connected ? "bg-emerald-500" : "bg-slate-400"}`}></span>
            <span>Stream: {connected ? "Connected" : "Listening..."}</span>
          </div>
          <button
            onClick={handleRunPipeline}
            disabled={runningPipeline}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium transition-colors shadow-xs disabled:opacity-50"
          >
            {runningPipeline ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                <span>Running Pipeline...</span>
              </>
            ) : (
              <>
                <Play className="w-3.5 h-3.5" />
                <span>Run Full Pipeline</span>
              </>
            )}
          </button>
          <button
            onClick={() => setEvents([])}
            className="p-2 rounded-lg bg-white hover:bg-slate-50 text-slate-500 hover:text-slate-800 border border-slate-200 transition-colors shadow-xs"
            title="Clear Feed"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Latest Pipeline Execution Trace */}
      {pipelineResult && (
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Latest StateGraph Run ({pipelineResult.trace.length} nodes completed)
              </h2>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1 font-mono">
                <Clock className="w-3.5 h-3.5 text-slate-400" />
                {pipelineResult.total_duration_ms} ms total
              </span>
              {pipelineResult.top_matched_job && (
                <span className="px-2 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 font-medium">
                  Top Role: {pipelineResult.top_matched_job} ({pipelineResult.top_match_percentage}%)
                </span>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {pipelineResult.trace.map((node, i) => (
              <div key={i} className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-900 font-mono">{node.node_name}</span>
                  <span className="text-[11px] text-slate-500 font-mono">{node.duration_ms}ms</span>
                </div>
                <p className="text-[11px] text-slate-600 leading-relaxed">{node.summary}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Quick Test Event Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-xs flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-500 font-medium flex items-center gap-1.5 mr-2">
          <Play className="w-3.5 h-3.5 text-slate-400" />
          <span>Emit Test Event:</span>
        </span>
        <button
          onClick={() => simulateStep("node_exit", "Resume parsed: 14 technical skills extracted from document stream.")}
          className="px-2.5 py-1 rounded-md bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-medium transition-colors"
        >
          Resume Node
        </button>
        <button
          onClick={() => simulateStep("node_exit", "Semantic match: Generated 94% fit score for Senior AI Engineer.")}
          className="px-2.5 py-1 rounded-md bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-medium transition-colors"
        >
          Job Matcher
        </button>
        <button
          onClick={() => simulateStep("guardrail_check", "Guardrail verification: All factual metrics cross-checked against resume history.")}
          className="px-2.5 py-1 rounded-md bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-medium transition-colors"
        >
          Guardrail Check
        </button>
        <button
          onClick={() => simulateStep("interview_coach", "STAR rubric generated: 87/100 readiness score with feedback tips.")}
          className="px-2.5 py-1 rounded-md bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-medium transition-colors"
        >
          Interview Coach
        </button>
      </div>

      {/* Activity Timeline List */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200 flex items-center justify-between bg-slate-50">
          <span className="text-xs font-medium text-slate-700 flex items-center gap-2">
            <Terminal className="w-3.5 h-3.5 text-slate-500" />
            <span>Event History ({events.length} records)</span>
          </span>
          <span className="text-[11px] text-slate-500">SSE Feed Active</span>
        </div>

        <div className="divide-y divide-slate-100 max-h-[550px] overflow-y-auto">
          {events.map((evt, idx) => (
            <div key={idx} className="p-4 hover:bg-slate-50/70 transition-colors flex items-start gap-3">
              <div className="pt-0.5 shrink-0">
                <span className={`px-2 py-0.5 rounded text-[11px] font-medium border ${getEventBadge(evt.event_type)}`}>
                  {evt.event_type}
                </span>
              </div>
              <div className="flex-1 min-w-0 space-y-1">
                <p className="text-xs text-slate-800 font-medium leading-relaxed">{evt.message}</p>
                <div className="flex items-center gap-3 text-[11px] text-slate-400 font-mono">
                  <span>{new Date(evt.timestamp).toLocaleTimeString()}</span>
                  <span>Session: {evt.session_id}</span>
                </div>

                {evt.data && Object.keys(evt.data).length > 0 && (
                  <pre className="mt-2 p-2 rounded bg-slate-50 border border-slate-200 text-[11px] text-slate-600 font-mono overflow-x-auto">
                    {JSON.stringify(evt.data, null, 2)}
                  </pre>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
