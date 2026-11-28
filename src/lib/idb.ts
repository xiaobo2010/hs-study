const DB_NAME = 'hs-study-local'
const DB_VERSION = 1
const STORE = 'responses'

let dbPromise: Promise<IDBDatabase | null> | null = null
const memoryStore = new Map<string, unknown>()

function useMemoryStore(): boolean {
  return typeof indexedDB === 'undefined'
}

function openDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null)
  if (!dbPromise) {
    dbPromise = new Promise((resolve) => {
      let request: IDBOpenDBRequest
      try {
        request = indexedDB.open(DB_NAME, DB_VERSION)
      } catch {
        resolve(null)
        return
      }
      request.onupgradeneeded = () => {
        const db = request.result
        if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE)
      }
      request.onsuccess = () => {
        const db = request.result
        if (db.objectStoreNames.contains(STORE)) {
          resolve(db)
          return
        }
        // 旧版本遗留的空库：删掉重建，避免写入静默失败
        db.close()
        const removal = indexedDB.deleteDatabase(DB_NAME)
        removal.onsuccess = () => {
          dbPromise = null
          void openDb().then(resolve)
        }
        removal.onerror = () => resolve(null)
        removal.onblocked = () => resolve(null)
      }
      request.onerror = () => resolve(null)
      request.onblocked = () => resolve(null)
    })
  }
  return dbPromise
}

function run<T>(
  mode: IDBTransactionMode,
  action: (store: IDBObjectStore) => IDBRequest<T>,
  shouldRun?: () => boolean,
): Promise<T | undefined> {
  return openDb().then(
    (db) =>
      new Promise<T | undefined>((resolve) => {
        if (!db || (shouldRun && !shouldRun())) {
          resolve(undefined)
          return
        }
        try {
          const tx = db.transaction(STORE, mode)
          const request = action(tx.objectStore(STORE))
          request.onsuccess = () => resolve(request.result as T)
          request.onerror = () => resolve(undefined)
        } catch {
          resolve(undefined)
        }
      }),
  )
}

export function idbGet<T>(key: string): Promise<T | undefined> {
  if (useMemoryStore()) return Promise.resolve(memoryStore.get(key) as T | undefined)
  return run<T>('readonly', (store) => store.get(key) as IDBRequest<T>)
}

export function idbSet(key: string, value: unknown, shouldWrite?: () => boolean): Promise<void> {
  if (useMemoryStore()) {
    if (!shouldWrite || shouldWrite()) memoryStore.set(key, value)
    return Promise.resolve()
  }
  return run<IDBValidKey>('readwrite', (store) => store.put(value, key), shouldWrite).then(() => undefined)
}

export function idbDelete(key: string): Promise<void> {
  if (useMemoryStore()) {
    memoryStore.delete(key)
    return Promise.resolve()
  }
  return run<undefined>('readwrite', (store) => store.delete(key)).then(() => undefined)
}

export function idbClear(): Promise<void> {
  if (useMemoryStore()) {
    memoryStore.clear()
    return Promise.resolve()
  }
  return run<undefined>('readwrite', (store) => store.clear()).then(() => undefined)
}

export function idbKeys(): Promise<string[]> {
  if (useMemoryStore()) return Promise.resolve([...memoryStore.keys()])
  return run<IDBValidKey[]>('readonly', (store) => store.getAllKeys() as IDBRequest<IDBValidKey[]>).then((keys) =>
    (keys ?? []).map(String),
  )
}
