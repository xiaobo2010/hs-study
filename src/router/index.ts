import { createRouter, createWebHistory } from 'vue-router'
import AppLayout from '@/layouts/AppLayout.vue'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(_to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0 }
  },
  routes: [
    {
      path: '/admin',
      component: () => import('@/layouts/AdminLayout.vue'),
      meta: { requiresOwner: true },
      children: [
        { path: '', redirect: '/admin/users' },
        {
          path: 'users',
          name: 'admin-users',
          component: () => import('@/views/admin/AdminUsersView.vue'),
        },
        {
          path: 'redeem-codes',
          name: 'admin-redeem-codes',
          component: () => import('@/views/admin/AdminRedeemCodesView.vue'),
        },
        {
          path: 'usage',
          name: 'admin-usage',
          component: () => import('@/views/admin/AdminUsageView.vue'),
        },
        {
          path: 'content',
          name: 'admin-content',
          component: () => import('@/views/admin/AdminContentView.vue'),
        },
        {
          path: 'ai-service',
          name: 'admin-ai-service',
          component: () => import('@/views/admin/AdminAiServiceView.vue'),
        },
        {
          path: 'resources',
          name: 'admin-resources',
          component: () => import('@/views/admin/AdminResourcesView.vue'),
        },
        {
          path: 'audit',
          name: 'admin-audit',
          component: () => import('@/views/admin/AdminAuditView.vue'),
        },
      ],
    },
    {
      path: '/',
      component: AppLayout,
      children: [
        {
          path: '',
          name: 'today',
          component: () => import('@/views/TodayView.vue'),
        },
        {
          path: 'coach',
          name: 'coach',
          component: () => import('@/views/CoachView.vue'),
        },
        {
          path: 'chinese/composition',
          name: 'chinese-composition',
          component: () => import('@/views/chinese/CompositionView.vue'),
        },
        {
          path: 'chinese/materials',
          name: 'chinese-materials',
          component: () => import('@/views/chinese/MaterialsView.vue'),
        },
        {
          path: 'chinese/dictation',
          name: 'chinese-dictation',
          component: () => import('@/views/chinese/DictationView.vue'),
        },
        {
          path: 'math/diagnose',
          name: 'math-diagnose',
          component: () => import('@/views/math/DiagnoseView.vue'),
        },
        {
          path: 'math/variant',
          name: 'math-variant',
          component: () => import('@/views/math/VariantView.vue'),
        },
        {
          path: 'math/mistakes',
          name: 'math-mistakes',
          component: () => import('@/views/math/MistakesView.vue'),
        },
        {
          path: 'english/words',
          name: 'english-words',
          component: () => import('@/views/english/WordsView.vue'),
        },
        {
          path: 'english/practice',
          name: 'english-practice',
          component: () => import('@/views/english/PracticeView.vue'),
        },
        {
          path: 'english/writing',
          name: 'english-writing',
          component: () => import('@/views/english/WritingView.vue'),
        },
        {
          path: 'profile',
          name: 'profile',
          component: () => import('@/views/ProfileView.vue'),
        },
        {
          path: 'account/redeem',
          name: 'account-redeem',
          component: () => import('@/views/account/RedeemView.vue'),
        },
        {
          path: 'account/plans',
          name: 'account-plans',
          component: () => import('@/views/account/PlansView.vue'),
        },
        {
          path: ':pathMatch(.*)*',
          redirect: '/',
        },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresOwner) return true
  const auth = useAuthStore()
  try {
    await auth.loadSession()
  } catch {
    return { path: '/' }
  }
  return auth.isOwner ? true : { path: '/' }
})

export default router
