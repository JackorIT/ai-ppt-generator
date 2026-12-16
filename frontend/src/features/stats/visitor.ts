import { reportVisit } from '@/features/stats/api'

const VISITOR_KEY = 'aippt.visitor_id'
const REPORTED_KEY = 'aippt.visit_reported'

function newVisitorId(): string {
  // 线上用 http 公网 IP 访问时不是安全上下文，crypto.randomUUID 可能不存在
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID().replace(/-/g, '')
  }
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}${Math.random()
    .toString(36)
    .slice(2)}`.slice(0, 48)
}

/** 每个浏览器标签页只上报一次；同一个浏览器跨会话算同一个独立访客。 */
export function reportVisitOnce(): void {
  try {
    if (sessionStorage.getItem(REPORTED_KEY)) return
    let visitorId = localStorage.getItem(VISITOR_KEY)
    if (!visitorId) {
      visitorId = newVisitorId()
      localStorage.setItem(VISITOR_KEY, visitorId)
    }
    sessionStorage.setItem(REPORTED_KEY, '1')
    void reportVisit(visitorId).catch(() => {
      sessionStorage.removeItem(REPORTED_KEY)
    })
  } catch {
    // 隐私模式下存储不可用时静默跳过，不影响主流程
  }
}
