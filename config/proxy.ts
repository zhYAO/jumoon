/**
 * 开发代理：对齐后端 FastAPI `/admin-api`
 */
export default {
  '/admin-api': {
    target: 'http://127.0.0.1:8000',
    // 保留浏览器的 Origin，供 FastAPI 校验同源写请求。
    changeOrigin: false,
  },
};
