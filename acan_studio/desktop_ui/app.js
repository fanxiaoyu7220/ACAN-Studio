(() => {
  const state = {
    mode: "下载视频",
    logCursor: 0,
    working: false,
    lastCommand: "",
    lastRevealPath: "",
    cookieSource: "不使用",
    authTab: "sms",
    smsCooldown: 0,
    smsTimer: null,
    auth: null,
    pollTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function showAlert(title, message) {
    $("alert-title").textContent = title || "提示";
    $("alert-message").textContent = message || "";
    $("modal-alert").hidden = false;
  }

  function openModal(id) {
    $(id).hidden = false;
  }

  function closeModal(id) {
    $(id).hidden = true;
  }

  function setStatus(statusKind, text) {
    const pill = $("status-pill");
    pill.className = `status-pill status-${statusKind || "idle"}`;
    $("status-text").textContent = text || "准备就绪";
  }

  function syncWorkingUI(isWorking) {
    state.working = isWorking;
    $("btn-start-online").disabled = isWorking;
    $("btn-cancel-task").hidden = !isWorking;
    $("btn-cancel-task").disabled = !isWorking;
    if ($("task-dock")) {
      $("task-dock").classList.toggle("is-active", isWorking);
    }
    document.querySelectorAll(".studio-card").forEach((el) => {
      el.disabled = isWorking;
    });
  }

  function appendLogs(lines) {
    if (!lines || !lines.length) return;
    const box = $("log-console");
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 48;
    const text = lines.join("\n") + "\n";
    box.textContent += text;
    if (nearBottom) {
      box.scrollTop = box.scrollHeight;
    }
    const lastLine = lines[lines.length - 1];
    if (lastLine && $("latest-log-hint")) {
      $("latest-log-hint").textContent = lastLine.replace(/^\[\d{2}:\d{2}:\d{2}\]\s*/, "");
    }
  }

  function renderEnvChecks(checks) {
    const grid = $("env-grid");
    if (!checks || !checks.length) return;
    grid.innerHTML = "";
    checks.forEach((item) => {
      const div = document.createElement("div");
      div.className = "env-item";
      const label = document.createElement("span");
      label.textContent = item.label;
      const badge = document.createElement("span");
      badge.className = item.ok ? "env-ok" : "env-warn";
      badge.textContent = item.ok ? "✓ 正常" : "⚠ 需注意";
      div.appendChild(label);
      div.appendChild(badge);
      grid.appendChild(div);
    });
  }

  async function pollState() {
    if (!api()) return;
    try {
      const data = await api().get_state(state.logCursor);
      if (!data) return;

      if (data.version) $("version-badge").textContent = `光匣 · v${data.version}`;
      if (data.downloadDir) $("library-path-top").textContent = `素材库：${data.downloadDir}`;
      if (typeof data.logTotal === "number") state.logCursor = data.logTotal;
      if (data.logs && data.logs.length) appendLogs(data.logs);

      setStatus(data.statusKind, data.statusText);
      syncWorkingUI(Boolean(data.working));

      const pct = Math.max(0, Math.min(100, Number(data.progressPercent || 0)));
      $("progress-fill").style.width = `${pct.toFixed(1)}%`;
      $("progress-pct").textContent = (data.working || pct > 0) ? `${pct.toFixed(1)}%` : "";
      $("progress-label").textContent = data.progressText || "准备就绪";

      if (data.envChecks) renderEnvChecks(data.envChecks);
      if (data.auth) renderAuth(data.auth);

      state.lastCommand = data.lastCommand || "";
      state.lastRevealPath = data.lastRevealPath || "";
      $("btn-reveal-last").disabled = !state.lastRevealPath;

      if (data.pendingAlert) {
        showAlert(data.pendingAlert.title, data.pendingAlert.message);
      }
    } catch (err) {
      console.error(err);
    } finally {
      const interval = state.working ? 160 : 500;
      state.pollTimer = setTimeout(pollState, interval);
    }
  }

  function renderAuth(auth) {
    state.auth = auth;
    const badge = $("account-badge");
    const label = $("account-label");
    const sub = $("account-sub");
    const avatar = $("account-avatar");
    if (!auth || !auth.loggedIn || !auth.user) {
      badge.textContent = "未登录";
      badge.className = "account-badge";
      label.textContent = "登录 / 注册";
      if (sub) sub.textContent = "登录解锁每日免费额度";
      if (avatar) avatar.textContent = "L";
      return;
    }
    const u = auth.user;
    const display = u.nickname || u.displayAccount || u.maskedPhone || u.phone || u.email || "创作者";
    label.textContent = display;
    if (avatar) avatar.textContent = display.trim().charAt(0).toUpperCase() || "U";
    if (u.plan === "pro") {
      badge.textContent = "PRO";
      badge.className = "account-badge is-pro";
      if (sub) sub.textContent = "Pro 会员 · 无限次畅用";
    } else {
      badge.textContent = `剩 ${u.remainingQuota} 次`;
      badge.className = "account-badge";
      if (sub) sub.textContent = `免费版 · 今日可用 ${u.remainingQuota}/${u.dailyLimit}`;
    }
  }

  function syncAuthTabUI() {
    const tab = state.authTab;
    document.querySelectorAll("#auth-mode-seg button").forEach((b) => {
      b.classList.toggle("active", b.dataset.authTab === tab);
    });
    const isSms = tab === "sms";
    const isReg = tab === "register";
    $("auth-sms-group").style.display = isSms ? "flex" : "none";
    $("auth-password-group").style.display = isSms ? "none" : "flex";
    $("auth-nickname-group").style.display = isReg ? "flex" : "none";
    $("btn-auth-submit").textContent = isSms ? "验证并登录" : (isReg ? "注册并登录" : "密码登录");
    $("auth-modal-title").textContent = isSms ? "手机号快捷登录" : (isReg ? "注册 LumaBox 账号" : "密码登录 LumaBox");
    const isRemote = Boolean(state.auth && state.auth.isRemote);
    if (isRemote) {
      $("auth-env-hint").textContent = `已连接云端鉴权服务器：${state.auth.apiBaseUrl}`;
    } else if (isSms) {
      $("auth-env-hint").textContent = "未注册手机号验证后自动创建账号（本地测试模式，点击获取验证码可见测试码）。";
    } else {
      $("auth-env-hint").textContent = "使用 11 位手机号与密码登录（本地测试模式，已预留服务端 HTTPS API 接口）。";
    }
    $("auth-error").hidden = true;
    if (!isSms) $("auth-sms-hint").hidden = true;
  }

  function startSmsCooldown(seconds) {
    if (state.smsTimer) clearInterval(state.smsTimer);
    state.smsCooldown = seconds;
    const btn = $("btn-send-sms");
    const tick = () => {
      if (state.smsCooldown <= 0) {
        clearInterval(state.smsTimer);
        state.smsTimer = null;
        btn.disabled = false;
        btn.textContent = "获取验证码";
        return;
      }
      btn.disabled = true;
      btn.textContent = `${state.smsCooldown}s 后重发`;
      state.smsCooldown -= 1;
    };
    tick();
    state.smsTimer = setInterval(tick, 1000);
  }

  function openAuthModal(noticeMsg) {
    const auth = state.auth;
    const loggedIn = Boolean(auth && auth.loggedIn && auth.user);
    $("auth-guest-view").hidden = loggedIn;
    $("auth-user-view").hidden = !loggedIn;
    $("auth-error").hidden = true;
    $("acct-upgrade-msg").hidden = true;

    if (!loggedIn) {
      syncAuthTabUI();
      $("btn-demo-login").style.display = auth && auth.isRemote ? "none" : "inline-flex";
      if (noticeMsg) {
        $("auth-error").textContent = noticeMsg;
        $("auth-error").hidden = false;
      }
    } else {
      const u = auth.user;
      $("auth-modal-title").textContent = "账号与会员中心";
      $("acct-nickname").textContent = u.nickname || u.displayAccount || u.maskedPhone || u.phone || u.email;
      $("acct-phone").textContent = u.displayAccount || u.maskedPhone || u.phone || u.email || "";
      const isPro = u.plan === "pro";
      $("acct-plan-badge").textContent = isPro ? "PRO 会员" : "免费版";
      $("acct-plan-badge").className = `plan-pill ${isPro ? "plan-pro" : "plan-free"}`;
      if (isPro) {
        const exp = u.planExpiresAt ? (u.planExpiresAt === "永久有效" ? "永久有效" : `有效期至 ${u.planExpiresAt}`) : "无限次使用";
        $("acct-quota-text").textContent = `无限次 · ${exp}`;
        $("acct-quota-fill").style.width = "100%";
        $("btn-toggle-pro").textContent = "切回免费版（测试）";
      } else {
        const rem = u.remainingQuota ?? 0;
        const lim = u.dailyLimit || 5;
        $("acct-quota-text").textContent = `${rem} / ${lim} 次`;
        $("acct-quota-fill").style.width = `${Math.max(0, Math.min(100, (rem / lim) * 100))}%`;
        $("btn-toggle-pro").textContent = "测试体验 Pro";
      }
      $("btn-toggle-pro").style.display = auth.isRemote ? "none" : "inline-flex";
      $("redeem-feedback").hidden = true;
      $("acct-server-mode").textContent = auth.isRemote
        ? `云端鉴权：${auth.apiBaseUrl}`
        : "本地测试环境 · 支持兑换码升级 Pro 会员";
      if (noticeMsg) {
        $("acct-upgrade-msg").textContent = noticeMsg;
        $("acct-upgrade-msg").hidden = false;
      }
    }
    openModal("modal-auth");
  }

  function handleActionGate(res) {
    if (!res || res.ok) return false;
    if (res.authRequired) {
      openAuthModal(res.error);
      return true;
    }
    if (res.upgradeRequired) {
      openAuthModal(res.error);
      return true;
    }
    if (res.error) {
      showAlert("提示", res.error);
      return true;
    }
    return false;
  }

  function updateCookieRows(source) {
    state.cookieSource = source;
    document.querySelectorAll("#cookie-source-seg button").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.val === source);
    });
    $("cookie-browser-row").style.display = source === "浏览器" ? "flex" : "none";
    $("cookie-txt-row").style.display = source === "Cookies.txt" ? "flex" : "none";
  }

  function initEvents() {
    // Sidebar Navigation
    const pageMeta = {
      online: ["视频素材提取", "支持 YouTube · B站 · 抖音 · 小红书 · 微博 · 芒果TV"],
      local: ["本地创作工坊", "4K 画质增强 · 精准压缩 · 离线语音转文字 · 音频提取"],
      env: ["系统与权限状态", "内置工具链健康检测与 Cookie 授权管理"],
    };
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        document.querySelectorAll(".nav-item").forEach((t) => t.classList.toggle("active", t === btn));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
        if (pageMeta[target]) {
          $("page-title").textContent = pageMeta[target][0];
          $("page-subtitle").textContent = pageMeta[target][1];
        }
      });
    });

    // Mode cards
    document.querySelectorAll("#mode-pills .mode-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.mode = btn.dataset.mode;
        document.querySelectorAll("#mode-pills .mode-card").forEach((p) => p.classList.toggle("active", p === btn));
      });
    });

    // Live platform preview
    let previewTimer = null;
    $("url-input").addEventListener("input", () => {
      clearTimeout(previewTimer);
      previewTimer = setTimeout(async () => {
        if (!api()) return;
        const info = await api().preview_url($("url-input").value);
        $("platform-badge").textContent = info.platform ? `平台：${info.platform}` : "等待链接";
        $("content-type-badge").textContent = `类型：${info.contentType || "未知"}`;
      }, 120);
    });

    $("btn-clear-url").addEventListener("click", () => {
      $("url-input").value = "";
      $("platform-badge").textContent = "等待链接";
      $("content-type-badge").textContent = "类型：未知";
    });

    $("btn-start-online").addEventListener("click", async () => {
      if (!api()) return;
      const res = await api().start_online_task($("url-input").value, state.mode);
      handleActionGate(res);
    });

    $("btn-cancel-task").addEventListener("click", async () => {
      if (api()) await api().cancel_task();
    });

    $("btn-open-library").addEventListener("click", async () => {
      if (api()) await api().open_library();
    });

    $("btn-open-platform").addEventListener("click", async () => {
      if (api()) await api().open_current_platform();
    });

    $("btn-reveal-last").addEventListener("click", async () => {
      if (api()) await api().reveal_last_file();
    });

    $("btn-toggle-log").addEventListener("click", () => {
      openModal("modal-logs");
      const box = $("log-console");
      box.scrollTop = box.scrollHeight;
    });

    $("btn-recheck-env").addEventListener("click", async () => {
      if (api()) await api().recheck_env();
    });

    $("btn-refresh-cookie").addEventListener("click", async () => {
      if (!api()) return;
      const res = await api().check_cookie_status();
      if (res && res.message) showAlert("Cookie 状态", res.message);
    });

    $("btn-copy-log").addEventListener("click", async () => {
      const text = $("log-console").textContent.trim();
      if (!text) return showAlert("提示", "日志为空，暂无内容可复制。");
      if (api()) await api().copy_text(text);
    });

    $("btn-copy-cmd").addEventListener("click", async () => {
      if (!state.lastCommand) return showAlert("提示", "暂无可复制命令，请先执行一次下载任务。");
      if (api()) await api().copy_text(state.lastCommand);
    });

    $("btn-clear-log").addEventListener("click", async () => {
      $("log-console").textContent = "";
      if (api()) await api().clear_logs();
    });

    // Local tools
    $("btn-extract-mp3").addEventListener("click", async () => {
      if (api()) handleActionGate(await api().start_extract_mp3());
    });

    $("btn-mp3-wav").addEventListener("click", async () => {
      if (api()) handleActionGate(await api().start_mp3_to_wav());
    });

    $("btn-local-transcript").addEventListener("click", async () => {
      if (api()) handleActionGate(await api().start_local_transcript());
    });

    $("btn-compress").addEventListener("click", () => openModal("modal-compress"));
    document.querySelectorAll(".pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("compress-mb-input").value = btn.dataset.mb;
      });
    });
    $("btn-confirm-compress").addEventListener("click", async () => {
      const mb = parseFloat($("compress-mb-input").value);
      if (!mb || mb <= 0) return showAlert("输入错误", "请输入大于 0 的数字（MB）。");
      closeModal("modal-compress");
      if (api()) {
        handleActionGate(await api().start_compress_video(mb));
      }
    });

    $("btn-enhance-4k").addEventListener("click", () => openModal("modal-enhance"));
    $("btn-confirm-enhance").addEventListener("click", async () => {
      const checked = document.querySelector('input[name="enhance-mode"]:checked');
      const mode = checked ? checked.value : "4K增强";
      closeModal("modal-enhance");
      if (api()) {
        handleActionGate(await api().start_enhance_video(mode));
      }
    });

    // Account & Auth Modal
    $("btn-account").addEventListener("click", () => openAuthModal(""));

    document.querySelectorAll("#auth-mode-seg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.authTab = btn.dataset.authTab;
        syncAuthTabUI();
      });
    });

    $("btn-send-sms").addEventListener("click", async () => {
      if (!api() || state.smsCooldown > 0) return;
      const phone = $("auth-phone").value.trim();
      $("auth-error").hidden = true;
      const res = await api().auth_send_sms(phone);
      if (res && res.ok) {
        startSmsCooldown(60);
        $("auth-sms-hint").textContent = res.message || "验证码已发送。";
        $("auth-sms-hint").hidden = false;
        if (res.debugCode) {
          $("auth-sms-code").value = res.debugCode;
        }
      } else {
        $("auth-error").textContent = (res && res.message) || "验证码发送失败。";
        $("auth-error").hidden = false;
      }
    });

    $("btn-auth-submit").addEventListener("click", async () => {
      if (!api()) return;
      const phone = $("auth-phone").value.trim();
      const code = $("auth-sms-code").value.trim();
      const password = $("auth-password").value;
      const nickname = $("auth-nickname").value.trim();
      let res = null;
      if (state.authTab === "sms") {
        res = await api().auth_login_sms(phone, code, nickname);
      } else if (state.authTab === "register") {
        res = await api().auth_register(phone, password, nickname);
      } else {
        res = await api().auth_login(phone, password);
      }
      if (res && res.auth) renderAuth(res.auth);
      if (res && res.ok) {
        $("auth-sms-hint").hidden = true;
        closeModal("modal-auth");
      } else {
        $("auth-error").textContent = (res && res.message) || "操作失败。";
        $("auth-error").hidden = false;
      }
    });

    $("btn-demo-login").addEventListener("click", async () => {
      if (!api()) return;
      const demoPhone = "13800138000";
      const demoPass = "luma123456";
      let res = await api().auth_login(demoPhone, demoPass);
      if (!res || !res.ok) {
        res = await api().auth_register(demoPhone, demoPass, "测试创作者");
      }
      if (res && res.auth) renderAuth(res.auth);
      if (res && res.ok) closeModal("modal-auth");
    });

    $("btn-auth-logout").addEventListener("click", async () => {
      if (!api()) return;
      const res = await api().auth_logout();
      if (res && res.auth) renderAuth(res.auth);
      closeModal("modal-auth");
    });

    $("btn-redeem-code").addEventListener("click", async () => {
      if (!api()) return;
      const input = $("redeem-code-input");
      const code = input.value.trim();
      const fb = $("redeem-feedback");
      if (!code) {
        fb.textContent = "请输入兑换码（例如 LUMA-XXXX-XXXX-XXXX-XXXX）。";
        fb.className = "auth-info-hint redeem-feedback-err";
        fb.hidden = false;
        return;
      }
      const res = await api().auth_redeem_code(code);
      if (res && res.auth) {
        renderAuth(res.auth);
        openAuthModal("");
      }
      fb.textContent = (res && res.message) || (res && res.ok ? "兑换成功！" : "兑换失败。");
      fb.className = `auth-info-hint ${res && res.ok ? "redeem-feedback-ok" : "redeem-feedback-err"}`;
      fb.hidden = false;
      if (res && res.ok) {
        input.value = "";
      }
    });

    $("btn-toggle-pro").addEventListener("click", async () => {
      if (!api()) return;
      const res = await api().auth_toggle_demo_pro();
      if (res && res.auth) renderAuth(res.auth);
      if (res && res.ok) {
        openAuthModal(res.message);
      } else if (res && res.message) {
        showAlert("会员提示", res.message);
      }
    });

    // Settings modal
    $("btn-open-settings").addEventListener("click", async () => {
      if (!api()) return;
      const s = await api().get_settings();
      $("set-download-dir").value = s.download_dir || "";
      $("set-hw-accel").checked = Boolean(s.use_hardware_accel);
      $("set-browser").value = s.browser || "自动";
      $("set-cookies-txt").value = s.cookies_txt || "";
      $("set-auth-api-url").value = s.auth_api_url || "";
      updateCookieRows(s.cookie_source || "不使用");
      openModal("modal-settings");
    });

    document.querySelectorAll("#cookie-source-seg button").forEach((btn) => {
      btn.addEventListener("click", () => updateCookieRows(btn.dataset.val));
    });

    $("btn-pick-dir").addEventListener("click", async () => {
      if (!api()) return;
      const folder = await api().pick_directory($("set-download-dir").value);
      if (folder) $("set-download-dir").value = folder;
    });

    $("btn-pick-cookies").addEventListener("click", async () => {
      if (!api()) return;
      const file = await api().pick_cookies_file();
      if (file) {
        $("set-cookies-txt").value = file;
        updateCookieRows("Cookies.txt");
      }
    });

    $("btn-fda").addEventListener("click", async () => {
      if (api()) {
        const res = await api().open_full_disk_access();
        if (res && res.message) showAlert("完全磁盘访问权限", res.message);
      }
    });

    $("btn-save-settings").addEventListener("click", async () => {
      if (!api()) return;
      await api().save_settings_payload({
        download_dir: $("set-download-dir").value,
        use_hardware_accel: $("set-hw-accel").checked,
        browser: $("set-browser").value,
        cookie_source: state.cookieSource,
        cookies_txt: $("set-cookies-txt").value,
        auth_api_url: $("set-auth-api-url").value.trim(),
      });
      closeModal("modal-settings");
    });

    // Close modals
    document.querySelectorAll("[data-close]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });
  }

  window.addEventListener("pywebviewready", () => {
    initEvents();
    pollState();
  });
})();
