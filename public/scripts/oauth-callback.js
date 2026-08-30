/**
 * OAuth 回调页面逻辑
 * 用一次性授权码完成 HttpOnly Cookie 会话建立
 */
(function () {
    var params = new URLSearchParams(window.location.search);
    var code = params.get('code');
    var error = params.get('error');

    if (error) {
        showAlert('第三方登录失败，请重试', 'error', 0);
        setTimeout(function () {
            window.location.replace('/login.html');
        }, 2000);
        return;
    }

    if (!code) {
        showAlert('登录参数缺失，请重新登录', 'error', 0);
        setTimeout(function () {
            window.location.replace('/login.html');
        }, 2000);
        return;
    }

    fetch('/auth/oauth/exchange', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: code })
    })
    .then(function (res) {
        if (!res.ok) {
            return res.json().catch(function () { return {}; }).then(function (data) {
                throw new Error((data.error && data.error.message) || data.detail || '登录失败');
            });
        }
        return res.json();
    })
    .then(function (data) {
        if (data && data.success) {
            window.location.replace('/profile.html');
        } else {
            throw new Error('登录结果不完整');
        }
    })
    .catch(function (err) {
        showAlert(err.message || '登录失败，请重试', 'error', 0);
        setTimeout(function () {
            window.location.replace('/login.html');
        }, 2000);
    });
})();
