"use client";

import { useState } from "react";
import {
  UploadCloud,
  CheckCircle2,
  RefreshCw,
  ArrowRight,
  Copy,
  Check,
  Download,
  ShieldCheck,
  MapPin,
} from "lucide-react";
import {
  startCoPilotWithResume,
  applyWithCoPilot,
  CoPilotStartResponse,
  CoPilotApplyResponse,
} from "@/lib/api";

export default function AutoCoPilotPage() {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [uploading, setUploading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [fileName, setFileName] = useState("");
  const [tone, setTone] = useState("professional");

  const [discovery, setDiscovery] = useState<CoPilotStartResponse | null>(null);
  const [result, setResult] = useState<CoPilotApplyResponse | null>(null);
  const [activeTab, setActiveTab] = useState<"resume" | "letter" | "interview">("resume");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setFileName(file.name);
    setErrorMsg("");
    setUploading(true);
    try {
      const res = await startCoPilotWithResume(file, "default-session");
      setDiscovery(res);
      setStep(2);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to process resume.");
    } finally {
      setUploading(false);
    }
  };

  const handleSelectJobAndRun = async (jobId: string) => {
    setApplying(true);
    setErrorMsg("");
    try {
      const res = await applyWithCoPilot(jobId, tone, "default-session");
      setResult(res);
      setStep(3);
      setActiveTab("resume");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to complete autonomous tailoring.");
    } finally {
      setApplying(false);
    }
  };

  const handleCopy = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const handleDownload = (text: string, filename: string) => {
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200 mb-2">
            <span>Autonomous Orchestrator</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Guided Auto Co-Pilot
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Upload your resume once. Our orchestrator finds matching roles, asks which one you want, tailors your resume, and drafts your cover letter & interview prep automatically.
          </p>
        </div>

        {step > 1 && (
          <button
            onClick={() => {
              setStep(1);
              setDiscovery(null);
              setResult(null);
              setErrorMsg("");
            }}
            className="self-start sm:self-auto px-3.5 py-2 rounded-lg bg-white hover:bg-slate-50 border border-slate-300 text-xs font-medium text-slate-700 shadow-xs"
          >
            Start Over
          </button>
        )}
      </div>

      {/* Progress Stepper */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { num: 1, title: "Upload Resume", desc: "Parse profile & skills" },
          { num: 2, title: "Choose Target Job", desc: "Pick from ranked matches" },
          { num: 3, title: "Tailored Package", desc: "Resume, Letter & Prep" },
        ].map((s) => {
          const isCurrent = step === s.num;
          const isDone = step > s.num;
          return (
            <div
              key={s.num}
              className={`p-3.5 rounded-xl border flex items-center gap-3 ${
                isCurrent
                  ? "bg-white border-slate-900 shadow-xs"
                  : isDone
                  ? "bg-emerald-50/50 border-emerald-200"
                  : "bg-white border-slate-200 opacity-65"
              }`}
            >
              <div
                className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0 ${
                  isDone
                    ? "bg-emerald-600 text-white"
                    : isCurrent
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                {isDone ? <Check className="w-4 h-4" /> : s.num}
              </div>
              <div>
                <p className="text-xs font-semibold text-slate-900">{s.title}</p>
                <p className="text-[11px] text-slate-500">{s.desc}</p>
              </div>
            </div>
          );
        })}
      </div>

      {errorMsg && (
        <div className="p-3.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 font-medium">
          {errorMsg}
        </div>
      )}

      {/* Main Flow */}
      <div className="space-y-6">
          {/* STEP 1: UPLOAD RESUME */}
          {step === 1 && (
            <div className="bg-white p-8 rounded-xl border border-slate-200 shadow-xs space-y-5">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Step 1: Upload Your Resume
                </h2>
                <p className="text-xs text-slate-500 mt-1">
                  As soon as you upload, the orchestrator extracts your skills and searches live + curated job openings.
                </p>
              </div>

              <label className="border-2 border-dashed border-slate-300 hover:border-slate-400 rounded-xl p-10 flex flex-col items-center justify-center text-center cursor-pointer transition-colors bg-slate-50 hover:bg-slate-100/60">
                <input
                  type="file"
                  accept=".pdf,.docx,.txt"
                  className="hidden"
                  onChange={handleFileUpload}
                  disabled={uploading}
                />
                <div className="w-12 h-12 rounded-full bg-white border border-slate-200 flex items-center justify-center mb-3 shadow-xs">
                  {uploading ? (
                    <RefreshCw className="w-5 h-5 text-slate-700 animate-spin" />
                  ) : (
                    <UploadCloud className="w-5 h-5 text-slate-700" />
                  )}
                </div>
                <p className="text-sm font-semibold text-slate-900">
                  {uploading
                    ? `Orchestrator is analyzing ${fileName} & finding jobs...`
                    : "Click to upload your resume (PDF, DOCX, or TXT)"}
                </p>
                <p className="text-xs text-slate-500 mt-1">
                  Your agents will automatically pause next to ask which job you want to apply for.
                </p>
              </label>
            </div>
          )}

          {/* STEP 2: ORCHESTRATOR ASKS WHICH JOB TO APPLY FOR */}
          {step === 2 && discovery && (
            <div className="space-y-4">
              <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    Step 2: Which job would you like to apply for?
                  </h2>
                  <p className="text-xs text-slate-600 mt-0.5">
                    Analyzed <strong>{discovery.candidate_name}</strong> (Baseline ATS: {discovery.resume_score}%). Pick a role below and the orchestrator will tailor your resume & write your cover letter automatically.
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-[11px] font-medium text-slate-500">Letter Tone:</span>
                  <select
                    value={tone}
                    onChange={(e) => setTone(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-xs text-slate-800 font-medium"
                  >
                    <option value="professional">Professional</option>
                    <option value="enthusiastic">Engaged</option>
                    <option value="concise">Concise</option>
                  </select>
                </div>
              </div>

              {applying && (
                <div className="p-4 rounded-xl bg-blue-50 border border-blue-200 text-xs text-blue-900 flex items-center gap-2.5 font-medium">
                  <RefreshCw className="w-4 h-4 text-blue-600 animate-spin" />
                  <span>
                    Orchestrator is tailoring your resume, verifying cover letter facts, and preparing interview questions...
                  </span>
                </div>
              )}

              <div className="space-y-3">
                {discovery.matched_jobs.slice(0, 8).map((item) => (
                  <div
                    key={item.job.id}
                    className="bg-white p-5 rounded-xl border border-slate-200 hover:border-slate-300 shadow-xs space-y-3"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-bold text-slate-900">{item.job.title}</h3>
                          <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">
                            {item.match_percentage}% Match
                          </span>
                        </div>
                        <p className="text-xs font-medium text-slate-600">{item.job.company}</p>
                        <p className="text-[11px] text-slate-500 flex items-center gap-1">
                          <MapPin className="w-3 h-3 text-slate-400" />
                          <span>{item.job.location}</span>
                          {item.job.posted_date && <span className="ml-2">• {item.job.posted_date}</span>}
                        </p>
                      </div>

                      <button
                        onClick={() => handleSelectJobAndRun(item.job.id)}
                        disabled={applying}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium transition-colors shadow-xs disabled:opacity-50 shrink-0"
                      >
                        <span>Apply & Tailor</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <p className="text-xs text-slate-600 line-clamp-2">{item.job.description}</p>

                    <div className="flex flex-wrap gap-1">
                      {item.reasoning.matched_skills.slice(0, 5).map((s, idx) => (
                        <span
                          key={idx}
                          className="px-2 py-0.5 rounded text-[11px] bg-emerald-50 text-emerald-800 border border-emerald-200"
                        >
                          ✓ {s}
                        </span>
                      ))}
                      {item.reasoning.missing_critical_skills.slice(0, 3).map((s, idx) => (
                        <span
                          key={idx}
                          className="px-2 py-0.5 rounded text-[11px] bg-amber-50 text-amber-800 border border-amber-200"
                        >
                          Gap: {s}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* STEP 3: AUTONOMOUSLY GENERATED APPLICATION PACKAGE */}
          {step === 3 && result && (
            <div className="space-y-4">
              {/* Summary Banner */}
              <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      Application Package Ready for {result.selected_job.title}
                    </h2>
                    <p className="text-xs text-slate-500">
                      {result.selected_job.company} • Completed in {result.total_duration_ms}ms
                    </p>
                  </div>
                </div>
                <span className="px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-xs font-semibold text-emerald-800">
                  Tailored ATS Score: {result.tailored_resume.new_ats_score}%
                </span>
              </div>

              {/* Tabs */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
                <div className="px-5 py-3 border-b border-slate-200 flex flex-wrap items-center gap-2 bg-slate-50">
                  <button
                    onClick={() => setActiveTab("resume")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      activeTab === "resume"
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:bg-slate-200/60"
                    }`}
                  >
                    1. Tailored Resume
                  </button>
                  <button
                    onClick={() => setActiveTab("letter")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      activeTab === "letter"
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:bg-slate-200/60"
                    }`}
                  >
                    2. Cover Letter & Q&A
                  </button>
                  <button
                    onClick={() => setActiveTab("interview")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      activeTab === "interview"
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:bg-slate-200/60"
                    }`}
                  >
                    3. Interview Prep ({result.interview_questions.length})
                  </button>
                </div>

                <div className="p-6 space-y-5">
                  {activeTab === "resume" && (
                    <div className="space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-semibold text-slate-900">
                            Updated Resume Tailored for {result.tailored_resume.target_job_title}
                          </h3>
                          <p className="text-xs text-slate-500">
                            Summary aligned, matching skills prioritized, and impact bullets upgraded.
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() =>
                              handleCopy(result.tailored_resume.tailored_resume_text, "resume")
                            }
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-white hover:bg-slate-50 border border-slate-300 text-xs font-medium text-slate-700"
                          >
                            {copiedKey === "resume" ? (
                              <Check className="w-3.5 h-3.5 text-emerald-600" />
                            ) : (
                              <Copy className="w-3.5 h-3.5 text-slate-500" />
                            )}
                            <span>{copiedKey === "resume" ? "Copied" : "Copy"}</span>
                          </button>
                          <button
                            onClick={() =>
                              handleDownload(
                                result.tailored_resume.tailored_resume_text,
                                "tailored_resume.txt"
                              )
                            }
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-slate-900 hover:bg-slate-800 text-xs font-medium text-white"
                          >
                            <Download className="w-3.5 h-3.5" />
                            <span>Download .txt</span>
                          </button>
                        </div>
                      </div>

                      {result.tailored_resume.missing_skills_to_consider.length > 0 && (
                        <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
                          <span className="font-semibold">Skills to consider adding if applicable: </span>
                          {result.tailored_resume.missing_skills_to_consider.join(", ")}
                        </div>
                      )}

                      <pre className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-800 whitespace-pre-wrap font-sans leading-relaxed max-h-[460px] overflow-y-auto">
                        {result.tailored_resume.tailored_resume_text}
                      </pre>
                    </div>
                  )}

                  {activeTab === "letter" && (
                    <div className="space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <ShieldCheck className="w-4 h-4 text-emerald-600" />
                          <span className="text-xs font-semibold text-emerald-800">
                            {result.cover_letter.guardrail_check_passed
                              ? "Fact-Check Guardrail Passed"
                              : "Review Flagged Claims"}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => handleCopy(result.cover_letter.content, "letter")}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-white hover:bg-slate-50 border border-slate-300 text-xs font-medium text-slate-700"
                          >
                            {copiedKey === "letter" ? (
                              <Check className="w-3.5 h-3.5 text-emerald-600" />
                            ) : (
                              <Copy className="w-3.5 h-3.5 text-slate-500" />
                            )}
                            <span>{copiedKey === "letter" ? "Copied" : "Copy"}</span>
                          </button>
                          <button
                            onClick={() =>
                              handleDownload(result.cover_letter.content, "cover_letter.txt")
                            }
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-slate-900 hover:bg-slate-800 text-xs font-medium text-white"
                          >
                            <Download className="w-3.5 h-3.5" />
                            <span>Download .txt</span>
                          </button>
                        </div>
                      </div>

                      <pre className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-800 whitespace-pre-wrap font-sans leading-relaxed">
                        {result.cover_letter.content}
                      </pre>

                      {result.cover_letter.screening_qa && result.cover_letter.screening_qa.length > 0 && (
                        <div className="pt-3 border-t border-slate-200 space-y-3">
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                            Screening Questions Prepared ({result.cover_letter.screening_qa.length})
                          </h4>
                          {result.cover_letter.screening_qa.map((qa, idx) => (
                            <div key={idx} className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                              <p className="text-xs font-semibold text-slate-900">{qa.question}</p>
                              <p className="text-xs text-slate-600 leading-relaxed">{qa.suggested_answer}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {activeTab === "interview" && (
                    <div className="space-y-3">
                      <p className="text-xs text-slate-600">
                        Practice these {result.interview_questions.length} STAR-method questions tailored to{" "}
                        <strong>{result.selected_job.title}</strong>:
                      </p>
                      {result.interview_questions.map((q, idx) => (
                        <div key={q.id} className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-semibold uppercase text-slate-500">
                              Q{idx + 1} • {q.category}
                            </span>
                            <span className="text-[11px] text-slate-500">{q.expected_competency}</span>
                          </div>
                          <p className="text-xs font-semibold text-slate-900">{q.question}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
      </div>
    </div>
  );
}
