const DB_NAME = 'hs-study-local'
const DB_VERSION = 1
const STORE = 'responses'

let dbPromise: Promise<IDBDatabase | null> | null = null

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

function run<T>(mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  return openDb().then(
    (db) =>
      new Promise<T | undefined>((resolve) => {
        if (!db) {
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
  return run<T>('readonly', (store) => store.get(key) as IDBRequest<T>)
}

export function idbSet(key: string, value: unknown): Promise<void> {
  return run<IDBValidKey>('readwrite', (store) => store.put(value, key)).then(() => undefined)
}

export function idbDelete(key: string): Promise<void> {
  return run<undefined>('readwrite', (store) => store.delete(key)).then(() => undefined)
}

export function idbClear(): Promise<void> {
  return run<undefined>('readwrite', (store) => store.clear()).then(() => undefined)
}
