import axios from 'axios'
import { ElMessage } from 'element-plus'

declare module 'axios' {
  interface AxiosRequestConfig {
    /** 静默失败：用于「预览降级」等辅助请求，错误由调用方自行兜底，不弹全局提示 */
    silent?: boolean
  }
}

// 统一 axios 实例：baseURL 走 vite proxy 的 /api 前缀
const request = axios.create({
  baseURL: '/api',
  timeout: 30000
})

// 请求拦截：自动携带登录令牌
request.interceptors.request.use((config) => {
  const token = localStorage.getItem('aiops_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截：401 统一跳登录；其余错误统一弹出后端返回的信息
request.interceptors.response.use(
  (response) => response,
  (error) => {
    // 主动取消（如取消一键生成）：静默结束，不弹出全局错误提示
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      return Promise.reject(error)
    }
    if (error.response?.status === 401) {
      localStorage.removeItem('aiops_token')
      if (location.pathname !== '/login') {
        location.href = '/login'
      }
    }
    const detail =
      error.response?.data?.detail ?? error.response?.data?.message ?? error.message ?? '请求失败'
    if (!error.config?.silent) {
      ElMessage.error(typeof detail === 'string' ? detail : JSON.stringify(detail))
    }
    return Promise.reject(error)
  }
)

export default request
