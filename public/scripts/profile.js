/**
 * 个人信息页逻辑 (ViewModel)
 * 职责：认证检查、数据加载、Tab 切换、设置密码、退出登录
 */
(function () {
    var redirecting = false;
    var userDetail = null;

    function handle401() {
        if (redirecting) return;
        redirecting = true;
        window.location.replace('/login.html');
    }

    function authFetch(url, options) {
        var opts = Object.assign({ credentials: 'same-origin' }, options || {});
        opts.headers = Object.assign({ 'Accept': 'application/json' }, (options && options.headers) || {});
        return fetch(url, opts).then(function (res) {
            if (res.status === 401) {
                handle401();
                throw new Error('unauthorized');
            }
            if (!res.ok) {
                return res.json().catch(function () { return {}; }).then(function (data) {
                    throw new Error((data.error && data.error.message) || data.detail || 'request_failed');
                });
            }
            return res.json();
        });
    }

    /* ---- Tab 切换 ---- */
    function initTabs() {
        var tabs = document.querySelectorAll('#tab-nav .m-tab');
        tabs.forEach(function (tab) {
            tab.addEventListener('click', function () {
                var target = this.getAttribute('data-tab');
                tabs.forEach(function (t) { t.classList.remove('m-tab-active'); });
                this.classList.add('m-tab-active');
                document.querySelectorAll('.m-tab-panel').forEach(function (p) {
                    p.classList.remove('m-tab-panel-active');
                });
                var panel = document.getElementById('panel-' + target);
                if (panel) panel.classList.add('m-tab-panel-active');
            });
        });
    }

    function isAllowedAvatar(url) {
        try {
            var parsed = new URL(url);
            return parsed.protocol === 'https:' && (
                parsed.hostname === 'lh3.google.com' ||
                parsed.hostname === 'avatars.githubusercontent.com' ||
                parsed.hostname.endsWith('.googleusercontent.com')
            );
        } catch (_) {
            return false;
        }
    }

    function createAvatar(url, className) {
        if (!url || !isAllowedAvatar(url)) return null;
        var img = document.createElement('img');
        img.src = url;
        img.alt = 'avatar';
        img.className = className;
        img.referrerPolicy = 'no-referrer';
        return img;
    }

    /* ---- 渲染头像 ---- */
    function renderHeaderAvatar(detail) {
        var container = document.getElementById('header-avatar');
        container.textContent = '';
        var avatarUrl = null;
        (detail.oauth_accounts || []).forEach(function (account) {
            avatarUrl = avatarUrl || account.provider_avatar_url;
        });
        var image = createAvatar(avatarUrl, 'm-avatar');
        if (image) {
            container.appendChild(image);
        } else {
            var placeholder = document.createElement('div');
            placeholder.className = 'm-avatar-placeholder';
            placeholder.textContent = (detail.username || '?').charAt(0).toUpperCase();
            container.appendChild(placeholder);
        }
    }

    /* ---- 渲染 OAuth 账号 ---- */
    function renderOAuthAccounts(accounts) {
        var container = document.getElementById('oauth-accounts');
        container.textContent = '';
        if (!accounts || accounts.length === 0) {
            var empty = document.createElement('p');
            empty.className = 'text-sm text-slate-400 py-3';
            empty.textContent = '暂无关联的第三方账号';
            container.appendChild(empty);
            return;
        }
        accounts.forEach(function (oa) {
            var row = document.createElement('div');
            row.className = 'flex items-center gap-3 py-3';
            var providerLabels = {
                google: 'Google',
                github: 'GitHub'
            };
            var providerLabel = providerLabels[oa.provider] || oa.provider;
            var image = createAvatar(oa.provider_avatar_url, 'w-10 h-10 rounded-full object-cover flex-shrink-0');
            if (image) {
                row.appendChild(image);
            } else {
                var placeholder = document.createElement('div');
                placeholder.className = 'w-10 h-10 rounded-full bg-slate-100';
                row.appendChild(placeholder);
            }

            var details = document.createElement('div');
            details.className = 'min-w-0 flex-1';
            var name = document.createElement('div');
            name.className = 'text-sm font-medium text-slate-900 truncate';
            name.textContent = oa.provider_name || oa.provider_username || providerLabel;
            var email = document.createElement('div');
            email.className = 'text-xs text-slate-400 truncate';
            email.textContent = oa.provider_email || '-';
            details.appendChild(name);
            if (oa.provider_username) {
                var username = document.createElement('div');
                username.className = 'text-xs text-slate-500 truncate';
                username.textContent = '@' + oa.provider_username;
                details.appendChild(username);
            }
            details.appendChild(email);
            if (oa.created_at) {
                var boundAt = document.createElement('div');
                boundAt.className = 'text-xs text-slate-400 truncate';
                boundAt.textContent = '绑定时间：' + oa.created_at;
                details.appendChild(boundAt);
            }

            var badge = document.createElement('span');
            badge.className = 'text-xs text-slate-400 flex-shrink-0';
            badge.textContent = providerLabel;
            row.appendChild(details);
            row.appendChild(badge);
            container.appendChild(row);
        });
    }

    /* ---- 渲染密码区域 ---- */
    function renderPasswordSection(hasPassword, hasOAuth) {
        var setSection = document.getElementById('set-password-section');
        var doneSection = document.getElementById('password-set-section');
        if (hasOAuth && !hasPassword) {
            setSection.classList.remove('hidden');
            doneSection.classList.add('hidden');
        } else if (hasOAuth && hasPassword) {
            setSection.classList.add('hidden');
            doneSection.classList.remove('hidden');
        } else {
            setSection.classList.add('hidden');
            doneSection.classList.add('hidden');
        }
    }

    /* ---- 加载用户信息 ---- */
    function loadUserInfo() {
        var loading = document.getElementById('loading');
        var mainContent = document.getElementById('main-content');
        loading.classList.remove('hidden');
        mainContent.classList.add('hidden');

        authFetch('/users/me/detail')
            .then(function (detail) {
                userDetail = detail;
                document.getElementById('header-username').textContent = detail.username;
                renderHeaderAvatar(detail);

                document.getElementById('info-username').textContent = detail.username;
                document.getElementById('info-email').textContent = detail.email;
                document.getElementById('info-role').textContent = detail.role;
                document.getElementById('info-created').textContent = detail.created_at;

                renderOAuthAccounts(detail.oauth_accounts);
                renderPasswordSection(detail.has_password, detail.oauth_accounts && detail.oauth_accounts.length > 0);

                loading.classList.add('hidden');
                mainContent.classList.remove('hidden');
                loadGeoInfo();
            })
            .catch(function (err) {
                if (err.message !== 'unauthorized') {
                    loading.classList.add('hidden');
                    showAlert('获取用户信息失败', 'error');
                }
            });
    }

    /* ---- 加载地理信息 ---- */
    function loadGeoInfo() {
        var geoLoading = document.getElementById('geo-loading');
        var geoContent = document.getElementById('geo-content');
        var geoError = document.getElementById('geo-error');
        geoLoading.classList.remove('hidden');
        geoContent.classList.add('hidden');
        geoError.classList.add('hidden');

        authFetch('/users/me/geo')
            .then(function (geo) {
                document.getElementById('geo-ip').textContent = geo.ip || '-';
                document.getElementById('geo-country').textContent = geo.country || '-';
                document.getElementById('geo-city').textContent = geo.city || '-';
                document.getElementById('geo-timezone').textContent = geo.timezone || '-';
                geoLoading.classList.add('hidden');
                geoContent.classList.remove('hidden');
            })
            .catch(function (err) {
                if (err.message !== 'unauthorized') {
                    geoLoading.classList.add('hidden');
                    showAlert('获取地理位置失败', 'error');
                    geoError.classList.remove('hidden');
                }
            });
    }

    /* ---- 事件绑定 ---- */
    document.getElementById('geo-retry-btn').addEventListener('click', loadGeoInfo);

    document.getElementById('set-password-form').addEventListener('submit', function (e) {
        e.preventDefault();
        var pw = document.getElementById('new-password').value;
        var cpw = document.getElementById('confirm-password').value;
        if (pw.length < 8) {
            showAlert('密码长度至少为 8 个字符', 'error');
            return;
        }
        if (pw !== cpw) {
            showAlert('两次输入的密码不一致', 'error');
            return;
        }
        var btn = this.querySelector('button[type="submit"]');
        btn.disabled = true;
        btn.textContent = '设置中...';
        authFetch('/users/me/password', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ password: pw })
        })
        .then(function () {
            showAlert('密码设置成功', 'success');
            renderPasswordSection(true, true);
        })
        .catch(function (err) {
            if (err.message !== 'unauthorized') {
                showAlert(err.message || '设置密码失败', 'error');
            }
        })
        .finally(function () {
            btn.disabled = false;
            btn.textContent = '设置密码';
        });
    });

    document.getElementById('logout-btn').addEventListener('click', function () {
        var btn = this;
        btn.disabled = true;
        btn.textContent = '退出中...';
        fetch('/auth/logout', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: '{}'
        })
        .catch(function () {})
        .finally(function () {
            window.location.replace('/login.html');
        });
    });

    initTabs();
    loadUserInfo();
})();
