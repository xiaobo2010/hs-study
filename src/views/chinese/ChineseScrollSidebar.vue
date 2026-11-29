<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

const route = useRoute()
const expanded = ref(false)

interface NavChild {
  path: string
  label: string
  query?: Record<string, string>
}

interface NavItem {
  path: string
  label: string
  query?: Record<string, string>
  children?: NavChild[]
}

const navItems: NavItem[] = [
  {
    path: '/chinese',
    label: '语文首页',
  },
  {
    path: '/chinese/composition',
    label: '作文工作台',
    children: [
      { path: '/chinese/composition', query: { w: 'home' }, label: '工作台主页' },
      { path: '/chinese/composition', query: { w: 'essays' }, label: '作文题库' },
      { path: '/chinese/composition', query: { w: 'passages' }, label: '仿写段落' },
      { path: '/chinese/composition', query: { w: 'practice' }, label: '随机出题' },
    ],
  },
  {
    path: '/chinese/dictation',
    label: '理解性默写',
    children: [
      { path: '/chinese/dictation', label: '目录' },
      { path: '/chinese/dictation/due', label: '待复习' },
      { path: '/chinese/dictation/review', label: '历史记录' },
    ],
  },
  {
    path: '/chinese/materials',
    label: '素材库',
    children: [
      { path: '/chinese/materials', label: '浏览素材' },
      { path: '/chinese/materials/new', label: '添加素材' },
    ],
  },
  {
    path: '/chinese/coach',
    label: '语文教练',
  },
]

function isActiveItem(item: NavItem | NavChild): boolean {
  if (!route.path.startsWith(item.path)) return false

  // Exact path match for homepage
  if (item.path === '/chinese') {
    return route.path === '/chinese'
  }

  // For items with query requirements, check query match
  if (item.query) {
    return Object.entries(item.query).every(([key, val]) => route.query[key] === val)
  }

  // For parent items without query, match if path starts with it
  return true
}

function isActiveParent(item: NavItem): boolean {
  if (isActiveItem(item)) return true
  return item.children?.some(child => isActiveItem(child)) ?? false
}

function toggleExpanded() {
  expanded.value = !expanded.value
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    toggleExpanded()
  }
}

function closeOnNav() {
  // Close sidebar after navigation on mobile
  if (window.innerWidth < 1024) {
    expanded.value = false
  }
}
</script>

<template>
  <aside class="chinese-scroll-sidebar" :class="{ expanded }" aria-label="语文学习导航">
    <!-- Toggle button that resembles a scroll rod -->
    <button
      type="button"
      class="scroll-rod"
      :aria-expanded="expanded"
      :aria-label="expanded ? '收起导航' : '展开导航'"
      @click="toggleExpanded"
      @keydown="handleKeydown"
    >
      <span class="rod-icon" aria-hidden="true">
        <span class="rod-line"></span>
        <span class="rod-line"></span>
        <span class="rod-line"></span>
      </span>
    </button>

    <!-- Scroll paper that unrolls -->
    <div class="scroll-paper">
      <div class="paper-edge"></div>

      <nav class="scroll-content">
        <ul class="nav-list">
          <li v-for="(item, idx) in navItems" :key="item.path" class="nav-group" :style="{ '--reveal-delay': `${idx * 60}ms` }">
            <RouterLink
              :to="{ path: item.path, query: item.query }"
              class="nav-link primary"
              :class="{ active: isActiveParent(item) }"
              @click="closeOnNav"
            >
              {{ item.label }}
            </RouterLink>

            <ul v-if="item.children && expanded" class="nav-sublist">
              <li v-for="(child, childIdx) in item.children" :key="`${child.path}-${childIdx}`" :style="{ '--reveal-delay': `${(idx * 60) + (childIdx + 1) * 40}ms` }">
                <RouterLink
                  :to="{ path: child.path, query: child.query }"
                  class="nav-link secondary"
                  :class="{ active: isActiveItem(child) }"
                  @click="closeOnNav"
                >
                  {{ child.label }}
                </RouterLink>
              </li>
            </ul>
          </li>
        </ul>
      </nav>
    </div>

    <!-- Overlay for mobile -->
    <div
      v-if="expanded"
      class="sidebar-overlay"
      @click="expanded = false"
    ></div>
  </aside>
</template>

<style scoped>
.chinese-scroll-sidebar {
  --scroll-width: 2.5rem;
  --scroll-expanded-width: 15rem;
  --chinese-accent: hsl(142 50% 45%);
  --paper-bg: hsl(45 30% 96%);
  --paper-edge: hsl(42 25% 88%);
  --text-primary: hsl(142 15% 20%);
  --text-secondary: hsl(142 10% 45%);
  --text-faint: hsl(142 8% 65%);

  position: fixed;
  left: 0;
  top: 7rem;
  bottom: 0;
  width: var(--scroll-width);
  z-index: 40;
  transition: width 0.4s cubic-bezier(0.4, 0, 0.2, 1);
}

.chinese-scroll-sidebar.expanded {
  width: var(--scroll-expanded-width);
}

/* Scroll rod toggle button */
.scroll-rod {
  position: absolute;
  left: 0;
  top: 0;
  width: var(--scroll-width);
  height: 3.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(to right, hsl(30 20% 45%), hsl(30 20% 35%));
  border: none;
  border-radius: 0 0.5rem 0.5rem 0;
  cursor: pointer;
  transition: background 0.2s ease;
  z-index: 10;
  box-shadow: 2px 2px 6px rgba(0, 0, 0, 0.1);
}

.scroll-rod:hover {
  background: linear-gradient(to right, hsl(30 20% 50%), hsl(30 20% 40%));
}

.scroll-rod:focus-visible {
  outline: 2px solid var(--chinese-accent);
  outline-offset: 2px;
}

.rod-icon {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  transition: transform 0.3s ease;
}

.expanded .rod-icon {
  transform: rotate(90deg);
}

.rod-line {
  width: 1rem;
  height: 2px;
  background: var(--paper-bg);
  border-radius: 1px;
  transition: all 0.3s ease;
}

.scroll-rod:hover .rod-line {
  background: white;
}

/* Scroll paper */
.scroll-paper {
  position: absolute;
  left: 0;
  top: 3.5rem;
  width: var(--scroll-expanded-width);
  max-height: calc(100vh - 11rem);
  background: var(--paper-bg);
  border-radius: 0 0 0.75rem 0;
  box-shadow: 3px 3px 12px rgba(0, 0, 0, 0.08);
  overflow: hidden;
  transform-origin: left top;
  transform: scaleX(0);
  opacity: 0;
  transition: transform 0.4s cubic-bezier(0.4, 0, 0.2, 1),
              opacity 0.4s cubic-bezier(0.4, 0, 0.2, 1);
}

.expanded .scroll-paper {
  transform: scaleX(1);
  opacity: 1;
}

/* Paper edge decoration */
.paper-edge {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 0.75rem;
  background: linear-gradient(to right,
    var(--paper-edge) 0%,
    transparent 100%
  );
  opacity: 0.6;
}

/* Content area */
.scroll-content {
  padding: 1.5rem 0.75rem 1.5rem 1.25rem;
  overflow-y: auto;
  max-height: calc(100vh - 11rem);
}

.nav-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.nav-group {
  animation: reveal-text 0.3s ease-out both;
  animation-delay: var(--reveal-delay, 0ms);
}

.nav-link {
  display: block;
  padding: 0.5rem 0.75rem;
  color: var(--text-primary);
  text-decoration: none;
  font-size: 0.9375rem;
  line-height: 1.4;
  border-radius: 0.375rem;
  transition: color 0.2s ease, background 0.2s ease;
  border: none;
  background: transparent;
  position: relative;
}

.nav-link.primary {
  font-weight: 500;
  letter-spacing: 0.01em;
}

.nav-link.secondary {
  font-size: 0.875rem;
  color: var(--text-secondary);
  padding-left: 1rem;
  font-weight: 400;
}

.nav-link:hover {
  color: var(--chinese-accent);
  background: hsl(142 50% 45% / 0.04);
}

.nav-link:focus-visible {
  outline: 2px solid var(--chinese-accent);
  outline-offset: -2px;
}

.nav-link.active {
  color: var(--chinese-accent);
  font-weight: 500;
}

.nav-link.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 60%;
  background: var(--chinese-accent);
  border-radius: 0 2px 2px 0;
}

.nav-sublist {
  list-style: none;
  padding: 0.25rem 0 0 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
}

.nav-sublist li {
  animation: reveal-text 0.25s ease-out both;
  animation-delay: var(--reveal-delay, 0ms);
}

/* Overlay for mobile */
.sidebar-overlay {
  display: none;
}

/* Animations */
@keyframes reveal-text {
  from {
    opacity: 0;
    transform: translateX(-8px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

/* Reduced motion support */
@media (prefers-reduced-motion: reduce) {
  .chinese-scroll-sidebar,
  .scroll-paper,
  .nav-link,
  .rod-icon,
  .nav-group,
  .nav-sublist li {
    transition: none !important;
    animation: none !important;
  }

  .expanded .scroll-paper {
    transform: scaleX(1);
  }
}

/* Mobile responsive */
@media (max-width: 1023px) {
  .chinese-scroll-sidebar {
    --scroll-width: 2.25rem;
    --scroll-expanded-width: 16rem;
    top: 5rem;
  }

  .scroll-paper {
    max-height: calc(100vh - 9rem);
    box-shadow: 4px 4px 16px rgba(0, 0, 0, 0.12);
  }

  .scroll-content {
    max-height: calc(100vh - 9rem);
  }

  .expanded .sidebar-overlay {
    display: block;
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.3);
    z-index: -1;
    animation: fade-in 0.3s ease;
  }
}

@keyframes fade-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

/* Desktop refinements */
@media (min-width: 1024px) {
  .chinese-scroll-sidebar {
    top: 8rem;
  }

  .scroll-paper {
    max-height: calc(100vh - 12rem);
  }

  .scroll-content {
    max-height: calc(100vh - 12rem);
  }
}

/* Ensure proper stacking */
.chinese-scroll-sidebar {
  pointer-events: none;
}

.scroll-rod,
.scroll-paper,
.sidebar-overlay {
  pointer-events: auto;
}
</style>
