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

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  generated_by: 'llm' | 'rules'
  created_at: string
}

export interface ChatReply {
  user_message: ChatMessage
  assistant_message: ChatMessage
}

export interface Settings {
  email: string
  timezone: string
  created_at: string
  reminder_enabled: boolean
  reminder_time: string
  llm_configured: boolean
}
