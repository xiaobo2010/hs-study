export { subjectBg, subjectNames, subjectSoft, subjectText } from './lib/subject'
export type { SubjectKey } from './lib/subject'
export type { MobileNavItem, NavGroup, NavItem, SidebarUser } from './lib/nav'
export type {
  ChatInputStatus,
  ChatRole,
  ChatStatus,
  FeedbackKind,
  MessageAnchorItem,
  StatusTone,
  TabItem,
} from './lib/ui'

export { default as AppSidebar } from './components/AppSidebar.vue'
export { default as MobileNav } from './components/MobileNav.vue'
export { default as PageHeader } from './components/PageHeader.vue'
export { default as ProgressRing } from './components/ProgressRing.vue'

export { default as SegmentedTabs } from './components/SegmentedTabs.vue'
export { default as FeedbackNote } from './components/FeedbackNote.vue'
export { default as Skeleton } from './components/Skeleton.vue'
export { default as EmptyState } from './components/EmptyState.vue'
export { default as ErrorState } from './components/ErrorState.vue'
export { default as StatusChip } from './components/StatusChip.vue'

export { default as ChatMessage } from './components/ChatMessage.vue'
export { default as ChatInput } from './components/ChatInput.vue'
export { default as TypingIndicator } from './components/TypingIndicator.vue'
export { default as MessageAnchor } from './components/MessageAnchor.vue'
