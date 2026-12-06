"use client";

import { useEffect, useState } from "react";
import {
  PenTool,
  ShieldCheck,
  AlertTriangle,
  Copy,
  Download,
  RefreshCw,
  Check,
  Briefcase,
  MessageSquare,
} from "lucide-react";
import {
  generateCoverLetter,
  verifyCoverLetter,
  fetchJobById,
  CoverLetterResult,
  CoverLetterVerifyResult,
} from "@/lib/api";

export default function CoverLetterPage() {
  const [tone, setTone] = useState<string>("professional");
  const [jobId, setJobId] = useState<string | undefined>(undefined);
  const [targetLabel, setTargetLabel] = useState<string>("Active Target Role");
  const [customJD, setCustomJD] = useState<string>("");
  const [showCustomJD, setShowCustomJD] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(false);
  const [verifying, setVerifying] = useState<boolean>(false);
  const [result, setResult] = useState<CoverLetterResult | null>(null);
  const [verifyResult, setVerifyResult] = useState<CoverLetterVerifyResult | null>(null);
  const [copied, setCopied] = useState<boolean>(false);
  const [copiedQAIdx, setCopiedQAIdx] = useState<number | null>(null);
  const [content, setContent] = useState<string>("");
  const [activeTab, setActiveTab] = useState<"letter" | "qa">("letter");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlJobId = params.get("jobId") || undefined;
    if (urlJobId) {
      setJobId(urlJobId);
      fetchJobById(urlJobId)
        .then((job) => setTargetLabel(`${job.title} — ${job.company}`))
        .catch(() => {});
    }
  }, []);

  const handleGenerate = async () => {
    setLoading(true);
    setVerifyResult(null);
    try {
      const data = await generateCoverLetter(tone, {
        sessionId: "default-session",
        jobId,
        customJobDescription: customJD.trim() || undefined,
      });
      setResult(data);
      setContent(data.content);
      if (data.target_role) {
        setTargetLabel(
          data.target_company ? `${data.target_role} — ${data.target_company}` : data.target_role
        );
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleVerify = async () => {
    if (!content.trim()) return;
    setVerifying(true);
    try {
      const res = await verifyCoverLetter(content, { sessionId: "default-session", jobId });
      setVerifyResult(res);
    } catch (err) {
      console.error(err);
    } finally {
      setVerifying(false);
    }
  };

  const handleCopy = () => {
    if (content) {
      navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleDownload = () => {
    if (!content) return;
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "cover_letter.txt";
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleCopyQA = (text: string, idx: number) => {
    navigator.clipboard.writeText(text);
    setCopiedQAIdx(idx);
    setTimeout(() => setCopiedQAIdx(null), 2000);
  };

  const guardrailPassed = verifyResult
    ? verifyResult.guardrail_check_passed
    : result?.guardrail_check_passed ?? true;

  const flaggedItems = verifyResult
    ? verifyResult.flagged_inconsistencies
    : result?.flagged_inconsistencies ?? [];

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200 mb-2">
            <span>Cover Letter & Screening Q&A</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Tailored Application Materials
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Draft role-specific cover letters and screening answers grounded in your verified resume facts.
          </p>
        </div>

        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white border border-slate-200 text-xs text-slate-700 shadow-xs">
          <Briefcase className="w-3.5 h-3.5 text-slate-500" />
          <span className="font-medium truncate max-w-[260px]">{targetLabel}</span>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Controls */}
        <div className="space-y-5">
          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs space-y-4">
            <h2 className="text-sm font-semibold text-slate-900">Tone & Format</h2>
            <div className="space-y-2">
              {[
                { id: "professional", label: "Professional", desc: "Balanced and formal, emphasizing outcomes and metrics." },
                { id: "enthusiastic", label: "Engaged", desc: "Expresses strong interest in company mission and tech stack." },
                { id: "concise", label: "Concise", desc: "Short, bullet-oriented structure for quick reading." },
              ].map((t) => (
                <button
                  key={t.id}
                  onClick={() => setTone(t.id)}
                  className={`w-full text-left px-3.5 py-2.5 rounded-lg border text-xs font-medium transition-all ${
                    tone === t.id
                      ? "bg-blue-50/70 border-blue-300 text-blue-900 shadow-xs"
                      : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <p className="font-semibold text-slate-900">{t.label}</p>
                  <p className="text-[11px] text-slate-500 mt-0.5">{t.desc}</p>
                </button>
              ))}
            </div>

            <div>
              <button
                type="button"
                onClick={() => setShowCustomJD(!showCustomJD)}
                className="text-xs font-medium text-blue-600 hover:text-blue-800"
              >
                {showCustomJD ? "− Hide custom job description" : "+ Paste custom job description"}
              </button>
              {showCustomJD && (
                <textarea
                  value={customJD}
                  onChange={(e) => setCustomJD(e.target.value)}
                  placeholder="Optional: paste a job description to override the selected target role..."
                  className="mt-2 w-full min-h-[90px] p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:outline-none focus:bg-white focus:border-slate-400"
                />
              )}
            </div>

            <button
              onClick={handleGenerate}
              disabled={loading}
              className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-medium text-xs transition-colors shadow-xs disabled:opacity-50"
            >
              {loading ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Drafting Materials...</span>
                </>
              ) : (
                <>
                  <PenTool className="w-3.5 h-3.5" />
                  <span>Generate Letter & Q&A</span>
                </>
              )}
            </button>
          </div>

          {/* Guardrail Status Card */}
          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                {guardrailPassed ? (
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-600" />
                )}
                <span>Fact-Check Guardrail</span>
              </h3>
              {content && (
                <button
                  onClick={handleVerify}
                  disabled={verifying}
                  className="text-[11px] font-medium text-blue-600 hover:text-blue-800 disabled:opacity-50"
                >
                  {verifying ? "Checking..." : "Re-verify edits"}
                </button>
              )}
            </div>

            <p className="text-xs text-slate-600 leading-relaxed">
              Every metric, employer name, and years-of-experience claim is cross-checked against your parsed resume.
            </p>

            {guardrailPassed ? (
              <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-[11px] text-emerald-800 font-medium">
                ✓ All claims verified against resume history
              </div>
            ) : (
              <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-900 space-y-1">
                <p className="font-semibold">Flagged inconsistencies ({flaggedItems.length}):</p>
                <ul className="space-y-1 list-disc pl-4">
                  {flaggedItems.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {result && result.matched_qualifications.length > 0 && (
              <div className="pt-2 border-t border-slate-100 space-y-1.5">
                <p className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Grounded Qualifications Used
                </p>
                <ul className="space-y-1 text-[11px] text-slate-600">
                  {result.matched_qualifications.map((q, idx) => (
                    <li key={idx} className="flex items-start gap-1.5">
                      <span className="text-emerald-600 font-bold">•</span>
                      <span>{q}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>

        {/* Right Area: Letter Editor & Screening Q&A Tabs */}
        <div className="lg:col-span-2 bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-4 flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-100">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setActiveTab("letter")}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  activeTab === "letter"
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
                }`}
              >
                Cover Letter Draft
              </button>
              <button
                onClick={() => setActiveTab("qa")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  activeTab === "qa"
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
                }`}
              >
                <MessageSquare className="w-3.5 h-3.5" />
                <span>Screening Q&A ({result?.screening_qa?.length || 0})</span>
              </button>
            </div>

            {activeTab === "letter" && content && (
              <div className="flex items-center gap-2">
                <span className="text-xs text-slate-500 mr-1">
                  {content.trim().split(/\s+/).length} words
                </span>
                <button
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 border border-slate-300 transition-colors shadow-xs"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5 text-slate-500" />}
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
                <button
                  onClick={handleDownload}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 border border-slate-300 transition-colors shadow-xs"
                >
                  <Download className="w-3.5 h-3.5 text-slate-500" />
                  <span>Download .txt</span>
                </button>
              </div>
            )}
          </div>

          {activeTab === "letter" ? (
            <textarea
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Click 'Generate Letter & Q&A' on the left to create a draft tailored to your target position."
              className="flex-1 w-full min-h-[420px] p-4 rounded-lg bg-slate-50/50 border border-slate-200 text-slate-900 font-sans text-sm leading-relaxed focus:outline-none focus:bg-white focus:border-slate-400 transition-colors resize-y"
            />
          ) : (
            <div className="space-y-4">
              {result?.screening_qa && result.screening_qa.length > 0 ? (
                result.screening_qa.map((qa, idx) => (
                  <div key={idx} className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="inline-block px-2 py-0.5 rounded text-[10px] font-medium uppercase bg-white border border-slate-200 text-slate-600 mb-1">
                          {qa.category}
                        </span>
                        <h4 className="text-xs font-semibold text-slate-900">{qa.question}</h4>
                      </div>
                      <button
                        onClick={() => handleCopyQA(qa.suggested_answer, idx)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white hover:bg-slate-100 text-[11px] font-medium text-slate-700 border border-slate-200 shrink-0"
                      >
                        {copiedQAIdx === idx ? (
                          <>
                            <Check className="w-3 h-3 text-emerald-600" />
                            <span className="text-emerald-700">Copied</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3 h-3 text-slate-500" />
                            <span>Copy</span>
                          </>
                        )}
                      </button>
                    </div>
                    <p className="text-xs text-slate-700 leading-relaxed bg-white p-3 rounded border border-slate-200">
                      {qa.suggested_answer}
                    </p>
                  </div>
                ))
              ) : (
                <div className="p-10 text-center text-xs text-slate-500">
                  Generate your application materials to view top 5 screening question responses.
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
