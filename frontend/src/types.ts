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

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  generated_by: 'llm' | 'rules'
  citations: Citation[]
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

export interface Settings {
  email: string
  timezone: string
  created_at: string
  reminder_enabled: boolean
  reminder_time: string
  llm_configured: boolean
}
