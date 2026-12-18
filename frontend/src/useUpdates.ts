import { useEffect, useRef, useState } from 'react'
import { request } from './bridge'
import type { ReleaseInfo, Snapshot } from './types'

export function useUpdates(data: Snapshot | null) {
  const [release, setRelease] = useState<ReleaseInfo>()
  const [updateMessage, setUpdateMessage] = useState('')
  const [updating, setUpdating] = useState(false)
  const [prepared, setPrepared] = useState(false)
  const inFlight = useRef(false)
  async function checkVersion(silent = false) {
    if (inFlight.current) return
    inFlight.current = true
    setUpdating(true)
    try {
      const info = await request<ReleaseInfo>('checkUpdate')
      setRelease(info)
      setUpdateMessage(info.newer ? '发现新版本 v' + info.version : '暂无更新 · GitHub 最新发布 v' + info.version)
    } catch (e) {
      if (!silent) setUpdateMessage((e as Error).message)
    } finally { inFlight.current = false; setUpdating(false) }
  }
  async function installVersion(version: string) {
    if (inFlight.current) return
    inFlight.current = true
    setUpdating(true)
    setUpdateMessage('正在下载并校验，请保持工作台运行…')
    try {
      setUpdateMessage(await request<string>('installUpdate', { version }))
      setPrepared(true)
    } catch (e) { setUpdateMessage((e as Error).message) }
    finally { inFlight.current = false; setUpdating(false) }
  }
  useEffect(() => {
    if (!data?.ui?.autoUpdate || prepared) return
    const timer = window.setTimeout(() => void checkVersion(true), 3500)
    const daily = window.setInterval(() => void checkVersion(true), 86400000)
    return () => { clearTimeout(timer); clearInterval(daily) }
  }, [data?.ui?.autoUpdate, prepared])

  return { release, updateMessage, updating, prepared, checkVersion, installVersion }
}

export type Updates = ReturnType<typeof useUpdates>
