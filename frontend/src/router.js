import { createRouter, createWebHistory } from 'vue-router'
import Dashboard from './views/Dashboard.vue'
import ListView from './views/ListView.vue'
import Login from './views/Login.vue'
import Profile from './views/Profile.vue'
import AdminView from './views/AdminView.vue';
import PendingView from './views/PendingView.vue';
import LockedView from './views/LockedView.vue';
import ResetPassword from './views/ResetPassword.vue';
import PublicListView from './views/PublicListView.vue';
import DeleteAccount from './views/DeleteAccount.vue';
import { extractInviteCodeFromInput, savePendingInviteCode } from './utils/inviteService';
import { extractRecipeUrlFromInput } from './utils/clientRecipeParser';

const routes = [
  {
    path: '/delete-account',
    name: 'DeleteAccount',
    component: DeleteAccount
  },
  {
    path: '/konto-loeschen',
    redirect: '/delete-account'
  },
  {
    path: '/login',
    name: 'Login',
    component: Login
  },
  {
    path: '/s/:token',
    name: 'PublicList',
    component: PublicListView
  },
  {
    path: '/',
    name: 'Dashboard',
    component: Dashboard,
    meta: { requiresAuth: true }
  },
  {
    path: '/list/:id',
    name: 'ListView',
    component: ListView,
    meta: { requiresAuth: true }
  },
  {
  path: '/profile',
  name: 'Profile',
  component: Profile,
  meta: { requiresAuth: true }
  },
  {
    path: '/admin',
    name: 'Admin',
    component: AdminView,
    meta: { requiresAuth: true }
  },
  {
    path: '/pending',
    name: 'Pending',
    component: PendingView,
  },
  {
    path: '/locked',
    name: 'Locked',
    component: LockedView,
  },
  {
    path: '/reset-password',
    name: 'ResetPassword',
    component: ResetPassword,
  },
  {
    path: '/join',
    name: 'JoinList',
    component: Dashboard, // Handled in navigation guard
  },
  {
    path: '/invite/:token',
    name: 'InviteToken',
    component: Dashboard, // Handled in navigation guard
  },
  {
    path: '/lists/invite/:token',
    name: 'ListsInviteToken',
    component: Dashboard, // Handled in navigation guard
  },
  {
    path: '/share-target',
    name: 'ShareTarget',
    component: Dashboard, // Handled in navigation guard
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

// Der "Wächter" vor jedem Seitenwechsel
router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('token');
  const isLoggedIn = token !== null && token !== 'undefined';
  const status = localStorage.getItem('status');

  if (to.name === 'ShareTarget') {
    if (to.query.type === 'image') {
      if (isLoggedIn) {
        next('/');
      } else {
        next('/login');
      }
      return;
    }

    const rawUrl = to.query.url || '';
    const rawText = to.query.text || '';
    const title = to.query.title || '';

    const extractedUrl = extractRecipeUrlFromInput(rawUrl) || extractRecipeUrlFromInput(rawText);

    if (extractedUrl) {
      localStorage.setItem('pending_recipe_import', JSON.stringify({
        url: extractedUrl,
        title: title
      }));
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('ks-pending-recipe-import'));
      }
    }

    if (isLoggedIn) {
      next('/');
    } else {
      next('/login');
    }
    return;
  }

  if (to.name === 'JoinList' || to.name === 'InviteToken' || to.name === 'ListsInviteToken') {
    const code = extractInviteCodeFromInput(to.fullPath) || to.params?.token || to.query?.code;
    if (code) {
      savePendingInviteCode(code);
    }
    if (isLoggedIn) {
      next('/');
    } else {
      next('/login?invited=1');
    }
    return;
  }

  if (to.meta.requiresAuth && !isLoggedIn) {
    next('/login');
  } 
  else if (to.name === 'Login' && isLoggedIn) {
    next('/'); 
  } 
  else if (to.meta.requiresAuth && status === 'pending' && to.name !== 'Pending') {
    next('/pending');
  }
  else if (to.meta.requiresAuth && status === 'locked' && to.name !== 'Locked') {
    next('/locked');
  }
  else {
    next();
  }
})

export default router