import type { Review, ExtraQuotaInfo } from './types'

export const names = { chrome: 'Chrome', edge: 'Microsoft Edge' }
export const languages: Record<string, string> = {
  '': '跟随系统',
  'en-US': '英语（美国）en-US',
  'en-GB': '英语（英国）en-GB',
  'ja-JP': '日语 ja-JP',
  'zh-CN': '简体中文 zh-CN',
  'zh-TW': '繁体中文 zh-TW',
  'de-DE': '德语 de-DE',
}
export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

function parseDate(value: string | null | undefined) {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatDate(value: string | null | undefined) {
  const date = parseDate(value)
  return date ? dateFormat.format(date) : '—'
}

export function localInput(value: string | null | undefined) {
  const date = parseDate(value)
  if (!date) return ''
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

export function reviewDue(review: Review | undefined, now: number) {
  const ts = review?.reviewAt ? Date.parse(review.reviewAt) : NaN
  return Number.isFinite(ts) && ts - now <= 6 * 60 * 60 * 1000
}

export function getExtraQuota(review?: Review): ExtraQuotaInfo | null {
  if (!review) return null
  const hasExtra = review.extraUsed != null || !!review.extraRemaining || !!review.extraTokens
  if (!hasExtra) return null
  let used = review.extraUsed ?? null
  if (used == null && review.extraTokens) {
    const pctMatch = review.extraTokens.match(/(?:已用|已使用)\s*(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%\s*used/i)
    const rawPct = pctMatch?.[1] ?? pctMatch?.[2]
    if (rawPct != null) {
      const parsed = Number(rawPct)
      if (Number.isFinite(parsed) && parsed >= 0 && parsed <= 100) used = parsed
    }
  }
  let remainingDetail = review.extraRemaining?.trim() || null
  if (!remainingDetail && review.extraTokens) {
    const parenMatch = review.extraTokens.match(/[（(]\s*([^）)]+)\s*[）)]/)
    if (parenMatch?.[1]) remainingDetail = parenMatch[1].trim()
  }
  return {
    used,
    remaining: remainingDetail,
    raw: review.extraTokens ?? null,
    neverExpires: Boolean(review.extraNeverExpires),
  }
}

export function remaining(value: string, now: number) {
  const ts = Date.parse(value)
  if (!Number.isFinite(ts)) return '—'
  const minutes = Math.ceil((ts - now) / 60_000)
  if (minutes <= 0) return '已到提醒时间'
  if (minutes < 60) return `还有 ${minutes} 分钟`
  if (minutes < 24 * 60) return `还有 ${Math.ceil(minutes / 60)} 小时`
  return `还有 ${Math.ceil(minutes / (24 * 60))} 天`
}
