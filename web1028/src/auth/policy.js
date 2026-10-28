// Server owns identity; route metadata only defines the requested workspace.
export function routeDecision(to, user) {
  const home = user ? `/${user.role}/home` : '/login'
  if (to.path === '/login') return user ? home : true
  if (!user) return { path: '/login', query: { redirect: to.fullPath } }
  if (to.meta.role && to.meta.role !== user.role) return { path: home, query: { access: 'denied' } }
  return true
}
export function loginDestination(redirect, user, resolve) {
  if (typeof redirect !== 'string' || !redirect.startsWith('/') || redirect.startsWith('//')) return `/${user.role}/home`
  const route = resolve(redirect)
  return route.meta.role === user.role ? route.fullPath : `/${user.role}/home`
}
