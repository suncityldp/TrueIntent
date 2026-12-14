(() => {
  const form = $("creatorForm");
  const status = $("creatorStatus");
  const findings = $("creatorFindings");
  function invalidate() {
    findings.hidden = true;
    status.textContent = "";
  }
  form.addEventListener("input", invalidate);

  $("readPost").onclick = async () => {
    try {
      const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
      const [{result}] = await chrome.scripting.executeScript({
        target: {tabId: tab.id},
        func: () => ({
          title: (document.querySelector('meta[property="og:title"]')?.content || document.title).trim(),
          script: window.getSelection().toString().trim()
        })
      });
      if (result.title.length > 180 || result.script.length > 30000) {
        status.textContent = "标题或选区过长，请手动精简后粘贴。";
        return;
      }
      invalidate();
      form.elements.a.value = result.title;
      form.elements.script.value = result.script;
      status.textContent = result.script ? "已带入标题 A 和选区，请核对两版素材。" : "已带入标题 A。未选中文字，请补充脚本。";
    } catch {
      status.textContent = "无法读取此页。请在普通网页点击扩展图标，或手动粘贴。";
    }
  };

  form.onsubmit = async event => {
    event.preventDefault();
    invalidate();
    const data = new FormData(form);
    status.textContent = "检查中…";
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      const response = await fetch(`${getServerUrl()}/api/review/creator/preflight`, {method: "POST", body: data});
      const result = await response.json();
      if (!response.ok) {
        status.textContent = typeof result.detail === "string" ? result.detail : "请核对两版标题和脚本。";
        return;
      }
      const current = new FormData(form);
      if ([...data].some(([key, value]) => current.get(key) !== value)) return;
      const rows = ["a", "b"].map(key => {
        const row = document.createElement("p");
        const { unmatched, late } = result[key];
        row.textContent = key.toUpperCase() + " · " +
          (unmatched.length ? "脚本未找到 " + unmatched.join("、") + "。" : "未发现缺失数字。") +
          (late.length ? "前 120 字未出现 " + late.join("、") + "。" : "");
        return row;
      });
      const suggestion = result.drafts[0];
      if (suggestion) {
        const quote = document.createElement("p");
        quote.textContent = "可参考原句 · " + suggestion.title;
        rows.push(quote);
      }
      findings.replaceChildren(...rows);
      findings.hidden = false;
      status.textContent = "仅核对数字是否出现，仍需确认条件与含义。";
    } catch {
      status.textContent = "检查失败，请确认 TrueIntent 服务已启动并支持内容运营。";
    } finally {
      submit.disabled = false;
    }
  };

  function desk(route) {
    const url = new URL(getServerUrl());
    if (!["http:", "https:"].includes(url.protocol)) throw new Error("服务地址无效");
    url.hash = route;
    return url;
  }
  for (const button of document.querySelectorAll("[data-desk]")) {
    button.onclick = async () => {
      try {
        await chrome.tabs.create({url: desk(button.dataset.desk).href});
      } catch {
        (button.closest("#reviewArea") ? $("reviewError") : status).textContent = "请检查工作台地址。";
      }
    };
  }

  // Keep unpublished copy out of URLs, storage and the source page.
  $("sendDraft").onclick = async () => {
    if (!form.reportValidity()) return;
    const draft = Object.fromEntries(new FormData(form));
    const send = $("sendDraft");
    send.disabled = true;
    try {
      const url = desk("creator/draft");
      if (!["127.0.0.1", "localhost"].includes(url.hostname)) {
        status.textContent = "带入草稿仅支持本机工作台。";
        return;
      }
      const tab = await chrome.tabs.create({url: url.href, active: false});
      await new Promise((resolve, reject) => {
        function stop() {
          clearTimeout(timer);
          chrome.tabs.onUpdated.removeListener(onUpdate);
        }
        function onUpdate(id, change) {
          if (id === tab.id && change.status === "complete") {
            stop();
            resolve();
          }
        }
        const timer = setTimeout(() => { stop(); reject(new Error("工作台加载超时")); }, 15000);
        chrome.tabs.onUpdated.addListener(onUpdate);
        chrome.tabs.get(tab.id).then(t => onUpdate(t.id, t), error => { stop(); reject(error); });
      });
      const [{result}] = await chrome.scripting.executeScript({
        target: {tabId: tab.id},
        args: [url.href, draft],
        func: (expected, detail) => {
          const deliver = () => location.href === expected &&
            !document.dispatchEvent(new CustomEvent("trueintent-draft", {detail, cancelable: true}));
          if (deliver()) return true;
          return new Promise(resolve => {
            const timer = setTimeout(() => {
              document.removeEventListener("trueintent-ready", ready);
              resolve(false);
            }, 5000);
            function ready() {
              clearTimeout(timer);
              resolve(deliver());
            }
            document.addEventListener("trueintent-ready", ready, {once: true});
          });
        }
      });
      if (!result) throw new Error("工作台未接收草稿");
      await chrome.tabs.update(tab.id, {active: true});
      status.textContent = "已带入草稿。在工作台添加图片后再提交评估。";
    } catch {
      status.textContent = "草稿未能交接，请确认本机工作台地址与版本。原稿已保留。";
    } finally {
      send.disabled = false;
    }
  };
})();
