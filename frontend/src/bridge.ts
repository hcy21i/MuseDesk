type Reply<T> = { ok: true; data: T } | { ok: false; error: string; exitChange?: string }
declare global {
  interface Window {
    pywebview?: { api: { dispatch<T>(command: string, payload: object): Promise<Reply<T>> } }
  }
}

export async function request<T>(command: string, payload: object = {}): Promise<T> {
  if (!window.pywebview) throw new Error('请从 Windows 桌面入口启动。')
  const reply = await window.pywebview.api.dispatch<T>(command, payload)
  if (!reply.ok) {
    if (reply.exitChange) throw new ExitChangeError(reply.error, reply.exitChange)
    throw new Error(reply.error)
  }
  return reply.data
}

export class ExitChangeError extends Error {
  constructor(message: string, readonly ip: string) {
    super(message)
  }
}

