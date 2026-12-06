const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  timestamp: string;
}

export interface CandidateProfile {
  full_name: string;
  email?: string;
  phone?: string;
  location?: string;
  headline?: string;
  summary?: string;
  skills: Array<{ name: string; category: string; years_experience?: number }>;
  experience: Array<{
    title: string;
    company: string;
    location?: string;
    start_date?: string;
    end_date?: string;
    bullets: string[];
  }>;
  education: Array<{
    institution: string;
    degree: string;
    field_of_study?: string;
    graduation_year?: string;
  }>;
  raw_text?: string;
}

export interface ResumeAnalysisResult {
  profile: CandidateProfile;
  score_breakdown: {
    overall_score: number;
    skills_match: number;
    experience_relevance: number;
    ats_readability: number;
    action_verbs_metric: number;
  };
  key_strengths: string[];
  missing_skills: string[];
  bullet_suggestions: Array<{
    original_bullet: string;
    improved_bullet: string;
    reason: string;
    impact_metric_added: boolean;
  }>;
  ats_feedback: string[];
}

export interface JobDescription {
  id: string;
  title: string;
  company: string;
  location: string;
  description: string;
  requirements: string[];
  salary_range?: string;
  employment_type?: string;
  posted_date?: string;
  apply_url?: string;
}

export interface JobMatchResult {
  job: JobDescription;
  match_percentage: number;
  reasoning: {
    fit_summary: string;
    matched_skills: string[];
    missing_critical_skills: string[];
    potential_challenges: string[];
    tailoring_tips: string[];
  };
}

export interface ScreeningQAItem {
  question: string;
  category: string;
  suggested_answer: string;
  key_points_used: string[];
}

export interface CoverLetterResult {
  content: string;
  tone: string;
  word_count: number;
  matched_qualifications: string[];
  guardrail_check_passed: boolean;
  flagged_inconsistencies: string[];
  target_role?: string;
  target_company?: string;
  screening_qa?: ScreeningQAItem[];
}

export interface CoverLetterVerifyResult {
  guardrail_check_passed: boolean;
  flagged_inconsistencies: string[];
  verified_claims: string[];
}

export interface InterviewQuestion {
  id: string;
  question: string;
  category: string;
  round_type?: string;
  expected_competency: string;
  sample_star_points: string[];
  sample_answer?: string;
}

export interface InterviewEvaluation {
  question_id: string;
  user_answer: string;
  score: number;
  star_breakdown: Record<string, string>;
  strengths: string[];
  areas_for_improvement: string[];
  ideal_response_excerpt: string;
  suggested_follow_up?: string;
}

export interface InterviewSessionState {
  session_id: string;
  role_title: string;
  questions: InterviewQuestion[];
  history: InterviewEvaluation[];
  overall_readiness_score?: number;
}

export interface AgentEvent {
  timestamp: string;
  session_id: string;
  event_type: string;
  message: string;
  data?: Record<string, unknown>;
}

export interface PipelineNodeTrace {
  node_name: string;
  status: string;
  duration_ms: number;
  summary: string;
}

export interface PipelineRunResult {
  session_id: string;
  status: string;
  total_duration_ms: number;
  trace: PipelineNodeTrace[];
  resume_score?: number;
  top_matched_job?: string;
  top_match_percentage?: number;
  cover_letter_word_count?: number;
  guardrail_passed?: boolean;
  interview_questions_count: number;
}

export interface TailoredResumeResult {
  target_job_title: string;
  target_company: string;
  updated_summary: string;
  highlighted_skills: string[];
  missing_skills_to_consider: string[];
  bullet_rewrites: Array<{
    original_bullet: string;
    improved_bullet: string;
    reason: string;
  }>;
  tailored_resume_text: string;
  new_ats_score: number;
}

export interface CoPilotStartResponse {
  session_id: string;
  status: string;
  candidate_name: string;
  resume_score: number;
  matched_jobs: JobMatchResult[];
  trace: PipelineNodeTrace[];
}

export interface CoPilotApplyResponse {
  session_id: string;
  status: string;
  selected_job: JobDescription;
  tailored_resume: TailoredResumeResult;
  cover_letter: CoverLetterResult;
  interview_questions: InterviewQuestion[];
  trace: PipelineNodeTrace[];
  total_duration_ms: number;
}

// API methods
export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/health`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Health check failed with status: ${res.status}`);
  return res.json();
}

export async function fetchSampleAnalysis(): Promise<ResumeAnalysisResult> {
  const res = await fetch(`${API_BASE_URL}/api/resume/sample-analysis`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch sample analysis: ${res.status}`);
  return res.json();
}

export async function uploadResume(
  file: File,
  sessionId: string = "default-session",
  targetJobTitle?: string,
  targetJobDescription?: string,
  targetRequirements?: string[]
): Promise<ResumeAnalysisResult> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("session_id", sessionId);
  if (targetJobTitle) {
    formData.append("target_job_title", targetJobTitle);
  }
  if (targetJobDescription) {
    formData.append("target_job_description", targetJobDescription);
  }
  if (targetRequirements && targetRequirements.length > 0) {
    formData.append("target_requirements", JSON.stringify(targetRequirements));
  }

  const res = await fetch(`${API_BASE_URL}/api/resume/upload`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || `Upload failed with status: ${res.status}`);
  }
  return res.json();
}

export async function analyzeResumeText(payload: {
  sessionId?: string;
  targetJobTitle?: string;
  targetJobDescription?: string;
  targetRequirements?: string[];
  rawResumeText?: string;
}): Promise<ResumeAnalysisResult> {
  const res = await fetch(`${API_BASE_URL}/api/resume/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: payload.sessionId || "default-session",
      target_job_title: payload.targetJobTitle,
      target_job_description: payload.targetJobDescription,
      target_requirements: payload.targetRequirements || [],
      raw_resume_text: payload.rawResumeText,
    }),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || `Analysis failed with status: ${res.status}`);
  }
  return res.json();
}

export async function fetchCandidateProfile(sessionId: string): Promise<CandidateProfile> {
  const res = await fetch(`${API_BASE_URL}/api/resume/profile/${sessionId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch profile: ${res.status}`);
  return res.json();
}

export async function fetchResumeAnalysis(sessionId: string): Promise<ResumeAnalysisResult> {
  const res = await fetch(`${API_BASE_URL}/api/resume/analysis/${sessionId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch analysis: ${res.status}`);
  return res.json();
}

export async function fetchJobMatches(params?: {
  sessionId?: string;
  query?: string;
  location?: string;
  remoteOnly?: boolean;
  minMatch?: number;
}): Promise<JobMatchResult[]> {
  const queryParams = new URLSearchParams();
  queryParams.set("session_id", params?.sessionId || "default-session");
  if (params?.query) queryParams.set("query", params.query);
  if (params?.location) queryParams.set("location", params.location);
  if (params?.remoteOnly) queryParams.set("remote_only", "true");
  if (params?.minMatch !== undefined) queryParams.set("min_match", params.minMatch.toString());

  const res = await fetch(`${API_BASE_URL}/api/jobs/matches?${queryParams.toString()}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch job matches: ${res.status}`);
  return res.json();
}

export async function selectTargetJob(
  jobId: string,
  sessionId: string = "default-session"
): Promise<{ status: string; selected_job: JobDescription }> {
  const res = await fetch(`${API_BASE_URL}/api/jobs/select`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, job_id: jobId }),
  });
  if (!res.ok) throw new Error(`Failed to select target job: ${res.status}`);
  return res.json();
}

export async function fetchJobById(jobId: string): Promise<JobDescription> {
  const res = await fetch(`${API_BASE_URL}/api/jobs/${jobId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch job: ${res.status}`);
  return res.json();
}

export async function generateCoverLetter(
  tone: string = "professional",
  options?: { sessionId?: string; jobId?: string; customJobDescription?: string }
): Promise<CoverLetterResult> {
  const res = await fetch(`${API_BASE_URL}/api/coverletter/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: options?.sessionId || "default-session",
      job_id: options?.jobId || undefined,
      custom_job_description: options?.customJobDescription || undefined,
      tone,
    }),
  });
  if (!res.ok) throw new Error(`Failed to generate cover letter: ${res.status}`);
  return res.json();
}

export async function verifyCoverLetter(
  content: string,
  options?: { sessionId?: string; jobId?: string }
): Promise<CoverLetterVerifyResult> {
  const res = await fetch(`${API_BASE_URL}/api/coverletter/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: options?.sessionId || "default-session",
      content,
      job_id: options?.jobId || undefined,
    }),
  });
  if (!res.ok) throw new Error(`Failed to verify cover letter: ${res.status}`);
  return res.json();
}

export async function fetchInterviewQuestions(
  sessionId: string = "default-session",
  jobId?: string,
  options?: { count?: number; roundType?: "both" | "technical" | "hr"; append?: boolean }
): Promise<InterviewQuestion[]> {
  const params = new URLSearchParams({ session_id: sessionId });
  if (jobId) params.set("job_id", jobId);
  if (options?.count) params.set("count", options.count.toString());
  if (options?.roundType) params.set("round_type", options.roundType);
  if (options?.append) params.set("append", "true");
  const res = await fetch(`${API_BASE_URL}/api/interview/questions?${params.toString()}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch interview questions: ${res.status}`);
  return res.json();
}

export async function evaluateInterviewAnswer(
  questionId: string,
  answer: string,
  options?: { sessionId?: string; questionText?: string }
): Promise<InterviewEvaluation> {
  const res = await fetch(`${API_BASE_URL}/api/interview/evaluate-answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question_id: questionId,
      user_answer: answer,
      session_id: options?.sessionId || "default-session",
      question_text: options?.questionText,
    }),
  });
  if (!res.ok) throw new Error(`Failed to evaluate answer: ${res.status}`);
  return res.json();
}

export async function fetchInterviewSession(sessionId: string = "default-session"): Promise<InterviewSessionState> {
  const res = await fetch(`${API_BASE_URL}/api/interview/session/${sessionId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch interview session: ${res.status}`);
  return res.json();
}

export function subscribeToAgentEvents(sessionId: string, onEvent: (event: AgentEvent) => void): () => void {
  const eventSource = new EventSource(`${API_BASE_URL}/api/stream/agent-events/${sessionId}`);
  
  eventSource.onmessage = (e) => {
    try {
      const data: AgentEvent = JSON.parse(e.data);
      onEvent(data);
    } catch (err) {
      console.error("Failed to parse SSE event:", err);
    }
  };

  eventSource.onerror = (err) => {
    console.error("SSE connection error:", err);
  };

  return () => {
    eventSource.close();
  };
}

export async function runFullPipeline(options?: {
  sessionId?: string;
  targetJobId?: string;
  tone?: string;
  includeCoverLetter?: boolean;
  includeInterview?: boolean;
}): Promise<PipelineRunResult> {
  const res = await fetch(`${API_BASE_URL}/api/pipeline/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: options?.sessionId || "default-session",
      target_job_id: options?.targetJobId || undefined,
      tone: options?.tone || "professional",
      include_cover_letter: options?.includeCoverLetter ?? true,
      include_interview: options?.includeInterview ?? true,
    }),
  });
  if (!res.ok) throw new Error(`Pipeline execution failed: ${res.status}`);
  return res.json();
}

export async function fetchPipelineStatus(
  sessionId: string = "default-session"
): Promise<PipelineRunResult | null> {
  const res = await fetch(`${API_BASE_URL}/api/pipeline/status/${sessionId}`, {
    cache: "no-store",
  });
  if (!res.ok) return null;
  return res.json();
}

export async function startCoPilotWithResume(
  file: File,
  sessionId: string = "default-session"
): Promise<CoPilotStartResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("session_id", sessionId);

  const res = await fetch(`${API_BASE_URL}/api/pipeline/copilot/upload`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to start Co-Pilot: ${res.status}`);
  }
  return res.json();
}

export async function applyWithCoPilot(
  jobId: string,
  tone: string = "professional",
  sessionId: string = "default-session",
  rawResumeText?: string
): Promise<CoPilotApplyResponse> {
  const res = await fetch(`${API_BASE_URL}/api/pipeline/copilot/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      job_id: jobId,
      tone,
      raw_resume_text: rawResumeText || undefined,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to complete Co-Pilot flow: ${res.status}`);
  }
  return res.json();
}
