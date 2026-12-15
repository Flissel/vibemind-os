import { describe, expect, it } from 'vitest'
import { PERMISSION_WAIT_NOTICE_MINUTES, permissionWaitNotice, type PermissionWait } from './permission-wait'

const SINCE = '2026-12-15T10:00:00Z'
const at = (minutes: number) => Date.parse(SINCE) + minutes * 60_000

const fileWait: PermissionWait = {
  since: SINCE,
  toolNames: ['file-grep', 'file-list'],
  targets: ['/data/config'],
}

describe('permissionWaitNotice', () => {
  it('waits 15 minutes by default', () => {
    expect(PERMISSION_WAIT_NOTICE_MINUTES).toBe(15)
  })

  it('says nothing before the deadline', () => {
    expect(permissionWaitNotice(fileWait, at(0))).toBeNull()
    expect(permissionWaitNotice(fileWait, at(14.99))).toBeNull()
  })

  it('names tools and path once the deadline passed, and that nothing was allowed', () => {
    expect(permissionWaitNotice(fileWait, at(15))).toBe(
      'Rowboat wartet seit 15 Minuten auf deine Freigabe für file-grep, file-list (/data/config). ' +
        'Es wurde nichts erlaubt. Beantworte die Karte oder stoppe den Lauf.',
    )
  })

  it('counts the minutes up while the wait goes on', () => {
    expect(permissionWaitNotice(fileWait, at(42.5))).toContain('seit 42 Minuten')
  })

  it('names the command for a command request', () => {
    const wait: PermissionWait = { since: SINCE, toolNames: ['executeCommand'], targets: ['rm -rf build'] }
    expect(permissionWaitNotice(wait, at(20))).toContain('für executeCommand (rm -rf build).')
  })

  it('honours a custom deadline and ignores a missing wait', () => {
    expect(permissionWaitNotice(fileWait, at(5), 5)).toContain('seit 5 Minuten')
    expect(permissionWaitNotice(null, at(60))).toBeNull()
    expect(permissionWaitNotice({ ...fileWait, since: 'not a time' }, at(60))).toBeNull()
  })
})
