(() => {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    });
  }

  let installPrompt = null;
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isStandalone = window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;

  if (isStandalone) return;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "pwa-install-button";
  button.textContent = "Установить приложение";
  button.setAttribute("aria-label", "Установить Доллания Online");
  button.hidden = true;
  document.body.appendChild(button);

  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    installPrompt = event;
    button.hidden = false;
  });

  if (isIOS) button.hidden = false;

  button.addEventListener("click", async () => {
    if (installPrompt) {
      installPrompt.prompt();
      await installPrompt.userChoice;
      installPrompt = null;
      button.hidden = true;
      return;
    }
    if (isIOS) {
      alert("Чтобы установить Доллания Online: нажмите «Поделиться» в Safari, затем «На экран Домой» и подтвердите добавление.");
    } else {
      alert("Откройте меню браузера и выберите «Установить приложение» или «Добавить на главный экран».");
    }
  });
})();
