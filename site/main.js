(() => {
  // 上线发布时，只需修改下方 4 个链接即可生效：
  const SITE_CONFIG = {
    version: "1.3.5",
    macDownloadUrl: "https://github.com/fanxiaoyu7220/ACAN-Studio/releases/download/v1.3.5/LumaBox-1.3.5-arm64.dmg",
    winDownloadUrl: "https://github.com/fanxiaoyu7220/ACAN-Studio/releases/download/v1.3.5/LumaBox-1.3.5-win-x64-setup.exe",
    shopUrl: "",        // 例如：你的小红书店铺 / 爱发电 / 面包多兑换码购买链接
    contactWechat: "待配置（请在 site/main.js 填入微信号或客服链接）",
  };

  const modal = document.getElementById("info-modal");
  const modalTitle = document.getElementById("modal-title");
  const modalBody = document.getElementById("modal-body");

  function openModal(title, html) {
    modalTitle.textContent = title;
    modalBody.innerHTML = html;
    modal.hidden = false;
  }

  function closeModal() {
    modal.hidden = true;
  }

  document.getElementById("modal-close").addEventListener("click", closeModal);
  document.getElementById("modal-ok").addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });

  document.getElementById("btn-download-mac").addEventListener("click", (e) => {
    if (SITE_CONFIG.macDownloadUrl) {
      e.currentTarget.href = SITE_CONFIG.macDownloadUrl;
      return;
    }
    e.preventDefault();
    openModal(
      `下载光匣 LumaBox v${SITE_CONFIG.version}（macOS）`,
      `<p>安装包已就绪：<code>LumaBox-${SITE_CONFIG.version}-arm64.dmg</code>。</p>
       <p>部署上线前，请将 DMG 上传至 GitHub Releases 或网盘/对象存储，并把直链填入 <code>site/main.js</code> 的 <code>macDownloadUrl</code> 即可开启一键下载。</p>`
    );
  });

  document.getElementById("btn-download-win").addEventListener("click", (e) => {
    if (SITE_CONFIG.winDownloadUrl) {
      e.currentTarget.href = SITE_CONFIG.winDownloadUrl;
      return;
    }
    e.preventDefault();
    openModal(
      `下载光匣 LumaBox v${SITE_CONFIG.version}（Windows 64位）`,
      `<p>将仓库推送到 GitHub 并运行 <strong>Build Windows Installer</strong> 工作流，即可自动生成 <code>LumaBox-${SITE_CONFIG.version}-win-x64-setup.exe</code>。</p>
       <p>把生成的下载直链填入 <code>site/main.js</code> 的 <code>winDownloadUrl</code> 即可让 Windows 客户直接点击下载。</p>`
    );
  });

  document.querySelectorAll(".btn-buy").forEach((btn) => {
    btn.addEventListener("click", () => {
      const plan = btn.dataset.plan || "Pro 会员";
      const price = btn.dataset.price || "";
      if (SITE_CONFIG.shopUrl) {
        window.open(SITE_CONFIG.shopUrl, "_blank", "noopener,noreferrer");
        return;
      }
      openModal(
        `获取 ${plan}（${price}）`,
        `<p>购买后将收到 1 串专属激活码（<code>LUMA-XXXX-XXXX-XXXX-XXXX</code>）。</p>
         <p>打开光匣 LumaBox → 左下角账号中心 → 粘贴兑换码即可 1 秒解锁 Pro 会员。</p>
         <p>客服 / 购码方式：<strong>${SITE_CONFIG.contactWechat}</strong></p>`
      );
    });
  });
})();
