const $ = (id) => document.getElementById(id);
let lastExperimentId = null;

function getServerUrl() {
  return $("serverUrl").value.trim().replace(/\/$/, "");
}

function saveNonSecretConfig() {
  if (!chrome.storage?.local) return;
  chrome.storage.local.set({
    serverUrl: $("serverUrl").value.trim(),
    baseUrl: $("baseUrl").value.trim(),
    chatModel: $("chatModel").value.trim(),
    embedModel: $("embedModel").value.trim(),
    anchorPack: $("anchorPack").value,
  });
}

async function checkHealth() {
  const badge = $("healthBadge");
  try {
    const res = await fetch(`${getServerUrl()}/api/health`);
    if (!res.ok) throw new Error();
    const data = await res.json();
    badge.textContent = `已连接 v${data.version || "0.4"}`;
    badge.classList.remove("off");
  } catch {
    badge.textContent = "后端未启动";
    badge.classList.add("off");
  }
}

async function detectLocalModel() {
  $("statusMsg").textContent = "正在探测本机 LM Studio / Ollama…";
  try {
    const res = await fetch(`${getServerUrl()}/api/provider/discover`);
    const data = await res.json();
    const first = (data.endpoints || []).find((ep) => ep.reachable);
    if (!first) {
      $("statusMsg").textContent = "未探测到本机模型服务，可手动填写云端 OpenAI 兼容接口。";
      return;
    }
    $("baseUrl").value = first.base_url;
    if (first.suggested_chat_model) $("chatModel").value = first.suggested_chat_model;
    if (first.suggested_embedding_model) $("embedModel").value = first.suggested_embedding_model;
    saveNonSecretConfig();
    $("statusMsg").textContent = `已填入 ${first.label}（${first.models.length} 个模型）。`;
  } catch (err) {
    $("statusMsg").textContent = `探测失败：${err}`;
  }
}

async function grabCurrentPage() {
  $("statusMsg").textContent = "正在抓取当前标签页内容…";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw new Error("未找到活动标签页");
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const title = document.querySelector("h1")?.innerText?.trim() || document.title || "";
        const text = (document.body?.innerText || "").replace(/\s+/g, " ").trim().slice(0, 1200);
        const priceMatch = text.match(/(?:¥|￥|RMB)\s*(\d+(?:\.\d{1,2})?)/i) || text.match(/(\d{2,5})\s*元/);
        return {
          title: title.slice(0, 120),
          price: priceMatch ? Number(priceMatch[1]) : null,
          snippet: text.slice(0, 400),
        };
      },
    });
    if (result?.title) $("title").value = result.title;
    if (result?.price) $("price").value = String(result.price);
    if (result?.snippet) {
      $("copyA").value = result.snippet;
      if (!$("copyB").value.trim()) {
        $("copyB").value = `${result.title}：核心卖点透明展示，支持 7 天无理由退换，价格无隐藏套路。`;
      }
    }
    $("statusMsg").textContent = "已抓取当前页面标题与首屏文案，可微调方案 B 后运行对比。";
  } catch (err) {
    $("statusMsg").textContent = `抓取失败（系统受保护页面无法读取）：${err}`;
  }
}

function buildProvider() {
  const embedModel = $("embedModel").value.trim();
  return {
    base_url: $("baseUrl").value.trim(),
    chat_model: $("chatModel").value.trim(),
    embedding_model: embedModel,
    api_key: $("apiKey").value,
    temperature: 0.7,
    max_concurrency: 3,
    use_cache: true,
    scoring_mode: embedModel ? "auto" : "direct_likert",
  };
}

async function runComparison() {
  saveNonSecretConfig();
  const title = $("title").value.trim() || "当前网页方案";
  const price = Math.max(0, Number($("price").value) || 0);
  const copyA = $("copyA").value.trim();
  const copyB = $("copyB").value.trim();
  const provider = buildProvider();
  if (!provider.chat_model) {
    $("statusMsg").textContent = "请先填写聊天模型名称，或点击「探测本地模型」。";
    return;
  }
  if (!copyA || !copyB) {
    $("statusMsg").textContent = "请同时填写方案 A 与方案 B 文案。";
    return;
  }
  $("runBtn").disabled = true;
  $("statusMsg").textContent = "正在自动生成 6 人分层挑刺团并运行对比…";
  try {
    const genRes = await fetch(`${getServerUrl()}/api/personas/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario: title, count: 6, product_price: price > 0 ? price : null, use_llm: false }),
    });
    if (!genRes.ok) throw new Error(await genRes.text());
    const generated = await genRes.json();

    const expRes = await fetch(`${getServerUrl()}/api/experiments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        product: { title, brand: "", description: copyA.slice(0, 200), final_price: price, benefits: "" },
        variants: [
          { id: "A", name: "方案 A（页面原版）", copy: copyA },
          { id: "B", name: "方案 B（对照方案）", copy: copyB },
        ],
        personas: generated.personas,
        provider,
        anchor_version: $("anchorPack").value,
        seed: 42,
      }),
    });
    if (!expRes.ok) throw new Error(await expRes.text());
    const result = await expRes.json();
    lastExperimentId = result.id;
    renderResult(result);
    $("statusMsg").textContent = `完成！模式：${result.scoring_mode === "direct_likert" ? "免向量 Direct Likert" : "中文 SSR"} · 缓存命中 ${result.resource_usage?.chat_cache_hits || 0} 次。`;
  } catch (err) {
    $("statusMsg").textContent = `运行失败：${err}`;
  } finally {
    $("runBtn").disabled = false;
  }
}

function renderResult(result) {
  $("resultCard").classList.remove("hidden");
  const unc = result.summary?.uncertainty;
  const topId = unc?.interpretation_version === 1 && unc.confidence_level === "high_separation"
    ? unc.top_pair?.leader_id : undefined;
  $("essBox").textContent = unc
    ? `模拟有效样本量 ESS ${unc.equivalent_human_sample_size}（假设 ρ=${unc.assumed_intra_model_correlation}） · ${topId ? unc.verdict_text : "暂无法区分方案。"}`
    : "已完成探索性初筛。";

  const variants = [...(result.summary?.variants || [])].sort(
    (a, b) => (b.expected_intent_score || 0) - (a.expected_intent_score || 0),
  );
  $("variantsBox").innerHTML = variants
    .map((v) => {
      const barriers = (v.barriers || []).map(([b, c]) => `${b}(${c})`).join(" · ") || "无明显障碍";
      return `
        <div class="variant-box${v.id === topId ? " lead" : ""}">
          <div class="row-between">
            <strong>方案 ${v.id} · ${v.name}</strong>
            <span class="score">${(v.expected_intent_score || 0).toFixed(2)} / 5</span>
          </div>
          <div class="muted">主要顾虑：${barriers}</div>
        </div>
      `;
    })
    .join("");
  $("followupBox").innerHTML = "";
}

async function runFollowup() {
  if (!lastExperimentId) return;
  const question = $("followupInput").value.trim();
  if (!question) return;
  $("followupBtn").disabled = true;
  try {
    const res = await fetch(`${getServerUrl()}/api/experiments/${lastExperimentId}/followup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, variant_id: "A", max_personas: 3, provider: buildProvider() }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    $("followupBox").innerHTML = `
      <div class="muted" style="margin-top:8px;">回访 ${data.probed_count} 人 · 态度转化 ${data.reconsidered_count} 人 · 平均分变化 ${data.mean_delta ?? "—"}</div>
      ${(data.items || [])
        .map(
          (item) => `
          <div class="follow-item">
            <strong>${item.segment}</strong>（${item.previous_action} → ${item.followup_response.selected_action}，${item.previous_score?.toFixed?.(2) ?? "—"} → ${item.followup_score?.toFixed?.(2) ?? "—"}）
            <div>${item.followup_response.natural_response}</div>
          </div>`,
        )
        .join("")}
    `;
  } catch (err) {
    $("followupBox").textContent = `追问失败：${err}`;
  } finally {
    $("followupBtn").disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  if (chrome.storage?.local) {
    chrome.storage.local.get(["serverUrl", "baseUrl", "chatModel", "embedModel", "anchorPack"], (saved) => {
      if (saved.serverUrl) $("serverUrl").value = saved.serverUrl;
      if (saved.baseUrl) $("baseUrl").value = saved.baseUrl;
      if (saved.chatModel) $("chatModel").value = saved.chatModel;
      if (saved.embedModel) $("embedModel").value = saved.embedModel;
      if (saved.anchorPack) $("anchorPack").value = saved.anchorPack;
      void checkHealth();
    });
  } else {
    void checkHealth();
  }
  $("detectBtn").addEventListener("click", () => void detectLocalModel());
  $("grabBtn").addEventListener("click", () => void grabCurrentPage());
  $("runBtn").addEventListener("click", () => void runComparison());
  $("followupBtn").addEventListener("click", () => void runFollowup());
  $("serverUrl").addEventListener("change", () => { saveNonSecretConfig(); void checkHealth(); });
});
