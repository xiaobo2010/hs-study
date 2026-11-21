import type { Component } from 'vue'
import type { SubjectKey } from './subject'

export interface NavItem {
  to: string
  title: string
  icon: Component
}

export interface NavGroup {
  label: string
  key: SubjectKey
  items: NavItem[]
}

export interface MobileNavItem {
  to: string
  title: string
  icon: Component
  key: SubjectKey
}

export interface SidebarUser {
  avatar: string
  avatarUrl?: string
  line1: string
  line2: string
  badge?: string
  badgeClass?: string
}
