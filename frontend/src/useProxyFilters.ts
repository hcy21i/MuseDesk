import { useState } from 'react'
import type { Proxy } from './types'

export function useProxyFilters() {
  const [proxySearch, setProxySearch] = useState('')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [clashFilter, setClashFilter] = useState('')
  const [clashExclude, setClashExclude] = useState('')
  const [clashExpanded, setClashExpanded] = useState(false)
  const [groupExits, setGroupExits] = useState(true)
  const [expandedExits, setExpandedExits] = useState<string[]>([])
  const [binding, setBinding] = useState<Proxy | null>(null)
  const [proxyFilter, setProxyFilter] = useState('all')
  const [profile, setProfile] = useState('')
  const [profiles, setProfiles] = useState<{ name: string; path: string }[]>([])

  function reset() {
    setClashExpanded(false)
    setProxyFilter('all')
    setProxySearch('')
    setSourceFilter('all')
  }

  return {
    proxySearch, setProxySearch, sourceFilter, setSourceFilter, clashFilter, setClashFilter,
    clashExclude, setClashExclude, clashExpanded, setClashExpanded, groupExits, setGroupExits,
    expandedExits, setExpandedExits, binding, setBinding, proxyFilter, setProxyFilter,
    profile, setProfile, profiles, setProfiles, reset,
  }
}

export type ProxyFilters = ReturnType<typeof useProxyFilters>
