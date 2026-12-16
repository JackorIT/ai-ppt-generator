import { useState } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ShieldAlert } from 'lucide-react'
import { useAuthStore } from '@/features/auth/store'
import { useUsageSummary, type UsageSummary } from '@/features/stats/api'

const RANGES = [7, 30, 90] as const

const EVENT_LABELS: Record<string, string> = {
  visit: '访问页面',
  outline_generate: '生成大纲',
  deck_generate: '生成页面',
  export: '导出 PPTX',
}

export default function AdminStatsPage() {
  const user = useAuthStore((state) => state.user)
  const [days, setDays] = useState<number>(30)
  const summary = useUsageSummary(days)

  if (user && !user.is_admin) {
    return (
      <div className="mx-auto max-w-2xl px-6 py-20">
        <div className="rounded-2xl border border-line bg-surface p-10 text-center shadow-card">
          <ShieldAlert className="mx-auto size-8 text-ink-muted" />
          <h1 className="mt-4 text-lg font-semibold">无权访问</h1>
          <p className="mt-2 text-sm text-ink-muted">访问统计仅对管理员开放。</p>
        </div>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">访问统计</h1>
          <p className="mt-1.5 text-sm text-ink-muted">线上服务的使用情况，每分钟自动刷新</p>
        </div>
        <div className="flex rounded-xl border border-line bg-surface p-1">
          {RANGES.map((range) => (
            <button
              key={range}
              type="button"
              onClick={() => setDays(range)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                days === range
                  ? 'bg-accent text-white'
                  : 'text-ink-muted hover:bg-surface-soft hover:text-ink'
              }`}
            >
              近 {range} 天
            </button>
          ))}
        </div>
      </div>

      {summary.isPending && (
        <p className="rounded-2xl border border-line bg-surface px-5 py-10 text-center text-sm text-ink-muted">
          正在加载统计数据…
        </p>
      )}

      {summary.isError && (
        <p role="alert" className="rounded-2xl bg-negative/8 px-5 py-4 text-sm text-negative">
          统计加载失败，请确认以管理员账号登录，或稍后重试。
        </p>
      )}

      {summary.data && <Dashboard data={summary.data} />}
    </div>
  )
}

function Dashboard({ data }: { data: UsageSummary }) {
  const cards = [
    { label: '累计访问', value: data.total_visits, hint: '页面打开次数' },
    { label: '独立访客', value: data.unique_visitors, hint: '不同浏览器' },
    { label: '注册用户', value: data.registered_users, hint: '全部账号' },
    { label: '活跃用户', value: data.active_users, hint: '有过访问或操作' },
    { label: '生成大纲', value: data.outline_generations, hint: '发起次数' },
    { label: '生成页面', value: data.deck_generations, hint: '发起次数' },
    { label: '导出 PPTX', value: data.exports, hint: '成功导出' },
  ]

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => (
          <div
            key={card.label}
            className="rounded-2xl border border-line bg-surface p-5 shadow-card"
          >
            <p className="text-xs text-ink-muted">{card.label}</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{card.value}</p>
            <p className="mt-1 text-[11px] text-ink-muted">{card.hint}</p>
          </div>
        ))}
      </div>

      <div className="rounded-2xl border border-line bg-surface p-6 shadow-card">
        <h2 className="text-sm font-semibold">每日趋势（近 {data.days} 天）</h2>
        <div className="mt-5 h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.daily} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e4eaf3" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fontSize: 11, fill: '#7b8598' }}
                tickFormatter={(value: string) => value.slice(5)}
                minTickGap={24}
              />
              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#7b8598' }} />
              <Tooltip />
              <Area
                type="monotone"
                dataKey="visits"
                name="访问"
                stroke="#2f4bff"
                fill="#eaeeff"
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="generations"
                name="生成"
                stroke="#0f9d6a"
                fill="#0f9d6a22"
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="exports"
                name="导出"
                stroke="#b5761a"
                fill="#b5761a22"
                strokeWidth={2}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="rounded-2xl border border-line bg-surface p-6 shadow-card">
        <h2 className="text-sm font-semibold">最近事件</h2>
        {data.recent.length === 0 ? (
          <p className="mt-4 text-sm text-ink-muted">暂无事件</p>
        ) : (
          <ul className="mt-3 divide-y divide-line">
            {data.recent.map((event, index) => (
              <li
                key={`${event.created_at}-${index}`}
                className="flex items-center justify-between gap-4 py-2.5 text-sm"
              >
                <span className="text-ink-soft">
                  {EVENT_LABELS[event.type] ?? event.type}
                  {event.user_email && (
                    <span className="ml-2 text-xs text-ink-muted">{event.user_email}</span>
                  )}
                </span>
                <span className="shrink-0 text-xs text-ink-muted">
                  {new Date(event.created_at).toLocaleString('zh-CN', { hour12: false })}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
