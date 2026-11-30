import { useAppApi, useAppInfo } from '@kirocrew/app-sdk'
import { Card, CardTitle, PageHeader, StatCard } from '@kirocrew/app-sdk/ui'
import { useCallback, useEffect, useState } from 'react'

// The dashboard proxies this to the backend's /api/<path>.
const BASE = '/apps/poltergeist/api'

type Check = { name: string; ok: boolean; detail: string; severity?: string }
type Report = {
  startedAt: string
  target: string
  phones: number
  durationS: number
  verdict: 'pass' | 'warn' | 'fail'
  checks: Check[]
  metrics: { relay?: { p50?: number; p95?: number; lossPct?: number }; join?: { p95?: number } }
  notes?: string[]
  trigger?: string
}
type Config = { target: string; phones: number; seconds: number; schedule: { enabled: boolean; hour: number } }

const VERDICT_TEXT = { pass: 'All quiet', warn: 'Restless', fail: 'Haunted' }

export default function Poltergeist() {
  const api = useAppApi()
  const { active } = useAppInfo()
  const [latest, setLatest] = useState<Report | null>(null)
  const [history, setHistory] = useState<Report[]>([])
  const [config, setConfig] = useState<Config | null>(null)
  const [target, setTarget] = useState('')
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const [loaded, setLoaded] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [l, h, c, s] = await Promise.all([
        api.get(`${BASE}/latest`),
        api.get(`${BASE}/reports?limit=14`),
        api.get(`${BASE}/config`),
        api.get(`${BASE}/status`),
      ])
      setLatest(l.report ?? null)
      setHistory(h.reports ?? [])
      setConfig(c)
      setTarget((t) => t || c.target)
      setRunning(Boolean(s.running))
      if (s.lastError) setMessage(s.lastError)
    } catch {
      setMessage('The Poltergeist backend is not answering. Check that the app is enabled.')
    } finally {
      setLoaded(true)
    }
  }, [api])

  useEffect(() => {
    refresh()
  }, [refresh])

  // While a haunting runs (or the page is on screen) keep the numbers fresh. Hidden: do nothing.
  useEffect(() => {
    if (active === false) return
    const id = setInterval(refresh, running ? 2000 : 15000)
    return () => clearInterval(id)
  }, [active, running, refresh])

  async function saveTarget() {
    try {
      await api.put(`${BASE}/config`, { target })
      setMessage('Saved.')
      refresh()
    } catch {
      setMessage('That address was refused. Use an http or https address, for example https://example.com')
    }
  }

  async function hauntNow() {
    setMessage('')
    try {
      await api.put(`${BASE}/config`, { target })
      await api.post(`${BASE}/haunt`, {})
      setRunning(true)
    } catch {
      setMessage('Could not start. Enter a server address first, and wait if a haunting is already running.')
    }
  }

  const relay = latest?.metrics.relay
  return (
    <>
      <PageHeader title="Poltergeist" subtitle="Haunts a PossessionKit server with simulated phones, every night" />
      <div className="px-6 pb-8 overflow-y-auto flex-1 min-h-0">
        <div className="grid gap-3.5 grid-cols-[repeat(auto-fit,minmax(150px,1fr))] mb-6">
          <StatCard label="Verdict" value={running ? 'Haunting…' : latest ? VERDICT_TEXT[latest.verdict] : loaded ? 'No run yet' : '…'} accent />
          <StatCard label="Phones" value={latest ? String(latest.phones) : '–'} />
          <StatCard label="Relay p95" value={relay?.p95 != null ? `${relay.p95} ms` : '–'} />
          <StatCard label="Input lost" value={relay?.lossPct != null ? `${relay.lossPct}%` : '–'} />
        </div>

        <Card>
          <CardTitle>Server to haunt</CardTitle>
          <div className="flex gap-2 mt-2 flex-wrap">
            <input
              className="flex-1 min-w-[16rem] rounded border border-white/10 bg-black/20 px-3 py-2 text-sm"
              aria-label="Server address"
              placeholder="https://your-possessionkit-server"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              maxLength={300}
            />
            <button className="rounded border border-white/20 px-3 py-2 text-sm" onClick={saveTarget} disabled={running}>
              Save
            </button>
            <button className="rounded bg-orange-500 text-black font-semibold px-3 py-2 text-sm" onClick={hauntNow} disabled={running || !target.trim()}>
              {running ? 'Haunting…' : 'Haunt now'}
            </button>
          </div>
          {config && (
            <p className="text-xs text-muted mt-2">
              {config.phones} simulated phones for {config.seconds} s each night{config.schedule.enabled ? ` at ${String(config.schedule.hour).padStart(2, '0')}:00` : ' (schedule off)'}.
            </p>
          )}
          {message && (
            <p className="text-sm mt-2" role="status">
              {message}
            </p>
          )}
        </Card>

        {latest?.notes && latest.notes.length > 0 && (
          <Card>
            <CardTitle>What got worse</CardTitle>
            <ul className="text-sm list-disc pl-5 mt-2">
              {latest.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </Card>
        )}

        {latest && (
          <Card>
            <CardTitle>
              Latest run: {new Date(latest.startedAt).toLocaleString()} ({latest.durationS} s{latest.trigger ? `, ${latest.trigger}` : ''})
            </CardTitle>
            <ul className="mt-2 text-sm">
              {latest.checks.map((c) => (
                <li key={c.name} className="py-1 border-b border-white/5">
                  <strong>{c.ok ? '✓' : c.severity === 'warn' ? '!' : '✗'} {c.name}</strong>
                  <span className="text-muted"> {c.detail}</span>
                </li>
              ))}
            </ul>
          </Card>
        )}

        {history.length > 1 && (
          <Card>
            <CardTitle>Recent nights</CardTitle>
            <table className="text-sm mt-2 w-full">
              <thead>
                <tr className="text-left text-muted">
                  <th>When</th>
                  <th>Verdict</th>
                  <th>Relay p95</th>
                  <th>Lost</th>
                </tr>
              </thead>
              <tbody>
                {history.map((r) => (
                  <tr key={r.startedAt}>
                    <td>{new Date(r.startedAt).toLocaleString()}</td>
                    <td>{VERDICT_TEXT[r.verdict]}</td>
                    <td>{r.metrics.relay?.p95 ?? '–'} ms</td>
                    <td>{r.metrics.relay?.lossPct ?? '–'}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
      </div>
    </>
  )
}
