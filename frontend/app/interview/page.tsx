"use client";

import { useEffect, useState } from "react";
import { Send, CheckCircle2, AlertCircle, RefreshCw, Briefcase, Award } from "lucide-react";
import {
  fetchInterviewQuestions,
  evaluateInterviewAnswer,
  fetchInterviewSession,
  fetchJobById,
  InterviewQuestion,
  InterviewEvaluation,
} from "@/lib/api";

export default function InterviewPage() {
  const [questions, setQuestions] = useState<InterviewQuestion[]>([]);
  const [activeQuestionIndex, setActiveQuestionIndex] = useState<number>(0);
  const [answer, setAnswer] = useState<string>("");
  const [evaluating, setEvaluating] = useState<boolean>(false);
  const [evaluation, setEvaluation] = useState<InterviewEvaluation | null>(null);
  const [overallReadiness, setOverallReadiness] = useState<number | null>(null);
  const [targetLabel, setTargetLabel] = useState<string>("Target Engineering Role");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlJobId = params.get("jobId") || undefined;
    if (urlJobId) {
      fetchJobById(urlJobId)
        .then((job) => setTargetLabel(`${job.title} — ${job.company}`))
        .catch(() => {});
    }
    loadQuestions(urlJobId);
  }, []);

  const loadQuestions = async (jobId?: string) => {
    try {
      const qs = await fetchInterviewQuestions("default-session", jobId);
      setQuestions(qs);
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

  const handleEvaluate = async () => {
    if (!answer.trim() || questions.length === 0) return;
    setEvaluating(true);
    try {
      const current = questions[activeQuestionIndex];
      const res = await evaluateInterviewAnswer(current.id, answer, {
        sessionId: "default-session",
        questionText: current.question,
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

  const currentQ = questions[activeQuestionIndex];

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200 mb-2">
            <span>Interview Practice</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Interview Question Practice & Evaluation
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Rehearse behavioral and technical questions, evaluated against the STAR framework (Situation, Task, Action, Result).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white border border-slate-200 text-xs text-slate-700 shadow-xs">
            <Briefcase className="w-3.5 h-3.5 text-slate-500" />
            <span className="font-medium truncate max-w-[220px]">{targetLabel}</span>
          </div>
          {overallReadiness !== null && (
            <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-semibold">
              <Award className="w-3.5 h-3.5 text-emerald-600" />
              <span>Session Readiness: {overallReadiness}/100</span>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Questions selector */}
        <div className="space-y-4">
          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Practice Question Bank</h2>
            <div className="space-y-2">
              {questions.map((q, idx) => (
                <button
                  key={q.id}
                  onClick={() => {
                    setActiveQuestionIndex(idx);
                    setEvaluation(null);
                    setAnswer("");
                  }}
                  className={`w-full text-left p-3 rounded-lg border text-xs transition-all ${
                    activeQuestionIndex === idx
                      ? "bg-blue-50/70 border-blue-300 text-blue-900 shadow-xs"
                      : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-semibold text-slate-900">Question {idx + 1}</span>
                    <span className="text-[10px] text-slate-500 font-medium capitalize">{q.category}</span>
                  </div>
                  <p className="line-clamp-2 text-slate-600">{q.question}</p>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Interaction Box & Evaluation */}
        <div className="lg:col-span-2 space-y-5">
          {currentQ && (
            <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Target Competency: {currentQ.expected_competency}
                </span>
                <span className="px-2 py-0.5 rounded text-[11px] bg-slate-100 text-slate-600 border border-slate-200 font-medium capitalize">
                  {currentQ.category}
                </span>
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

              {/* Text Answer Input */}
              <div className="space-y-3 pt-1">
                <textarea
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder="Type your response here. Focus on the situation, the action you personally took, and the measured result..."
                  className="w-full min-h-[140px] p-3.5 rounded-lg bg-slate-50/50 border border-slate-200 text-slate-900 text-sm leading-relaxed focus:outline-none focus:bg-white focus:border-slate-400 transition-colors resize-y"
                />

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <span className="text-xs text-slate-500">
                    Tip: Highlight specific percentages, latency numbers, or delivery milestones.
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
                  <h3 className="text-base font-bold text-slate-900">STAR Rubric Feedback</h3>
                  <p className="text-xs text-slate-500 mt-0.5">Assessment of your response structure and impact</p>
                </div>
                <div className="text-right">
                  <p className="text-2xl font-bold text-slate-900">{evaluation.score} / 100</p>
                  <p className="text-[10px] uppercase font-medium text-slate-500">Readiness</p>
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
                    Reference Structure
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
