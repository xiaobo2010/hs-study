/// <reference types="vite/client" />

// 统一 mock 判定：VITE_USE_MOCK 缺省视为 mock（演示可用），显式 'false' 为真实模式
export const useMock: boolean = import.meta.env.VITE_USE_MOCK !== 'false'
