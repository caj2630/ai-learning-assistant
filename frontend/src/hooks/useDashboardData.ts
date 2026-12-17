import { useMemo } from 'react'
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fetchWeather } from '../api'
import type { Dashboard, Exam, Plan, PlanTask, Recommendation } from '../types'

export interface TodayTask extends PlanTask {
  exam_name: string
}

/** 今日任务排序：未完成在前，其次按 position，再按 id 稳定排序。 */
function sortTodayTasks(tasks: TodayTask[]): TodayTask[] {
  return [...tasks].sort((a, b) => {
    const aDone = a.status === 'done' ? 1 : 0
    const bDone = b.status === 'done' ? 1 : 0
    if (aDone !== bDone) return aDone - bDone
    if (a.position !== b.position) return a.position - b.position
    return a.id - b.id
  })
}

export function useDashboardData() {
  const queryClient = useQueryClient()

  const dashboardQuery = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<Dashboard>('/api/dashboard/summary'),
  })

  const examsQuery = useQuery({
    queryKey: ['exams'],
    queryFn: () => api<Exam[]>('/api/exams'),
  })

  const exams = useMemo(() => examsQuery.data ?? [], [examsQuery.data])

  const planQueries = useQueries({
    queries: exams.map((exam) => ({
      queryKey: ['plan', exam.id],
      queryFn: () => api<Plan>(`/api/exams/${exam.id}/plan`),
    })),
  })

  const recommendationQuery = useQuery({
    queryKey: ['recommendations', 'today'],
    queryFn: () => api<Recommendation>('/api/recommendations/today'),
  })

  // 天气为增强信息，独立查询：失败或加载中均不阻塞看板主数据。
  // staleTime 与后端缓存 TTL 对齐，避免短时间内重复请求。
  const weatherQuery = useQuery({
    queryKey: ['weather'],
    queryFn: fetchWeather,
    staleTime: 10 * 60 * 1000,
    retry: 1,
  })

  // 「今天」由后端按用户时区判定，前端不持有时区逻辑：
  // trend 是 today-6 … today，末项即后端认定的今天。
  const today = dashboardQuery.data?.trend.at(-1)?.date ?? null

  const todayTasks = useMemo(() => {
    if (!today) return []
    const collected: TodayTask[] = []
    planQueries.forEach((query, index) => {
      const exam = exams[index]
      if (!query.data || !exam) return
      query.data.tasks.forEach((task) => {
        if (task.scheduled_date === today) {
          collected.push({ ...task, exam_name: exam.name })
        }
      })
    })
    return sortTodayTasks(collected)
  }, [today, planQueries, exams])

  const plansLoading = planQueries.some((query) => query.isLoading)
  const plansError = planQueries.find((query) => query.error)?.error ?? null

  const totalCompleted = useMemo(
    () => (dashboardQuery.data?.subjects ?? []).reduce((sum, s) => sum + s.completed, 0),
    [dashboardQuery.data],
  )

  const refreshAll = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      queryClient.invalidateQueries({ queryKey: ['plan'] }),
      queryClient.invalidateQueries({ queryKey: ['logs'] }),
      queryClient.invalidateQueries({ queryKey: ['recommendations'] }),
    ])

  const toggleTask = useMutation({
    mutationFn: ({ taskId, completed }: { taskId: number; completed: boolean }) =>
      api('/api/logs', {
        method: 'POST',
        body: JSON.stringify({ task_id: taskId, completed }),
      }),
    onSuccess: refreshAll,
  })

  const addTodayTask = useMutation({
    mutationFn: ({ examId, title, position }: { examId: number; title: string; position: number }) =>
      api<PlanTask>(`/api/exams/${examId}/plan/tasks`, {
        method: 'POST',
        body: JSON.stringify({
          scheduled_date: today,
          title,
          est_minutes: 30,
          position,
        }),
      }),
    onSuccess: refreshAll,
  })

  const adoptRecommendation = useMutation({
    mutationFn: ({ recId, taskId }: { recId: number; taskId: number }) =>
      api(`/api/recommendations/${recId}/adopt`, {
        method: 'POST',
        body: JSON.stringify({ task_id: taskId }),
      }),
    onSuccess: refreshAll,
  })

  return {
    dashboard: dashboardQuery.data,
    dashboardError: dashboardQuery.error,
    isDashboardLoading: dashboardQuery.isLoading,
    exams,
    examsError: examsQuery.error,
    today,
    todayTasks,
    isTodayTasksLoading: examsQuery.isLoading || plansLoading,
    todayTasksError: plansError,
    totalCompleted,
    recommendation: recommendationQuery.data,
    recommendationError: recommendationQuery.error,
    isRecommendationLoading: recommendationQuery.isLoading,
    weather: weatherQuery.data,
    toggleTask,
    addTodayTask,
    adoptRecommendation,
  }
}
