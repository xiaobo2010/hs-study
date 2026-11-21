import type { Component } from 'vue'

export interface TabItem {
  key: string
  title: string
  icon?: Component
}

export type FeedbackKind = 'issue' | 'highlight' | 'suggestion'

export type StatusTone = 'neutral' | 'brand' | 'success' | 'warn' | 'danger'

export type ChatRole = 'user' | 'assistant'

export type ChatStatus = 'done' | 'streaming' | 'error' | 'aborted'

export type ChatInputStatus = 'idle' | 'pending' | 'streaming' | 'disabled'

export interface MessageAnchorItem {
  quote: string
  label?: string
}
