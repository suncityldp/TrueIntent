const $ = (id) => document.getElementById(id);
let lastExperimentId = null;
let capturedViewportMaterialId = null;
let capturedCarouselUrls = [];
let capturedPriceBanner = "";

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

async function uploadDataUrlAsMaterial(dataUrl, filename) {
  const blobRes = await fetch(dataUrl);
  const blob = await blobRes.blob();
  const form = new FormData();
  form.append("file", blob, filename);
  const res = await fetch(`${getServerUrl()}/api/materials/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function grabCurrentPage() {
  $("statusMsg").textContent = "正在截取首屏视口并抓取主图轮播与优惠浮层…";
  capturedViewportMaterialId = null;
  capturedCarouselUrls = [];
  capturedPriceBanner = "";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw new Error("未找到活动标签页");

    // 1. Capture 1:1 visible viewport screenshot and upload to /api/materials/upload
    let captureNote = "";
    try {
      const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
      if (dataUrl) {
        const uploaded = await uploadDataUrlAsMaterial(dataUrl, `viewport-${Date.now()}.png`);
        capturedViewportMaterialId = uploaded.id;
        captureNote = `首屏视口截图已上传（${uploaded.width}×${uploaded.height}）`;
      }
    } catch (capErr) {
      captureNote = `视口截图跳过（${capErr?.message || capErr}）`;
    }

    // 2. Parse mainstream e-commerce DOM (JD, Tmall/Taobao, Amazon, generic PDP)
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const pickText = (selectors) => {
          for (const sel of selectors) {
            const el = document.querySelector(sel);
            const t = el?.innerText?.trim();
            if (t) return t;
          }
          return "";
        };
        const title = pickText([
          "#productTitle",
          ".sku-name",
          "[class*='MainTitle']",
          "[class*='ItemHeader--mainTitle']",
          "h1",
        ]) || document.title || "";

        const couponParts = [];
        for (const sel of [
          ".summary-price-wrap",
          ".p-price",
          "[class*='Price--priceText']",
          "[class*='Coupon']",
          "[class*='promo']",
          "#corePrice_feature_div",
          "#apex_desktop",
        ]) {
          document.querySelectorAll(sel).forEach((el) => {
            const txt = (el.innerText || "").replace(/\s+/g, " ").trim();
            if (txt && txt.length <= 160 && !couponParts.includes(txt)) {
              couponParts.push(txt);
            }
          });
        }
        const priceBanner = couponParts.slice(0, 4).join(" | ");

        const gallerySelectors = [
          "#spec-list img",
          ".lh img",
          "[class*='PicGallery'] img",
          "[class*='thumbnails'] img",
          "#altImages img",
          "[class*='carousel'] img",
          "[class*='swiper'] img",
        ];
        const carouselUrls = [];
        for (const sel of gallerySelectors) {
          document.querySelectorAll(sel).forEach((img) => {
            const src = img.getAttribute("data-origin") || img.getAttribute("data-src") || img.currentSrc || img.src || "";
            if (src && /^https?:\/\//i.test(src) && !carouselUrls.includes(src) && carouselUrls.length < 6) {
              carouselUrls.push(src);
            }
          });
          if (carouselUrls.length >= 6) break;
        }

        const text = (document.body?.innerText || "").replace(/\s+/g, " ").trim().slice(0, 1500);
        const priceSource = priceBanner || text;
        const priceMatch = priceSource.match(/(?:¥|￥|RMB)\s*(\d+(?:\.\d{1,2})?)/i) || priceSource.match(/(\d{2,5})\s*元/);
        return {
          title: title.slice(0, 120),
          price: priceMatch ? Number(priceMatch[1]) : null,
          priceBanner: priceBanner.slice(0, 260),
          carouselUrls,
          snippet: (priceBanner ? `${priceBanner}\n` : "") + text.slice(0, 400),
        };
      },
    });
    if (result?.title) $("title").value = result.title;
    if (result?.price) $("price").value = String(result.price);
    if (result?.priceBanner) capturedPriceBanner = result.priceBanner;
    if (Array.isArray(result?.carouselUrls)) capturedCarouselUrls = result.carouselUrls;
    if (result?.snippet) {
      $("copyA").value = result.snippet;
      if (!$("copyB").value.trim()) {
        $("copyB").value = `${result.title}：核心卖点透明展示，到手价与补贴门槛直白写明，支持免费送装拆旧与 7 天无理由退换。`;
      }
    }
    const summaryEl = $("captureSummary");
    if (summaryEl) {
      summaryEl.textContent = `${captureNote} · 识别轮播主图 ${capturedCarouselUrls.length} 张${capturedPriceBanner ? " · 已提取价格/券浮层" : ""}`;
    }
    $("statusMsg").textContent = "已抓取当前商详页首屏视口、价格浮层与主图轮播信息，可微调方案 B 后运行对比。";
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
    enable_vision: Boolean(capturedViewportMaterialId),
    scoring_mode: embedModel ? "hybrid_gated" : "direct_likert",
  };
}

async function runComparison() {
  saveNonSecretConfig();
  const title = $("title").value.trim() || "当前网页方案";
  const price = Math.max(0, Number($("price").value) || 0);
  const copyA = $("copyA").value.trim();
  const copyB = $("copyB").value.trim();
  const evalProtocol = $("evalProtocol")?.value || "counterbalanced_pairwise";
  const isolateTruth = $("isolateTruth") ? $("isolateTruth").checked : false;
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

    const mediaSlots = capturedViewportMaterialId
      ? [{
          slot_index: 1,
          modality: "viewport_screenshot",
          material_id: capturedViewportMaterialId,
          caption_or_ocr_hint: capturedPriceBanner || copyA.slice(0, 120),
          is_above_fold: true,
        }]
      : [];

    const expRes = await fetch(`${getServerUrl()}/api/experiments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        product: {
          title,
          brand: "",
          description: copyA.slice(0, 200),
          final_price: price,
          benefits: "",
          image_material_id: capturedViewportMaterialId,
          media_slots: mediaSlots,
          ground_truth_ledger: isolateTruth
            ? { true_list_price: price, true_net_price: price, mandatory_conditions: [], included_services: [] }
            : null,
        },
        variants: [
          {
            id: "A",
            name: "方案 A（页面原版）",
            copy: copyA,
            visible_stimulus: isolateTruth
              ? {
                  display_title: title,
                  display_price_banner: capturedPriceBanner,
                  display_bullets: [],
                  marketing_copy: copyA,
                  media_slots: mediaSlots,
                }
              : null,
          },
          {
            id: "B",
            name: "方案 B（对照方案）",
            copy: copyB,
            visible_stimulus: isolateTruth
              ? {
                  display_title: title,
                  display_price_banner: capturedPriceBanner,
                  display_bullets: [],
                  marketing_copy: copyB,
                  media_slots: mediaSlots,
                }
              : null,
          },
        ],
        personas: generated.personas,
        provider,
        anchor_version: $("anchorPack").value,
        evaluation_protocol: evalProtocol,
        isolate_ground_truth: isolateTruth,
        early_stopping: true,
        seed: 42,
      }),
    });
    if (!expRes.ok) throw new Error(await expRes.text());
    const result = await expRes.json();
    lastExperimentId = result.id;
    renderResult(result);
    const modeLabel = result.evaluation_protocol === "counterbalanced_pairwise"
      ? "双盲顺序对冲成对比较"
      : (result.scoring_mode === "hybrid_gated" ? "混合双通道门控 SSR" : (result.scoring_mode === "direct_likert" ? "免向量 Direct Likert" : "中文 SSR"));
    $("statusMsg").textContent = `完成！模式：${modeLabel} · 缓存命中 ${result.resource_usage?.chat_cache_hits || 0} 次。`;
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
