import assert from 'node:assert/strict'
import test from 'node:test'
import {
  backupFingerprint,
  changedImportIds,
  conversationContentHash,
  importBackupConversations,
  isBackupOwnedBy,
  nextLedger,
  pendingImportCount,
  readBackup,
  readImportLedger,
  writeBackupPayload,
  type BackupConversation,
  type CoachBackup,
  type ImportLedger,
} from '../../src/stores/coachBackup'

const conversation = (id: string, content = 'x', updatedAt = '2026-11-01T00:00:00.000Z'): BackupConversation => ({
  id,
  title: id,
  updatedAt,
  messages: [{ role: 'user', content }],
})

const backupOf = (...conversations: BackupConversation[]): CoachBackup => ({
  conversations,
  activeId: conversations[0]?.id ?? null,
  owner: 'user:7',
})

const ledgerFor = (owner: string, ids: string[], hashes: Record<string, string> = {}): ImportLedger => ({
  version: 2,
  owners: { [owner]: { ids, hashes, fingerprint: '' } },
})

test('readBackup 容忍空、脏 JSON 与错误结构', () => {
  assert.deepEqual(readBackup(null), { conversations: [], activeId: null, owner: null })
  assert.deepEqual(readBackup('{oops'), { conversations: [], activeId: null, owner: null })
  assert.deepEqual(readBackup('{"conversations":"x"}'), { conversations: [], activeId: null, owner: null })
  assert.deepEqual(readBackup('[]'), { conversations: [], activeId: null, owner: null })
})

test('旧备份无 owner 时视为未归属，不能自动认领', () => {
  const raw = JSON.stringify({ conversations: [{ id: 'old', messages: [] }], activeId: 'old' })
  const backup = readBackup(raw)
  assert.equal(backup.owner, null)
  assert.equal(isBackupOwnedBy(backup, 'user:7'), null)
  assert.equal(isBackupOwnedBy(backupOf(conversation('a')), 'user:7'), true)
  assert.equal(isBackupOwnedBy(backupOf(conversation('a')), 'user:8'), false)
})

test('writeBackupPayload 保留会话内容并写入 owner', () => {
  const payload = { conversations: [conversation('a')], activeId: 'a' }
  const backup = readBackup(writeBackupPayload(payload, 'user:7'))
  assert.equal(backup.owner, 'user:7')
  assert.equal(backup.activeId, 'a')
  assert.deepEqual(backup.conversations[0].messages, payload.conversations[0].messages)
})

test('pendingImportCount 按 owner 与已成功 id 计算，备份新增后只算新增', () => {
  const two = backupOf(conversation('a'), conversation('b'))
  assert.equal(pendingImportCount(two, 'user:7', null), 2)
  assert.equal(pendingImportCount(two, 'user:7', ledgerFor('user:7', ['a'])), 1)
  assert.equal(pendingImportCount(two, 'user:7', ledgerFor('user:7', ['a', 'b'])), 0)
  assert.equal(pendingImportCount(two, 'user:8', ledgerFor('user:7', ['a', 'b'])), 2)
  const grown = backupOf(conversation('a'), conversation('b'), conversation('c'))
  assert.equal(pendingImportCount(grown, 'user:7', ledgerFor('user:7', ['a', 'b'])), 1)
})

test('ledger 按 owner 保留，A 导入后 B 导入不会覆盖 A', () => {
  const afterA = nextLedger(null, 'user:7', [{ id: 'a', hash: 'ha' }])
  const afterB = nextLedger(afterA, 'user:8', [{ id: 'b', hash: 'hb' }])
  assert.deepEqual(afterB.owners['user:7'].ids, ['a'])
  assert.deepEqual(afterB.owners['user:8'].ids, ['b'])
  assert.equal(pendingImportCount(backupOf(conversation('a')), 'user:7', afterB), 0)
  assert.equal(pendingImportCount(backupOf(conversation('b')), 'user:8', afterB), 0)
})

test('nextLedger 幂等且逐会话记录内容 hash', () => {
  const first = nextLedger(null, 'user:7', [
    { id: 'a', hash: 'ha' },
    { id: 'b', hash: 'hb' },
  ])
  const again = nextLedger(first, 'user:7', [
    { id: 'b', hash: 'hb2' },
    { id: 'c', hash: 'hc' },
  ])
  assert.deepEqual(again.owners['user:7'].ids, ['a', 'b', 'c'])
  assert.equal(again.owners['user:7'].hashes.b, 'hb2')
  assert.notEqual(again.owners['user:7'].fingerprint, first.owners['user:7'].fingerprint)
})

test('backupFingerprint 与内容 hash 对数组顺序不敏感，对同长正文变化敏感', () => {
  const one = conversation('a', 'hello')
  const two = conversation('b', 'world')
  assert.equal(backupFingerprint([one, two]), backupFingerprint([two, one]))
  assert.notEqual(conversationContentHash(one), conversationContentHash(conversation('a', 'world')))
  assert.notEqual(backupFingerprint([one]), backupFingerprint([conversation('a', 'world')]))
  assert.equal(
    conversationContentHash(one),
    conversationContentHash(conversation('a', 'hello', '2026-11-03T00:00:00.000Z')),
  )
})

test('readImportLedger 兼容旧单 owner 形状并映射到 v2', () => {
  assert.equal(readImportLedger(null), null)
  assert.equal(readImportLedger('nope'), null)
  assert.equal(readImportLedger('{"ids":[]}'), null)
  const legacy = readImportLedger('{"owner":"user:7","ids":["a","a","b"],"fingerprint":"f"}')
  assert.deepEqual(legacy, {
    version: 2,
    owners: { 'user:7': { ids: ['a', 'b'], hashes: {}, fingerprint: 'f' } },
  })
  assert.equal(pendingImportCount(backupOf(conversation('a'), conversation('b')), 'user:7', legacy), 0)
  assert.deepEqual(changedImportIds(backupOf(conversation('a', 'new')), 'user:7', legacy), [])
})

test('内容变更只标记 changed，不自动重导旧会话', () => {
  const original = conversation('a', 'same-length-a')
  const changed = conversation('a', 'same-length-b')
  const ledger = nextLedger(null, 'user:7', [
    { id: 'a', hash: conversationContentHash(original) },
  ])
  assert.equal(pendingImportCount(backupOf(changed), 'user:7', ledger), 0)
  assert.deepEqual(changedImportIds(backupOf(changed), 'user:7', ledger), ['a'])
  assert.deepEqual(changedImportIds(backupOf(original), 'user:7', ledger), [])
})

test('导入 runner 逐条记账：部分失败可续传且不重复', async () => {
  const raw = writeBackupPayload(
    { conversations: [conversation('a'), conversation('b'), conversation('c')], activeId: 'a' },
    'user:7',
  )
  const backup = readBackup(raw)
  const saved: ImportLedger[] = []
  const attempts: string[] = []
  const first = await importBackupConversations({
    backup,
    owner: 'user:7',
    ledger: null,
    importOne: async (item) => {
      attempts.push(item.id)
      if (item.id === 'b') throw new Error('network')
    },
    saveLedger: (ledger) => saved.push(ledger),
  })
  assert.equal(first.imported, 2)
  assert.equal(first.failed, 1)
  assert.equal(first.remaining, 1)
  assert.deepEqual(attempts, ['a', 'b', 'c'])
  assert.deepEqual(saved.map((ledger) => ledger.owners['user:7'].ids), [['a'], ['a', 'c']])
  assert.equal(saved[0].owners['user:7'].hashes.a, conversationContentHash(conversation('a')))
  assert.equal(readBackup(raw).conversations.length, 3)

  const resumed: string[] = []
  const second = await importBackupConversations({
    backup,
    owner: 'user:7',
    ledger: saved[saved.length - 1],
    importOne: async (item) => {
      resumed.push(item.id)
    },
    saveLedger: (ledger) => saved.push(ledger),
  })
  assert.deepEqual(resumed, ['b'])
  assert.equal(second.imported, 1)
  assert.equal(second.remaining, 0)

  const third = await importBackupConversations({
    backup,
    owner: 'user:7',
    ledger: saved[saved.length - 1],
    importOne: async (item) => {
      throw new Error(`unexpected ${item.id}`)
    },
    saveLedger: () => {},
  })
  assert.equal(third.imported, 0)
  assert.equal(third.failed, 0)
})

test('导入 runner 遇致命错误停止，剩余条数可下次续传', async () => {
  const backup = backupOf(conversation('a'), conversation('b'), conversation('c'))
  const attempts: string[] = []
  const result = await importBackupConversations({
    backup,
    owner: 'user:7',
    ledger: null,
    importOne: async (item) => {
      attempts.push(item.id)
      if (item.id === 'a') throw new Error('fatal')
    },
    saveLedger: () => {},
    isFatal: (error) => error instanceof Error && error.message === 'fatal',
  })
  assert.deepEqual(attempts, ['a'])
  assert.equal(result.imported, 0)
  assert.equal(result.failed, 1)
  assert.equal(result.remaining, 3)
})
