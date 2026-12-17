import { useAuth } from '../auth'
import { ErrorText, Loading } from '../components/ui'
import { useDashboardData } from '../hooks/useDashboardData'
import { GreetingCard } from '../components/dashboard/GreetingCard'
import { MetricTiles } from '../components/dashboard/MetricTiles'
import { TodayTasksCard } from '../components/dashboard/TodayTasksCard'
import { AiAdviceCard } from '../components/dashboard/AiAdviceCard'
import { TrendCard } from '../components/dashboard/TrendCard'
import { ChatEntryCard } from '../components/dashboard/ChatEntryCard'
import { ExamGoalsCard } from '../components/dashboard/ExamGoalsCard'
import { StudyCalendarCard } from '../components/dashboard/StudyCalendarCard'
import { RemindersCard } from '../components/dashboard/RemindersCard'
import { SubjectProgressCard } from '../components/dashboard/SubjectProgressCard'
import { OnboardingCard } from '../components/dashboard/OnboardingCard'

export function DashboardPage() {
  const { user } = useAuth()
  const {
    dashboard,
    dashboardError,
    isDashboardLoading,
    exams,
    today,
    todayTasks,
    isTodayTasksLoading,
    todayTasksError,
    totalCompleted,
    recommendation,
    recommendationError,
    isRecommendationLoading,
    weather,
    toggleTask,
    addTodayTask,
    adoptRecommendation,
  } = useDashboardData()

  const displayName = (user?.email ?? '').split('@')[0] || '同学'

  if (isDashboardLoading) return <Loading />

  return (
    <div className="space-y-4">
      <ErrorText error={dashboardError} />

      {exams.length === 0 && <OnboardingCard />}

      <div className="flex flex-col gap-4 xl:flex-row">
        {/* 中间主区：双列卡片 */}
        <div className="min-w-0 flex-1 space-y-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <GreetingCard displayName={displayName} today={dashboard?.today} weather={weather} />
            <MetricTiles
              weekMinutes={dashboard?.week_minutes ?? 0}
              streakDays={dashboard?.streak_days ?? 0}
              totalCompleted={totalCompleted}
              completionRate={dashboard?.completion_rate ?? 0}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <TodayTasksCard
              tasks={todayTasks}
              exams={exams}
              isLoading={isTodayTasksLoading}
              error={todayTasksError}
              isToggling={toggleTask.isPending}
              isAdding={addTodayTask.isPending}
              onToggle={(taskId, completed) => toggleTask.mutate({ taskId, completed })}
              onAdd={(title) => {
                const exam = exams[0]
                if (!exam || !today) return
                addTodayTask.mutate({ examId: exam.id, title, position: todayTasks.length })
              }}
            />
            <AiAdviceCard
              recommendation={recommendation}
              isLoading={isRecommendationLoading}
              error={recommendationError}
              isAdopting={adoptRecommendation.isPending}
              onAdopt={(recId, taskId) => adoptRecommendation.mutate({ recId, taskId })}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <TrendCard trend={dashboard?.trend ?? []} />
            <ChatEntryCard />
          </div>

          <SubjectProgressCard subjects={dashboard?.subjects ?? []} />
        </div>

        {/* 右侧窄栏 */}
        <div className="w-full shrink-0 space-y-4 xl:w-72">
          <ExamGoalsCard exams={exams} today={today} />
          <StudyCalendarCard today={today} />
          <RemindersCard />
        </div>
      </div>
    </div>
  )
}
