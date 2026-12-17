export interface User {
  id: number
  email: string
  timezone: string
  created_at: string
}

export interface Exam {
  id: number
  name: string
  exam_date: string
  daily_minutes: number
  created_at: string
}

export interface Chapter {
  id: number
  subject_id: number
  name: string
  position: number
}

export interface Subject {
  id: number
  exam_id: number
  name: string
  position: number
  chapters: Chapter[]
}

export interface ExamDetail extends Exam {
  subjects: Subject[]
}

export interface PlanTask {
  id: number
  exam_id: number
  subject_id: number | null
  chapter_id: number | null
  phase: string
  scheduled_date: string
  title: string
  est_minutes: number
  status: string
  position: number
  skip_count: number
}

export interface Plan {
  exam_id: number
  tasks: PlanTask[]
}

export interface DraftChapter {
  name: string
}

export interface DraftSubject {
  name: string
  chapters: DraftChapter[]
}

export interface DraftTask {
  subject: string
  chapter?: string | null
  phase: string
  day_offset: number
  title: string
  est_minutes: number
}

export interface PlanDraft {
  subjects: DraftSubject[]
  tasks: DraftTask[]
}

export interface StudyLog {
  id: number
  task_id: number | null
  task_title: string | null
  log_date: string
  completed: boolean
  duration_minutes: number | null
  mastery: number | null
  note: string | null
  completed_at: string | null
}

export interface RecommendationItem {
  task_id: number
  title: string
  reason: string
  scheduled_date: string | null
  status: string
}

export interface Recommendation {
  id: number
  for_date: string
  items: RecommendationItem[]
  generated_by: string
}

export interface TodayOverview {
  total: number
  completed: number
  pending: number
  recommendation_count: number
}

export interface Weather {
  city: string
  temperature: number | null
  description: string
  icon: string
  available: boolean
}

export interface SubjectProgress {
  subject_id: number
  name: string
  total: number
  completed: number
  progress: number
}

export interface TrendPoint {
  date: string
  minutes: number
  completed: number
}

export interface Dashboard {
  today: TodayOverview
  streak_days: number
  total_minutes: number
  week_minutes: number
  completion_rate: number
  subjects: SubjectProgress[]
  trend: TrendPoint[]
}

export interface Citation {
  document_id: number
  title: string
  chunk_index: number | null
  score: number | null
  section_index: number | null
  section_heading: string | null
}

export interface ChatConversation {
  id: number
  title: string
  message_count: number
  created_at: string
  updated_at: string
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  generated_by: 'llm' | 'rules'
  citations: Citation[]
  /** Token usage of the reply; null when the provider reported none. */
  prompt_tokens: number | null
  completion_tokens: number | null
  total_tokens: number | null
  created_at: string
}

export interface ChatReply {
  user_message: ChatMessage
  assistant_message: ChatMessage
}

export type ChunkMode = 'auto' | 'parent-child' | 'custom'
export type ChunkPreset = 'fine' | 'standard' | 'coarse'

export interface KnowledgeDocument {
  id: number
  title: string
  source_type: 'upload' | 'paste'
  filename: string | null
  char_count: number
  chunk_count: number
  chunk_mode: ChunkMode
  chunk_preset: ChunkPreset | null
  revision: number
  has_manual_edits: boolean
  created_at: string
}

export interface KnowledgeChunk {
  id: number
  chunk_index: number
  content: string
  char_count: number
  section_index: number | null
  section_heading: string | null
}

export interface KnowledgeSection {
  section_index: number
  section_heading: string | null
  chunks: KnowledgeChunk[]
}

export interface KnowledgeDetail extends KnowledgeDocument {
  chunks: KnowledgeChunk[]
  sections: KnowledgeSection[]
}

export interface KnowledgeSearchHit {
  chunk_id: number
  document_id: number
  title: string
  chunk_index: number
  content: string
  score: number
  section_index: number | null
  section_heading: string | null
}

export interface KnowledgeSearchResult {
  query: string
  hits: KnowledgeSearchHit[]
}

export interface DailyPractice {
  title: string
  body: string
  answer: string | null
  explanation: string | null
  subject_id: number | null
  subject_name: string | null
  generated_by: 'source' | 'llm'
  source_name: string | null
  source_url: string | null
  license: string | null
  references: Citation[]
}

export interface DailyGoal {
  exam_id: number
  goal_name: string
  exam_date: string
  days_left: number
  practice: DailyPractice | null
}

export interface DailyPracticeList {
  date: string
  goals: DailyGoal[]
}

export interface Settings {
  email: string
  timezone: string
  created_at: string
  reminder_enabled: boolean
  reminder_time: string
  llm_configured: boolean
}
