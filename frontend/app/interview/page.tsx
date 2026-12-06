"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Send,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Briefcase,
  Award,
  Plus,
  Eye,
  EyeOff,
} from "lucide-react";
import {
  fetchInterviewQuestions,
  evaluateInterviewAnswer,
  fetchInterviewSession,
  fetchJobById,
  fetchJobMatches,
  selectTargetJob,
  InterviewQuestion,
  InterviewEvaluation,
  JobMatchResult,
} from "@/lib/api";

export default function InterviewPage() {
  const [questions, setQuestions] = useState<InterviewQuestion[]>([]);
  const [matchedJobs, setMatchedJobs] = useState<JobMatchResult[]>([]);
  const [activeQuestionId, setActiveQuestionId] = useState<string>("");
  const [roundFilter, setRoundFilter] = useState<"all" | "technical" | "hr">("all");
  const [activeJobId, setActiveJobId] = useState<string | undefined>(undefined);
  const [loadingMore, setLoadingMore] = useState<boolean>(false);
  const [showAnswerMap, setShowAnswerMap] = useState<Record<string, boolean>>({});
  const [answer, setAnswer] = useState<string>("");
  const [evaluating, setEvaluating] = useState<boolean>(false);
  const [evaluation, setEvaluation] = useState<InterviewEvaluation | null>(null);
  const [overallReadiness, setOverallReadiness] = useState<number | null>(null);
  const [targetLabel, setTargetLabel] = useState<string>("Active Target Role");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlJobId = params.get("jobId") || undefined;
    setActiveJobId(urlJobId);
    if (urlJobId) {
      fetchJobById(urlJobId)
        .then((job) => setTargetLabel(`${job.title} — ${job.company}`))
        .catch(() => {});
    }
    fetchJobMatches({ sessionId: "default-session" })
      .then((jobs) => {
        setMatchedJobs(jobs);
        if (!urlJobId && jobs.length > 0) {
          setActiveJobId(jobs[0].job.id);
          setTargetLabel(`${jobs[0].job.title} — ${jobs[0].job.company}`);
        }
      })
      .catch(() => {});
    loadQuestions(urlJobId, 10);
  }, []);

  const handleSelectRoleChange = async (newJobId: string) => {
    setActiveJobId(newJobId);
    setEvaluation(null);
    setAnswer("");
    const chosen = matchedJobs.find((m) => m.job.id === newJobId);
    if (chosen) {
      setTargetLabel(`${chosen.job.title} — ${chosen.job.company}`);
    }
    try {
      await selectTargetJob(newJobId, "default-session");
    } catch {
      // Proceed cleanly to load role-tailored questions
    }
    await loadQuestions(newJobId, 10);
  };

  const loadQuestions = async (jobId?: string, count: number = 10) => {
    try {
      const qs = await fetchInterviewQuestions("default-session", jobId, {
        count,
        roundType: "both",
        append: false,
      });
      setQuestions(qs);
      if (qs.length > 0) {
        setActiveQuestionId(qs[0].id);
      }
      const sess = await fetchInterviewSession("default-session");
      if (sess.overall_readiness_score !== undefined && sess.overall_readiness_score !== null) {
        setOverallReadiness(sess.overall_readiness_score);
      }
      if (!jobId && sess.role_title) {
        setTargetLabel(sess.role_title);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleLoadMore = async (addCount: number) => {
    setLoadingMore(true);
    try {
      const roundParam = roundFilter === "all" ? "both" : roundFilter;
      const updated = await fetchInterviewQuestions("default-session", activeJobId, {
        count: addCount,
        roundType: roundParam,
        append: true,
      });
      setQuestions(updated);
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingMore(false);
    }
  };

  const filteredQuestions = useMemo(() => {
    if (roundFilter === "all") return questions;
    return questions.filter((q) => (q.round_type || "technical") === roundFilter);
  }, [questions, roundFilter]);

  const currentQ =
    filteredQuestions.find((q) => q.id === activeQuestionId) ||
    filteredQuestions[0] ||
    questions[0];

  const handleEvaluate = async () => {
    if (!answer.trim() || !currentQ) return;
    setEvaluating(true);
    try {
      const res = await evaluateInterviewAnswer(currentQ.id, answer, {
        sessionId: "default-session",
        questionText: currentQ.question,
      });
      setEvaluation(res);
      const sess = await fetchInterviewSession("default-session");
      if (sess.overall_readiness_score !== undefined && sess.overall_readiness_score !== null) {
        setOverallReadiness(sess.overall_readiness_score);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setEvaluating(false);
    }
  };

  const getRoundBadge = (roundType?: string) =>
    roundType === "hr"
      ? "bg-purple-50 text-purple-800 border-purple-200"
      : "bg-blue-50 text-blue-800 border-blue-200";

  const getRoundLabel = (roundType?: string) =>
    roundType === "hr" ? "HR Round" : "Tech Round";

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200 mb-2">
            <span>Interview Practice • Tech & HR Rounds</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Interview Question Practice & Evaluation
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Practice Technical and HR round questions tailored to your job & resume, view suggested STAR answers anytime, and generate unlimited additional questions.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {matchedJobs.length > 0 ? (
            <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-xs text-slate-700 shadow-xs">
              <Briefcase className="w-3.5 h-3.5 text-slate-500 shrink-0" />
              <select
                aria-label="Target job role"
                value={activeJobId || matchedJobs[0].job.id}
                onChange={(e) => handleSelectRoleChange(e.target.value)}
                className="bg-transparent font-medium text-slate-800 focus:outline-none max-w-[260px]"
              >
                {matchedJobs.slice(0, 15).map((m, i) => (
                  <option key={m.job.id} value={m.job.id}>
                    #{i + 1} {m.job.title} — {m.job.company} ({m.match_percentage}%)
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white border border-slate-200 text-xs text-slate-700 shadow-xs">
              <Briefcase className="w-3.5 h-3.5 text-slate-500" />
              <span className="font-medium truncate max-w-[220px]">{targetLabel}</span>
            </div>
          )}
          {overallReadiness !== null && (
            <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-semibold">
              <Award className="w-3.5 h-3.5 text-emerald-600" />
              <span>Session Readiness: {overallReadiness}/100</span>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Questions selector + unlimited generator */}
        <div className="space-y-4">
          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Question Bank ({filteredQuestions.length})
              </h2>
              <span className="text-[11px] text-slate-500">Total: {questions.length}</span>
            </div>

            {/* Round Filter Tabs */}
            <div className="grid grid-cols-3 gap-1 p-1 rounded-lg bg-slate-100 border border-slate-200 text-[11px] font-medium">
              {[
                { key: "all", label: "All" },
                { key: "technical", label: "Tech Round" },
                { key: "hr", label: "HR Round" },
              ].map((tab) => (
                <button
                  key={tab.key}
                  onClick={() => setRoundFilter(tab.key as "all" | "technical" | "hr")}
                  className={`py-1 rounded-md transition-colors ${
                    roundFilter === tab.key
                      ? "bg-white text-slate-900 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
              {filteredQuestions.map((q, idx) => (
                <button
                  key={q.id}
                  onClick={() => {
                    setActiveQuestionId(q.id);
                    setEvaluation(null);
                    setAnswer("");
                  }}
                  className={`w-full text-left p-3 rounded-lg border text-xs transition-all ${
                    currentQ?.id === q.id
                      ? "bg-blue-50/70 border-blue-300 text-blue-900 shadow-xs"
                      : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <span className="font-semibold text-slate-900">Q{idx + 1}</span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border ${getRoundBadge(
                        q.round_type
                      )}`}
                    >
                      {getRoundLabel(q.round_type)}
                    </span>
                  </div>
                  <p className="line-clamp-2 text-slate-600">{q.question}</p>
                </button>
              ))}
            </div>

            {/* Generate Unlimited More Questions */}
            <div className="pt-2 border-t border-slate-100 flex items-center gap-2">
              <button
                onClick={() => handleLoadMore(5)}
                disabled={loadingMore}
                className="flex-1 inline-flex items-center justify-center gap-1 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium transition-colors disabled:opacity-50"
              >
                {loadingMore ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Plus className="w-3.5 h-3.5" />
                )}
                <span>+5 More Questions</span>
              </button>
              <button
                onClick={() => handleLoadMore(10)}
                disabled={loadingMore}
                className="inline-flex items-center justify-center gap-1 px-3 py-2 rounded-lg bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 text-xs font-medium transition-colors disabled:opacity-50"
              >
                <span>+10</span>
              </button>
            </div>
          </div>
        </div>

        {/* Right: Interaction Box, Show Answer & Evaluation */}
        <div className="lg:col-span-2 space-y-5">
          {currentQ && (
            <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Target Competency: {currentQ.expected_competency}
                </span>
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] border font-semibold ${getRoundBadge(
                      currentQ.round_type
                    )}`}
                  >
                    {getRoundLabel(currentQ.round_type)}
                  </span>
                  <span className="px-2 py-0.5 rounded text-[11px] bg-slate-100 text-slate-600 border border-slate-200 font-medium capitalize">
                    {currentQ.category.replace("_", " ")}
                  </span>
                </div>
              </div>
              <h2 className="text-base font-bold text-slate-900">{currentQ.question}</h2>

              {/* STAR guidance hint */}
              <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5">
                <p className="text-[11px] font-semibold text-slate-700 uppercase tracking-wider">
                  Recommended STAR Structure:
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-600">
                  {currentQ.sample_star_points.map((pt, i) => (
                    <div key={i} className="flex items-start gap-1.5">
                      <span className="text-slate-400 font-bold">•</span>
                      <span>{pt}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Show / Hide Suggested Answer Toggle */}
              <div className="space-y-2">
                <button
                  type="button"
                  onClick={() =>
                    setShowAnswerMap((prev) => ({
                      ...prev,
                      [currentQ.id]: !prev[currentQ.id],
                    }))
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200/80 text-xs font-medium text-slate-800 border border-slate-200 transition-colors"
                >
                  {showAnswerMap[currentQ.id] ? (
                    <>
                      <EyeOff className="w-3.5 h-3.5 text-slate-600" />
                      <span>Hide Suggested Answer</span>
                    </>
                  ) : (
                    <>
                      <Eye className="w-3.5 h-3.5 text-slate-600" />
                      <span>Show Suggested Answer</span>
                    </>
                  )}
                </button>

                {showAnswerMap[currentQ.id] && (
                  <div className="p-4 rounded-lg bg-emerald-50/70 border border-emerald-200 space-y-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-800">
                      Sample Answer (Grounded in Your Resume & Target Role)
                    </p>
                    <p className="text-xs text-slate-800 leading-relaxed">
                      {currentQ.sample_answer || currentQ.sample_star_points.join(" • ")}
                    </p>
                  </div>
                )}
              </div>

              {/* Text Answer Input */}
              <div className="space-y-3 pt-1">
                <textarea
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder="Try answering in your own words: outline the Situation, your specific Task, concrete Actions taken, and the measured Result..."
                  className="w-full min-h-[140px] p-3.5 rounded-lg bg-slate-50/50 border border-slate-200 text-slate-900 text-sm leading-relaxed focus:outline-none focus:bg-white focus:border-slate-400 transition-colors resize-y"
                />

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <span className="text-xs text-slate-500">
                    Scored accurately on topical relevance to the question, STAR structure, action verbs, and metrics.
                  </span>
                  <button
                    onClick={handleEvaluate}
                    disabled={evaluating || !answer.trim()}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-medium text-xs shadow-xs disabled:opacity-50 transition-colors"
                  >
                    {evaluating ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        <span>Evaluating...</span>
                      </>
                    ) : (
                      <>
                        <Send className="w-3.5 h-3.5" />
                        <span>Evaluate Answer</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Evaluation Result Card */}
          {evaluation && (
            <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-5 animate-in fade-in duration-200">
              <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                <div>
                  <h3 className="text-base font-bold text-slate-900">Semantic & STAR Rubric Feedback</h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Evaluated for question relevance, STAR structure, ownership, and impact
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-2xl font-bold text-slate-900">{evaluation.score} / 100</p>
                  <p className="text-[10px] uppercase font-medium text-slate-500">Accuracy & STAR Score</p>
                </div>
              </div>

              {/* STAR Breakdown */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {Object.entries(evaluation.star_breakdown).map(([key, val]) => (
                  <div key={key} className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-700">{key}</span>
                    <p className="text-xs text-slate-600">{val}</p>
                  </div>
                ))}
              </div>

              {/* Strengths & Improvements */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    <span>Effective Points</span>
                  </p>
                  <ul className="text-xs text-slate-600 space-y-1">
                    {evaluation.strengths.map((s, i) => (
                      <li key={i}>• {s}</li>
                    ))}
                  </ul>
                </div>

                <div className="space-y-2">
                  <p className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                    <AlertCircle className="w-3.5 h-3.5 text-amber-600" />
                    <span>Opportunities to Improve</span>
                  </p>
                  <ul className="text-xs text-slate-600 space-y-1">
                    {evaluation.areas_for_improvement.map((a, i) => (
                      <li key={i}>• {a}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {/* Ideal Pattern & Follow-up */}
              <div className="pt-3 border-t border-slate-100 space-y-3">
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Reference Model Answer
                  </p>
                  <p className="text-xs text-slate-700 leading-relaxed">{evaluation.ideal_response_excerpt}</p>
                </div>

                {evaluation.suggested_follow_up && (
                  <div className="p-3 rounded-lg bg-blue-50/70 border border-blue-200 text-xs text-blue-900">
                    <span className="font-semibold">Interviewer Follow-Up: </span>
                    <span>{evaluation.suggested_follow_up}</span>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
