import {useEffect, useState} from 'react'

// A modal may close and reopen while delivery is throttled. Keep only deadlines
// in this tab and let the server determine the remaining time on every 429.
const deadlines = new Map()

export function retrySeconds(response) {
  const seconds = Number(response.headers.get('Retry-After'))
  return response.status === 429 && Number.isInteger(seconds) && seconds > 0 ? seconds : 0
}

export function useOtpTimer(key) {
  const [, refresh] = useState(0)
  const deadline = deadlines.get(key) || 0
  const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))

  useEffect(() => {
    if (!left) return
    const update = () => refresh(n => n + 1)
    const id = setInterval(update, 1000)
    document.addEventListener('visibilitychange', update)
    return () => {
      clearInterval(id)
      document.removeEventListener('visibilitychange', update)
    }
  }, [deadline, !!left])

  function start(seconds = 60) {
    const now = Date.now()
    for (const [name, end] of deadlines) if (end <= now) deadlines.delete(name)
    deadlines.set(key, now + seconds * 1000)
    refresh(n => n + 1)
  }

  const two = n => String(n).padStart(2, '0')
  return [left ? two(Math.floor(left / 60)) + ':' + two(left % 60) : '', start]
}
