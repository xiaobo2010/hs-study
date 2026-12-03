import { createRouter, createWebHistory } from 'vue-router'
import AppLayout from '@/layouts/AppLayout.vue'
import { useAuthStore } from '@/stores/auth'
import { essayFlowRedirect, outlineStepRedirect } from '@/views/chinese/wenshuNav'
import { preloadableRoute } from './route-preload'
import { screenKey } from '@/layouts/pageTransition'

const loadComposition = preloadableRoute(() => import('@/views/chinese/CompositionView.vue'))
const loadEnglishWriting = preloadableRoute(() => import('@/views/english/WritingView.vue'))

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.hash) return { el: to.hash }
    if (from.matched.length && screenKey(to) === screenKey(from)) return false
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
          path: 'references',
          name: 'admin-references',
          component: () => import('@/views/admin/AdminReferencesView.vue'),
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
          component: preloadableRoute(() => import('@/views/TodayView.vue')),
        },
        {
          path: 'coach',
          name: 'coach',
          component: preloadableRoute(() => import('@/views/CoachView.vue')),
        },
        {
          path: 'courseware',
          name: 'courseware',
          component: preloadableRoute(() => import('@/views/courseware/CoursewareLibraryView.vue')),
        },
        {
          path: 'courseware/:id',
          name: 'courseware-detail',
          component: preloadableRoute(() => import('@/views/courseware/CoursewareView.vue')),
        },
        {
          path: 'library',
          name: 'library',
          component: preloadableRoute(() => import('@/views/library/PersonalSpaceView.vue')),
        },
        {
          path: 'library/memories',
          name: 'library-memories',
          component: preloadableRoute(() => import('@/views/library/MemoryGraphView.vue')),
        },
        {
          path: 'chinese',
          component: () => import('@/views/chinese/ChineseWorkspaceShell.vue'),
          meta: { chineseWorkspace: true },
          children: [
            {
              path: '',
              name: 'chinese-home',
              component: preloadableRoute(() => import('@/views/chinese/ChineseWorkspaceHome.vue')),
            },
            {
              path: 'coach',
              name: 'chinese-coach',
              component: preloadableRoute(() => import('@/views/chinese/ChineseCoachView.vue')),
            },
            {
              path: 'practices',
              name: 'chinese-practices',
              component: preloadableRoute(() => import('@/views/chinese/ChinesePracticesView.vue')),
            },
            {
              path: 'composition',
              name: 'chinese-composition',
              component: loadComposition,
            },
            {
              path: 'composition/essay',
              name: 'chinese-composition-essay',
              component: loadComposition,
              props: { mode: 'essay' },
              beforeEnter: (to) => (to.query.tab === 'history' ? true : essayFlowRedirect(to)),
            },
            {
              path: 'composition/outline',
              name: 'chinese-composition-outline',
              redirect: (to) => outlineStepRedirect(to),
            },
            {
              path: 'materials',
              name: 'chinese-materials',
              component: preloadableRoute(() => import('@/views/chinese/MaterialsView.vue')),
            },
            {
              path: 'materials/new',
              name: 'chinese-material-create',
              component: preloadableRoute(() => import('@/views/chinese/MaterialCreateView.vue')),
            },
            {
              path: 'dictation',
              name: 'chinese-dictation',
              component: preloadableRoute(() => import('@/views/chinese/DictationView.vue')),
            },
            {
              path: 'dictation/review',
              name: 'chinese-dictation-review',
              component: preloadableRoute(() => import('@/views/chinese/DictationView.vue')),
              props: { mode: 'review' },
            },
            {
              path: 'dictation/due',
              name: 'chinese-dictation-due',
              component: preloadableRoute(() => import('@/views/chinese/DictationView.vue')),
              props: { mode: 'due' },
            },
          ],
        },
        {
          path: 'math/lab',
          name: 'math-lab',
          component: preloadableRoute(() => import('@/views/math/MathLabView.vue')),
        },
        {
          path: 'math/solve',
          name: 'math-solve',
          component: preloadableRoute(() => import('@/views/math/MathSolveView.vue')),
        },
        {
          path: 'math/diagnose',
          name: 'math-diagnose',
          component: preloadableRoute(() => import('@/views/math/DiagnoseView.vue')),
        },
        {
          path: 'math/daily',
          name: 'math-daily',
          component: preloadableRoute(() => import('@/views/math/DailyMathView.vue')),
        },
        {
          path: 'math/variant',
          name: 'math-variant',
          component: preloadableRoute(() => import('@/views/math/VariantView.vue')),
        },
        {
          path: 'math/mistakes',
          name: 'math-mistakes',
          component: preloadableRoute(() => import('@/views/math/MistakesView.vue')),
        },
        {
          path: 'math/bank',
          name: 'math-bank',
          component: preloadableRoute(() => import('@/views/math/MathBankView.vue')),
        },
        {
          path: 'math/bank/intake',
          name: 'math-bank-intake',
          component: preloadableRoute(() => import('@/views/math/MathBankIntakeView.vue')),
        },
        {
          path: 'math/bank/:sourceKey',
          name: 'math-bank-question',
          component: preloadableRoute(() => import('@/views/math/MathBankQuestionView.vue')),
        },
        {
          path: 'english/words',
          name: 'english-words',
          component: preloadableRoute(() => import('@/views/english/WordsView.vue')),
        },
        {
          path: 'english/practice',
          name: 'english-practice',
          component: preloadableRoute(() => import('@/views/english/PracticeView.vue')),
        },
        {
          path: 'english/writing',
          name: 'english-writing',
          component: loadEnglishWriting,
        },
        {
          path: 'english/writing/continuation',
          name: 'english-writing-continuation',
          component: loadEnglishWriting,
          props: { mode: 'continuation' },
        },
        {
          path: 'english/writing/letter',
          name: 'english-writing-letter',
          component: loadEnglishWriting,
          props: { mode: 'letter' },
        },
        {
          path: 'profile',
          name: 'profile',
          component: preloadableRoute(() => import('@/views/ProfileView.vue')),
        },
        {
          path: 'account/redeem',
          name: 'account-redeem',
          component: preloadableRoute(() => import('@/views/account/RedeemView.vue')),
        },
        {
          path: 'account/plans',
          name: 'account-plans',
          component: preloadableRoute(() => import('@/views/account/PlansView.vue')),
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
