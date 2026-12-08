// Bind invalidation to the request's token, so late responses cannot log out a new session.
export const SESSION_EXPIRED = '登录已过期或失效，请重新登录后再操作。'
export function invalidatesSession(status: number, path: string, sentToken: string, currentToken: string): boolean {
  return status === 401 && path !== '/auth/login' && !!sentToken && sentToken === currentToken
}
