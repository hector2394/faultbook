import { afterEach, expect, it, vi } from 'vitest'
import { readImportSession, rememberImportSession } from '@/local/importSession'

afterEach(() => vi.unstubAllGlobals())

it('remembers only the current job ID per project until the owner clears it', () => {
  const values = new Map<string, string>()
  vi.stubGlobal('window', {
    sessionStorage: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    },
  })
  rememberImportSession('project-a', 'prior-job')
  rememberImportSession('project-a', 'current-job')
  rememberImportSession('project-b', 'other-project-job')
  expect(readImportSession('project-a')).toBe('current-job')
  expect(readImportSession('project-b')).toBe('other-project-job')
  expect([...values.values()]).toEqual(['current-job', 'other-project-job'])

  rememberImportSession('project-a')
  expect(readImportSession('project-a')).toBeUndefined()
  expect(readImportSession('project-b')).toBe('other-project-job')
})

it('leaves importing usable when the browser denies session storage', () => {
  vi.stubGlobal('window', {
    get sessionStorage() {
      throw new DOMException('Storage disabled', 'SecurityError')
    },
  })
  expect(readImportSession('project-a')).toBeUndefined()
  expect(() => rememberImportSession('project-a', 'current-job')).not.toThrow()
})
