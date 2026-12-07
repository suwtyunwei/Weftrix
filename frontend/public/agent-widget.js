/*!
 * Weftrix Agent Widget Loader
 * 用法：
 * <script src="https://your-weftrix.com/agent-widget.js"
 *         data-agent-id="agent_xxx"
 *         data-token="wwd_xxx"
 *         data-position="bottom-right"></script>
 *
 * 说明：脚本只使用 Widget 专用受限凭证，不会暴露平台管理 API Key。
 */
(function () {
  'use strict'

  var script =
    document.currentScript ||
    (function () {
      var list = document.getElementsByTagName('script')
      return list[list.length - 1]
    })()
  if (!script) return

  var agentId = script.getAttribute('data-agent-id')
  var token = script.getAttribute('data-token')
  if (!agentId || !token) {
    console.warn('[Weftrix] agent-widget.js 缺少 data-agent-id 或 data-token')
    return
  }
  if (document.getElementById('weftrix-agent-widget')) return

  var position = script.getAttribute('data-position') === 'bottom-left' ? 'bottom-left' : 'bottom-right'
  var themeColor = script.getAttribute('data-theme-color') || ''
  var autoOpen = script.getAttribute('data-auto-open') === 'true'
  var userId = script.getAttribute('data-user-id') || ''
  var userName = script.getAttribute('data-user-name') || ''
  var origin = ''
  try {
    origin = new URL(script.src, window.location.href).origin
  } catch (err) {
    console.warn('[Weftrix] 无法解析脚本地址，Widget 未加载')
    return
  }

  var CLOSED_SIZE = 84
  var iframe = document.createElement('iframe')
  iframe.id = 'weftrix-agent-widget'
  iframe.title = 'Weftrix AI 助手'
  iframe.setAttribute('allow', 'clipboard-write')
  var src =
    origin +
    '/embed?agent=' +
    encodeURIComponent(agentId) +
    '&token=' +
    encodeURIComponent(token) +
    '&position=' +
    position +
    '&host=' +
    encodeURIComponent(window.location.origin)
  if (themeColor) src += '&color=' + encodeURIComponent(themeColor)
  if (userId) src += '&user_id=' + encodeURIComponent(userId)
  if (userName) src += '&user_name=' + encodeURIComponent(userName)
  iframe.setAttribute('src', src)

  var style = iframe.style
  style.position = 'fixed'
  style.bottom = '12px'
  if (position === 'bottom-left') {
    style.left = '12px'
  } else {
    style.right = '12px'
  }
  style.width = CLOSED_SIZE + 'px'
  style.height = CLOSED_SIZE + 'px'
  style.border = '0'
  style.background = 'transparent'
  style.zIndex = '2147483000'
  style.colorScheme = 'light'
  style.overflow = 'hidden'
  style.transition = 'width 0.22s ease, height 0.22s ease'
  style.borderRadius = '18px'

  function resize(isOpen, width, height) {
    var maxWidth = Math.max(300, window.innerWidth - 24)
    var maxHeight = Math.max(420, window.innerHeight - 24)
    style.width = isOpen ? Math.min(maxWidth, width || 384) + 'px' : CLOSED_SIZE + 'px'
    style.height = isOpen ? Math.min(maxHeight, height || 600) + 'px' : CLOSED_SIZE + 'px'
    style.borderRadius = isOpen ? '18px' : '50%'
  }

  window.addEventListener('message', function (event) {
    if (event.source !== iframe.contentWindow) return
    var data = event.data || {}
    if (data.type === 'weftrix-widget-state') {
      resize(!!data.open, data.width, data.height)
    }
  })

  document.body.appendChild(iframe)

  if (autoOpen) {
    iframe.addEventListener('load', function () {
      setTimeout(function () {
        if (iframe.contentWindow) {
          iframe.contentWindow.postMessage(
            { type: 'weftrix-widget-toggle', open: true },
            origin
          )
        }
        resize(true)
      }, 400)
    })
  }

  // 对外暴露简单控制 API
  window.WeftrixWidget = {
    open: function () {
      iframe.contentWindow &&
        iframe.contentWindow.postMessage({ type: 'weftrix-widget-toggle', open: true }, origin)
      resize(true)
    },
    close: function () {
      iframe.contentWindow &&
        iframe.contentWindow.postMessage({ type: 'weftrix-widget-toggle', open: false }, origin)
      resize(false)
    },
    destroy: function () {
      if (iframe.parentNode) iframe.parentNode.removeChild(iframe)
    }
  }
})()
