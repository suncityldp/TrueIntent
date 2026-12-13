const $ = (id) => document.getElementById(id);
let lastExperimentId = null;
let capturedViewportMaterialId = null;
let capturedCarouselUrls = [];
let capturedPriceBanner = "";
let shelfPool = [];

function getServerUrl() {
  return ($("serverUrl")?.value || "").trim().replace(/\/+$/, "") || "http://127.0.0.1:8000";
}

function updateConnSummary(onlineText) {
  const summaryEl = $("connSummary");
  if (!summaryEl) return;
  const chatModel = ($("chatModel")?.value || "").trim();
  if (chatModel && onlineText) {
    summaryEl.textContent = `${onlineText} · ${chatModel}`;
  } else if (chatModel) {
    summaryEl.textContent = `已填 ${chatModel}`;
  } else {
    summaryEl.textContent = "展开配置";
  }
}

function saveNonSecretConfig() {
  updateConnSummary("");
  if (!chrome.storage?.local) return;
  chrome.storage.local.set({
    serverUrl: ($("serverUrl")?.value || "").trim(),
    baseUrl: ($("baseUrl")?.value || "").trim(),
    chatModel: ($("chatModel")?.value || "").trim(),
    embedModel: ($("embedModel")?.value || "").trim(),
    anchorPack: $("anchorPack")?.value || "appliance_3d_zh_v1",
  });
}

function switchTab(tabName) {
  const tabs = [
    { key: "ab", btn: "tabBtnAb", panel: "tabPanelAb" },
    { key: "shelf", btn: "tabBtnShelf", panel: "tabPanelShelf" },
    { key: "compliance", btn: "tabBtnCompliance", panel: "tabPanelCompliance" },
    { key: "pricing", btn: "tabBtnPricing", panel: "tabPanelPricing" },
    { key: "journey", btn: "tabBtnJourney", panel: "tabPanelJourney" },
    { key: "host", btn: "tabBtnHost", panel: "tabPanelHost" },
  ];
  const valid = tabs.some((t) => t.key === tabName) ? tabName : "ab";
  tabs.forEach((t) => {
    const btnEl = $(t.btn);
    const panelEl = $(t.panel);
    const active = t.key === valid;
    if (btnEl) {
      btnEl.classList.toggle("active", active);
      btnEl.setAttribute("aria-selected", active ? "true" : "false");
      btnEl.tabIndex = active ? 0 : -1;
      btnEl.setAttribute("aria-controls", t.panel);
    }
    if (panelEl) {
      panelEl.setAttribute("role","tabpanel");
      panelEl.setAttribute("aria-labelledby",t.btn);
      panelEl.classList.toggle("hidden", !active);
    }
  });
  if (chrome.storage?.local) {
    chrome.storage.local.set({ activeExtTab: valid });
  }
}

async function checkHealth() {
  const badge = $("healthBadge");
  const connPanel = $("connPanel");
  try {
    const res = await fetch(`${getServerUrl()}/api/health`);
    if (!res.ok) throw new Error();
    const data = await res.json();
    const ver = data.version || "0.8.0";
    badge.textContent = "服务已连接";
    badge.classList.remove("off");
    updateConnSummary(`已连 v${ver}`);
    if (connPanel && !connPanel.contains(document.activeElement)) {
      connPanel.open = false;
    }
  } catch {
    badge.textContent = "后端未启动";
    badge.classList.add("off");
    updateConnSummary("");
    if (connPanel) connPanel.open = true;
  }
}

async function detectLocalModel() {
  $("statusMsg").textContent = "正在探测本机 LM Studio / Ollama…";
  try {
    const res = await fetch(`${getServerUrl()}/api/provider/discover`);
    const data = await res.json();
    const first = (data.endpoints || []).find((ep) => ep.reachable);
    if (!first) {
      $("statusMsg").textContent = "未探测到本机模型服务，可手动填写云端 DeepSeek / 硅基流动 / OpenAI 接口。";
      return;
    }
    $("baseUrl").value = first.base_url;
    if (first.suggested_chat_model) $("chatModel").value = first.suggested_chat_model;
    if (first.suggested_embedding_model) $("embedModel").value = first.suggested_embedding_model;
    saveNonSecretConfig();
    updateConnSummary("已连本地服务");
    $("statusMsg").textContent = `已填入 ${first.label}（检测到 ${first.models.length} 个模型）。`;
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

function getGrabbedState() {
  return {
    title: ($("title")?.value || "").trim(),
    price: Math.max(0, Number($("price")?.value) || 0),
    copyA: ($("copyA")?.value || "").trim(),
    copyB: ($("copyB")?.value || "").trim(),
    capturedViewportMaterialId,
    capturedPriceBanner,
    capturedCarouselUrls: [...capturedCarouselUrls],
  };
}

async function grabCurrentPage() {
  $("statusMsg").textContent = "正在截取首屏视口并抓取主图轮播与价格/券浮层…";
  capturedViewportMaterialId = null;
  capturedCarouselUrls = [];
  capturedPriceBanner = "";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw new Error("未找到活动标签页");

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
    if (result?.price) {
      $("price").value = String(result.price);
      if ($("compTrueNetPrice") && (!$("compTrueNetPrice").value || $("compTrueNetPrice").value === "2999")) {
        $("compTrueNetPrice").value = String(result.price);
      }
    }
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
    const state = { ok: true, ...getGrabbedState() };
    if (window.TI_V08?.onPageGrabbed) {
      window.TI_V08.onPageGrabbed(state);
    }
    $("statusMsg").textContent = "已抓取当前商品页！已自动同步至 A/B 改稿、货架、体检、定价试探与购买链路。";
    return state;
  } catch (err) {
    $("statusMsg").textContent = `抓取失败（系统受保护页面无法读取）：${err}`;
    return { ok: false, error: String(err) };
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

function buildAbExperimentPayload(includeProvider = true, personas = []) {
  const title = $("title").value.trim() || "当前网页方案";
  const price = Math.max(0, Number($("price").value) || 0);
  const copyA = $("copyA").value.trim();
  const copyB = $("copyB").value.trim();
  const evalProtocol = $("evalProtocol")?.value || "counterbalanced_pairwise";
  const isolateTruth = $("isolateTruth") ? $("isolateTruth").checked : false;
  if (!copyA || !copyB) {
    return { error: "请同时填写方案 A 与方案 B 文案。" };
  }
  const mediaSlots = capturedViewportMaterialId
    ? [{
        slot_index: 1,
        modality: "viewport_screenshot",
        material_id: capturedViewportMaterialId,
        caption_or_ocr_hint: capturedPriceBanner || copyA.slice(0, 120),
        is_above_fold: true,
      }]
    : [];

  const payload = {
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
        name: "方案 B（对照改写）",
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
    anchor_version: $("anchorPack").value,
    evaluation_protocol: evalProtocol,
    isolate_ground_truth: isolateTruth,
    early_stopping: true,
    seed: 42,
  };
  if (Array.isArray(personas) && personas.length > 0) {
    payload.personas = personas;
  }
  if (includeProvider) {
    payload.provider = buildProvider();
  }
  return payload;
}

async function runComparison() {
  saveNonSecretConfig();
  const provider = buildProvider();
  if (!provider.chat_model) {
    if ($("connPanel")) $("connPanel").open = true;
    $("statusMsg").textContent = "请先展开上方「模型与服务连接」填写聊天模型，或点击「探测本地模型」。";
    return;
  }
  const checkPayload = buildAbExperimentPayload(false);
  if (checkPayload.error) {
    $("statusMsg").textContent = checkPayload.error;
    return;
  }
  const title = checkPayload.product.title;
  const price = checkPayload.product.final_price;

  $("runBtn").disabled = true;
  $("statusMsg").textContent = "正在生成 6 位挑刺顾客并对比方案 A / B…";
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
      body: JSON.stringify(buildAbExperimentPayload(true, generated.personas)),
    });
    if (!expRes.ok) throw new Error(await expRes.text());
    const result = await expRes.json();
    lastExperimentId = result.id;
    renderResult(result);
    const modeLabel = result.evaluation_protocol === "counterbalanced_pairwise"
      ? "两两盲测对调防偏心"
      : (result.scoring_mode === "hybrid_gated" ? "语义向量增强" : "免向量直打分");
    $("statusMsg").textContent = `对比完成（${modeLabel} · 缓存命中 ${result.resource_usage?.chat_cache_hits || 0} 次）。`;
  } catch (err) {
    $("statusMsg").textContent = `运行失败：${err}`;
  } finally {
    $("runBtn").disabled = false;
  }
}

function populateAbViews(result, essEl, variantsEl) {
  const unc = result.summary?.uncertainty;
  const topId = unc?.interpretation_version === 1 && unc.confidence_level === "high_separation"
    ? unc.top_pair?.leader_id : undefined;
  essEl.className = topId ? "notice" : "notice warn";
  const posAudit = result.pairwise_summary?.position_bias_audit;
  const posText = result.pairwise_summary?.unbalanced_segments?.length
    ? " · 群内顺序权重不平衡，仅作描述"
    : posAudit
    ? ` · 顺位审计：方案甲胜率 ${posAudit.jia_share_among_decided ?? "-"}${posAudit.position_bias_alert ? "（警惕首位偏心）" : "（总体未触发顺位告警）"}`
    : "";
  const stopText = result.early_stopping?.convergence_tier
    ? ` · 停止判定：${result.early_stopping.convergence_tier}`
    : "";
  essEl.textContent = unc
    ? `探索性初筛（非真实转化率）· ESS ${unc.equivalent_human_sample_size} · ${topId ? unc.verdict_text : "两版差距处于随机波动范围内，建议优先修下方顾虑后再测。"}${posText}${stopText}`
    : `已完成探索性初筛（不等同真实转化率）。${posText}${stopText}`;

  variantsEl.innerHTML = "";
  const variants = [...(result.summary?.variants || [])].sort(
    (a, b) => (b.expected_intent_score || 0) - (a.expected_intent_score || 0),
  );
  variants.forEach((v) => {
    const box = document.createElement("div");
    box.className = `variant-box${v.id === topId ? " lead" : ""}`;
    const row = document.createElement("div");
    row.className = "row-between";
    const strong = document.createElement("strong");
    strong.textContent = `方案 ${v.id} · ${v.name}`;
    const score = document.createElement("span");
    score.className = "score";
    score.textContent = `${(v.expected_intent_score || 0).toFixed(2)} / 5`;
    row.appendChild(strong);
    row.appendChild(score);

    const barriers = document.createElement("div");
    barriers.className = "muted";
    const barrierText = (v.barriers || []).map(([b, c]) => `${b}(${c})`).join(" · ") || "未见集中购买障碍";
    barriers.textContent = `主要顾虑：${barrierText}`;

    box.appendChild(row);
    box.appendChild(barriers);
    variantsEl.appendChild(box);
  });
}

function renderResult(result) {
  const card = $("resultCard");
  if (!card) return;
  card.classList.remove("hidden");
  populateAbViews(result, $("essBox"), $("variantsBox"));
  $("followupBox").innerHTML = "";
}

function renderAbResultInto(result, containerEl) {
  if (!containerEl) return;
  containerEl.innerHTML = "";
  containerEl.classList.remove("hidden");
  const essEl = document.createElement("div");
  const variantsEl = document.createElement("div");
  variantsEl.className = "variants";
  populateAbViews(result, essEl, variantsEl);
  containerEl.appendChild(essEl);
  containerEl.appendChild(variantsEl);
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
    const box = $("followupBox");
    box.innerHTML = "";
    const summary = document.createElement("div");
    summary.className = "muted";
    summary.style.marginTop = "8px";
    summary.textContent = `已追问 ${data.probed_count} 人 · 改口愿意买 ${data.reconsidered_count} 人 · 平均意愿变化 ${data.mean_delta ?? "—"}`;
    box.appendChild(summary);
    (data.items || []).forEach((item) => {
      const row = document.createElement("div");
      row.className = "follow-item";
      const head = document.createElement("strong");
      head.textContent = `${item.segment}`;
      const meta = document.createElement("span");
      meta.textContent = `（${item.previous_action} → ${item.followup_response.selected_action}，${item.previous_score?.toFixed?.(2) ?? "—"} → ${item.followup_score?.toFixed?.(2) ?? "—"}）`;
      const body = document.createElement("div");
      body.textContent = item.followup_response.natural_response;
      row.appendChild(head);
      row.appendChild(meta);
      row.appendChild(body);
      box.appendChild(row);
    });
  } catch (err) {
    $("followupBox").textContent = `追问失败：${err}`;
  } finally {
    $("followupBtn").disabled = false;
  }
}

function saveShelfPool() {
  if (chrome.storage?.local) {
    chrome.storage.local.set({ shelfPool });
  }
}

function renderShelfPool() {
  const countEl = $("shelfTabCount");
  if (countEl) countEl.textContent = String(shelfPool.length);

  const listEl = $("shelfPoolList");
  if (!listEl) return;
  listEl.innerHTML = "";
  if (!shelfPool.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "货架暂为空：先抓自家页点「设为自家」，再去竞品页抓取并点「设为竞品」（2–6 个）。";
    listEl.appendChild(empty);
    return;
  }
  shelfPool.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = `shelf-item-row${item.is_self ? " is-self" : ""}`;
    const info = document.createElement("div");
    info.style.cssText = "flex:1;min-width:0;";
    const badge = document.createElement("strong");
    badge.textContent = item.is_self ? "[自家] " : "[竞品] ";
    const text = document.createElement("span");
    text.textContent = `${item.title} · ¥${item.price}${item.promo_text ? " · 含浮层" : ""}${item.image_material_id ? " · 含截图" : ""}`;
    info.appendChild(badge);
    info.appendChild(text);

    const actions = document.createElement("div");
    actions.style.cssText = "display:flex;gap:4px;flex-shrink:0;";
    if (!item.is_self) {
      const selfBtn = document.createElement("button");
      selfBtn.className = "btn subtle mini";
      selfBtn.type = "button";
      selfBtn.textContent = "设自家";
      selfBtn.addEventListener("click", () => {
        shelfPool = shelfPool.map((x, i) => ({ ...x, is_self: i === idx }));
        saveShelfPool();
        renderShelfPool();
      });
      actions.appendChild(selfBtn);
    }
    const delBtn = document.createElement("button");
    delBtn.className = "btn subtle mini";
    delBtn.type = "button";
    delBtn.textContent = "删";
    delBtn.addEventListener("click", () => {
      shelfPool = shelfPool.filter((_, i) => i !== idx);
      saveShelfPool();
      renderShelfPool();
    });
    actions.appendChild(delBtn);

    row.appendChild(info);
    row.appendChild(actions);
    listEl.appendChild(row);
  });
}

function addToShelf(isSelf) {
  const title = ($("title")?.value || "").trim();
  if (!title) {
    $("statusMsg").textContent = "请先点击「一键抓取当前页面」，或在「A/B 改稿」填写商品名称后再加入货架。";
    return;
  }
  if (shelfPool.length >= 6) {
    $("statusMsg").textContent = "货架对比池最多支持 6 个商品，请先删掉不需要的旧商品。";
    return;
  }
  const price = Math.max(0, Number($("price")?.value) || 0);
  const rawSnippet = ($("copyA")?.value || "").trim();
  const highlights = rawSnippet
    ? rawSnippet.split(/\r?\n+/).map((s) => s.trim()).filter(Boolean).slice(0, 5).map((s) => s.slice(0, 120))
    : [];
  if (isSelf) {
    shelfPool = shelfPool.map((item) => ({ ...item, is_self: false }));
  }
  shelfPool.push({
    id: `shelf_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    is_self: Boolean(isSelf),
    brand: "",
    title,
    price,
    highlights,
    promo_text: capturedPriceBanner || "",
    service_text: "",
    image_material_id: capturedViewportMaterialId || null,
  });
  saveShelfPool();
  renderShelfPool();
  $("statusMsg").textContent = `已将「${title}」加入货架（${isSelf ? "自家" : "竞品"}，当前 ${shelfPool.length}/6 个）。`;
}

function renderShelfResult(data, containerEl = $("shelfResultBox")) {
  const box = containerEl;
  if (!box) return;
  box.innerHTML = "";
  box.classList.remove("hidden");

  const audit = data.position_bias_audit || {};
  const noBuyPct = ((data.no_buy_share || 0) * 100).toFixed(1);
  const biasText = audit.position_bias_alert ? "注意：模型疑似偏爱排在第一位的商品" : "顺位轮换未发现首位偏心偏差";

  const notice = document.createElement("div");
  notice.className = audit.position_bias_alert ? "notice warn" : "notice";
  notice.textContent = `探索性货架初筛（非真实市场份额）· ESS: ${Number(data.effective_sample_size || 0).toFixed(1)} · 全不买率: ${noBuyPct}% · ${biasText} (p=${audit.binomial_two_sided_p ?? "-"})`;
  box.appendChild(notice);

  const ranked = [...(data.items || [])].sort((a, b) => (b.choice_share || 0) - (a.choice_share || 0));
  ranked.forEach((item, i) => {
    const card = document.createElement("div");
    card.className = `variant-box${item.is_self ? " lead" : ""}`;
    card.style.marginTop = "6px";
    const head = document.createElement("div");
    head.style.fontWeight = "600";
    head.textContent = `#${i + 1} ${item.is_self ? "[自家] " : "[竞品] "}${item.brand ? `${item.brand} · ` : ""}${item.title} (¥${item.price})`;
    const stat = document.createElement("div");
    stat.textContent = `选择份额 ${((item.choice_share || 0) * 100).toFixed(1)}% · 均值 ${Number(item.mean_score_0_100 || 0).toFixed(1)}/100 · 首选 ${item.win_count || 0} 人`;
    card.appendChild(head);
    card.appendChild(stat);
    if (Array.isArray(item.top_rejection_reasons) && item.top_rejection_reasons.length) {
      const reason = document.createElement("div");
      reason.className = "muted";
      const fmtRej = item.top_rejection_reasons
        .slice(0, 2)
        .map((r) => (Array.isArray(r) ? `${r[0]}(${r[1]}人)` : String(r)))
        .join("；");
      reason.textContent = `主要顾虑: ${fmtRej}`;
      card.appendChild(reason);
    }
    box.appendChild(card);
  });

  const lost = data.self_diagnostics?.lost_to_competitors;
  if (Array.isArray(lost) && lost.length) {
    const diag = document.createElement("p");
    diag.className = "muted";
    diag.style.marginTop = "8px";
    diag.textContent = `自家惜败归因: ${lost.slice(0, 3).map((x) => `${x.competitor_title || x.competitor_id} 抢走 ${(Number(x.stolen_share || 0) * 100).toFixed(1)}%`).join("；")}`;
    box.appendChild(diag);
  }
}

async function runShelfComparison() {
  saveNonSecretConfig();
  if (shelfPool.length < 2 || shelfPool.length > 6) {
    $("statusMsg").textContent = "货架比价需要 2–6 个商品，请先抓取并加入足够商品。";
    return;
  }
  const provider = buildProvider();
  provider.enable_vision = shelfPool.some((x) => Boolean(x.image_material_id)) || Boolean(capturedViewportMaterialId);
  if (!provider.chat_model) {
    if ($("connPanel")) $("connPanel").open = true;
    $("statusMsg").textContent = "请先展开上方「模型与服务连接」填写聊天模型，或点击「探测本地模型」。";
    return;
  }
  const btn = $("runShelfBtn");
  if (btn) btn.disabled = true;
  $("statusMsg").textContent = `正在生成 6 人挑刺团并对 ${shelfPool.length} 个商品运行顺位轮换货架比价…`;
  try {
    const avgPrice = Math.round(shelfPool.reduce((acc, x) => acc + (Number(x.price) || 0), 0) / shelfPool.length) || 2999;
    const base = getServerUrl();
    const personaResp = await fetch(`${base}/api/personas/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        scenario: "电商品类货架多品比价",
        count: 6,
        product_price: avgPrice,
        use_llm: false,
      }),
    });
    const personaData = await personaResp.json();
    if (!personaResp.ok) throw new Error(personaData.detail || personaResp.statusText);

    const normalizedItems = shelfPool.map((x) => ({
      ...x,
      highlights: Array.isArray(x.highlights) ? x.highlights : (x.highlights ? [String(x.highlights)] : []),
    }));

    const shelfResp = await fetch(`${base}/api/shelf/compare`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category_context: "电商品类货架多品对比（抓取实测）",
        items: normalizedItems,
        personas: personaData.personas,
        provider,
        cautious_prior: true,
        randomize_shelf_order: true,
      }),
    });
    const shelfData = await shelfResp.json();
    if (!shelfResp.ok) throw new Error(shelfData.detail || shelfResp.statusText);

    renderShelfResult(shelfData);
    $("statusMsg").textContent = "货架比价完成（探索性初筛，不代表真实成交率）。";
  } catch (err) {
    $("statusMsg").textContent = `货架比价失败：${err}`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderComplianceResult(data, containerEl = $("complianceResultBox")) {
  const box = containerEl;
  if (!box) return;
  box.innerHTML = "";
  box.classList.remove("hidden");

  const levelMap = { high: "高风险（易引发退单/投诉）", medium: "中风险（建议补充披露）", low: "低风险（披露较清楚）" };
  const sevMap = { high: "高风险", medium: "中风险", low: "低风险" };

  const notice = document.createElement("div");
  const lvl = data.overall_risk_level || "low";
  notice.className = lvl === "high" ? "notice danger" : (lvl === "medium" ? "notice warn" : "notice");
  notice.textContent = `风险评分 ${data.overall_risk_score ?? 0}/100 · ${levelMap[lvl] || lvl}（规则覆盖率 ${Math.round(((data.rule_scan?.condition_coverage_rate) || 0) * 100)}%）`;
  box.appendChild(notice);

  if (data.perception_audit) {
    const pa = data.perception_audit;
    const auditBox = document.createElement("div");
    auditBox.className = pa.high_refund_risk_warning ? "notice warn" : "notice";
    const unk = pa.price_unknown_rate != null ? `${(Number(pa.price_unknown_rate) * 100).toFixed(1)}%` : "-";
    const opt = pa.price_optimism_bias != null ? `${(Number(pa.price_optimism_bias) * 100).toFixed(1)}%` : "-";
    const miss = pa.condition_miss_rate != null ? `${(Number(pa.condition_miss_rate) * 100).toFixed(1)}%` : "-";
    const meanP = pa.mean_perceived_price != null ? `¥${Number(pa.mean_perceived_price).toFixed(0)}` : "-";
    auditBox.textContent = `AI 消费者隔离感知审计：价格未知率 ${unk} · 乐观误判率 ${opt} · 条件漏读率 ${miss} · 感知实付均值 ${meanP}${pa.high_refund_risk_warning ? " · ⚠️ 退单高风险预警" : ""}`;
    box.appendChild(auditBox);
  }

  const findings = data.rule_scan?.findings || [];
  if (!findings.length) {
    const ok = document.createElement("p");
    ok.className = "muted";
    ok.textContent = "未触发明确低标价、隐藏强制条件或绝对化误导规则。";
    box.appendChild(ok);
  } else {
    findings.forEach((f) => {
      const card = document.createElement("div");
      card.className = `finding-item ${f.severity || "low"}`;
      const title = document.createElement("strong");
      title.textContent = `【${sevMap[f.severity] || f.severity}】${f.title}`;
      const ev = document.createElement("div");
      ev.textContent = f.evidence || "";
      const fix = document.createElement("div");
      fix.className = "muted";
      fix.textContent = `建议：${f.suggested_fix || ""}`;
      card.appendChild(title);
      card.appendChild(ev);
      card.appendChild(fix);
      box.appendChild(card);
    });
  }

  const checklist = data.rule_scan?.compliant_disclosure_checklist || [];
  if (checklist.length) {
    const head = document.createElement("div");
    head.style.cssText = "font-weight:600;margin-top:8px;font-size:12px;";
    head.textContent = "合规披露核对清单（基于真实账本）：";
    box.appendChild(head);
    const ul = document.createElement("ul");
    ul.style.cssText = "margin:4px 0 0 16px;padding:0;font-size:12px;";
    checklist.forEach((line) => {
      const li = document.createElement("li");
      li.textContent = line;
      ul.appendChild(li);
    });
    box.appendChild(ul);
  }
}

function getComplianceInputs() {
  const displayTitle = ($("title")?.value || "").trim() || "当前网页促销商品";
  const marketingCopy = ($("copyA")?.value || "").trim();
  if (!marketingCopy && !capturedPriceBanner) {
    return { error: "请先点击「一键抓取当前页面」，或在「A/B 改稿」粘贴当前页面文案后再体检。" };
  }
  const trueNetPrice = Number($("compTrueNetPrice")?.value || 0);
  if (!Number.isFinite(trueNetPrice) || trueNetPrice <= 0) {
    return { error: "请填写有效的后台真实到手价（大于 0）。" };
  }
  const rawList = Number($("compTrueListPrice")?.value || 0);
  const trueListPrice = Number.isFinite(rawList) && rawList >= trueNetPrice ? rawList : trueNetPrice;
  const rawCap = ($("compSubsidyCap")?.value || "").trim();
  const subsidyCap = rawCap === "" ? null : Number(rawCap);
  const conditions = ($("compConditions")?.value || "")
    .split(/\r?\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
  return {
    visible_stimulus: {
      display_title: displayTitle,
      display_price_banner: capturedPriceBanner || marketingCopy.split(/\n/)[0]?.slice(0, 120) || "",
      display_bullets: [],
      marketing_copy: marketingCopy,
      media_slots: [],
    },
    ground_truth_ledger: {
      true_list_price: trueListPrice,
      true_net_price: trueNetPrice,
      subsidy_cap_amount: Number.isFinite(subsidyCap) ? subsidyCap : null,
      mandatory_conditions: conditions,
      included_services: [],
    },
  };
}

async function runComplianceScan() {
  saveNonSecretConfig();
  const inputs = getComplianceInputs();
  if (inputs.error) {
    $("statusMsg").textContent = inputs.error;
    return;
  }

  const btn = $("runComplianceBtn");
  if (btn) btn.disabled = true;
  $("statusMsg").textContent = "正在执行 0 模型调用规则扫描…";
  try {
    const resp = await fetch(`${getServerUrl()}/api/compliance/scan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        visible_stimulus: inputs.visible_stimulus,
        ground_truth_ledger: inputs.ground_truth_ledger,
        run_llm_audit: false,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || resp.statusText);
    renderComplianceResult(data);
    $("statusMsg").textContent = `防误导体检完成（风险分 ${data.overall_risk_score}/100，未消耗大模型 Token，不构成正式法务意见）。`;
  } catch (err) {
    $("statusMsg").textContent = `体检失败：${err}`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  if (chrome.storage?.local) {
    chrome.storage.local.get(
      ["serverUrl", "baseUrl", "chatModel", "embedModel", "anchorPack", "shelfPool", "activeExtTab"],
      (saved) => {
        if (saved.serverUrl) $("serverUrl").value = saved.serverUrl;
        if (saved.baseUrl) $("baseUrl").value = saved.baseUrl;
        if (saved.chatModel) $("chatModel").value = saved.chatModel;
        if (saved.embedModel) $("embedModel").value = saved.embedModel;
        if (saved.anchorPack) $("anchorPack").value = saved.anchorPack;
        if (Array.isArray(saved.shelfPool)) shelfPool = saved.shelfPool;
        renderShelfPool();
        switchTab(saved.activeExtTab || "ab");
        void checkHealth();
      },
    );
  } else {
    renderShelfPool();
    switchTab("ab");
    void checkHealth();
  }
  $("detectBtn").addEventListener("click", () => void detectLocalModel());
  $("grabBtn").addEventListener("click", () => void grabCurrentPage());
  $("runBtn").addEventListener("click", () => void runComparison());
  $("followupBtn").addEventListener("click", () => void runFollowup());
  $("addSelfBtn")?.addEventListener("click", () => addToShelf(true));
  $("addCompetitorBtn")?.addEventListener("click", () => addToShelf(false));
  $("runShelfBtn")?.addEventListener("click", () => void runShelfComparison());
  $("clearShelfBtn")?.addEventListener("click", () => {
    shelfPool = [];
    saveShelfPool();
    renderShelfPool();
    const box = $("shelfResultBox");
    if (box) { box.innerHTML = ""; box.classList.add("hidden"); }
    $("statusMsg").textContent = "已清空货架对比池。";
  });
  $("runComplianceBtn")?.addEventListener("click", () => void runComplianceScan());
  document.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab") || "ab"));
  });
  $("chatModel").addEventListener("change", saveNonSecretConfig);
  $("baseUrl").addEventListener("change", saveNonSecretConfig);
  $("embedModel").addEventListener("change", saveNonSecretConfig);
  $("serverUrl").addEventListener("change", () => { saveNonSecretConfig(); void checkHealth(); });
  if (window.TI_V08?.init) {
    window.TI_V08.init();
  }
});

window.TI = {
  $,
  getServerUrl,
  buildProvider,
  saveNonSecretConfig,
  switchTab,
  grabCurrentPage,
  getGrabbedState,
  getShelfPool: () => [...shelfPool],
  getComplianceInputs,
  buildAbExperimentPayload,
  renderAbResultInto,
  renderShelfResult,
  renderComplianceResult,
  setStatus: (msg) => {
    const el = $("statusMsg");
    if (el) el.textContent = msg;
  },
  openConnPanel: () => {
    const el = $("connPanel");
    if (el) el.open = true;
  },
  setLastExperimentId: (id) => {
    lastExperimentId = id;
  },
};

function setupReviewPanel() {
  let report;
  const percent = p => (100*p).toFixed(1) + "%";
  const probability = p => Number.isFinite(p) && p >= 0 && p <= 1;
  function changeMode(review) {
    $("captureMode").setAttribute("aria-pressed",String(!review));
    $("reviewMode").setAttribute("aria-pressed",String(review));
    $("captureArea").hidden = review;
    $("reviewArea").hidden = !review;
    if (review) $("connPanel").open = false;
  }
  $("captureMode").onclick = () => changeMode(false);
  $("reviewMode").onclick = () => changeMode(true);
  $("openDesk").onclick = () => {
    try {
      const server = new URL(getServerUrl());
      if (!["http:", "https:"].includes(server.protocol)) throw new Error();
      chrome.tabs.create({url:server.href});
    } catch { $("reviewError").textContent = "请先检查服务地址。"; }
  };
  const tabs = [...document.querySelectorAll(".mode-tab")];
  tabs.forEach((tab,i) => tab.addEventListener("keydown", event => {
    const delta = { ArrowLeft:-1, ArrowRight:1, ArrowUp:-3, ArrowDown:3 }[event.key];
    if (!delta) return;
    event.preventDefault();
    const next=tabs[(i+delta+tabs.length)%tabs.length];
    next.click();
    next.focus();
  }));
  function render() {
    const g=report.groups[$("reviewGroup").selectedIndex];
    const row=report.selected.find(v=>v.group===g.name);
    const coverage=g.shortlist.picks[row.arms.length-1].coverage;
    $("reviewTitle").textContent=report.hours+" 小时 · "+(report.strategy==="adaptive"?"自适应":"固定名额");
    $("reviewTag").textContent=report.demo?"模拟示例":"导入报告";
    $("coverageLabel").textContent=report.calibration.observations?"估计名单覆盖率":"模拟覆盖率 · 未校准";
    $("reviewRate").textContent=percent(coverage);
    $("reviewGauge").value=coverage;
    $("reviewGoal").textContent="目标 "+percent(report.target)+" · "+(coverage>=report.target?"已达标":"未达标")+" · "+row.arms.length+" 个名额";
    $("reviewArms").replaceChildren(...row.arms.map(arm=>{
      const li=document.createElement("li");
      const rate=document.createElement("b");
      rate.textContent=percent(g.net_rates[arm]);
      li.append(arm,rate);
      return li;
    }));
    $("reviewRisk").textContent="净率前两名均被反超的风险 "+percent(g.shortlist.outside_top_two_risk);
    $("reviewWait").textContent="再等一天的估计价值 "+g.break_even_cost_pp.toFixed(3)+" 个净率百分点";
  }
  $("reviewGroup").onchange=render;
  async function read(file) {
    $("reviewError").textContent="";
    $("reviewResult").hidden=true;
    $("reviewDemo").disabled=$("reviewFile").disabled=true;
    try {
      let data;
      if (file) {
        if (file.size>8*1024*1024) throw new Error("请选择小于 8 MiB 的报告。");
        data=JSON.parse(await file.text());
      } else {
        const form=new FormData();
        form.set("demo_hours","72");
        const response=await fetch(getServerUrl()+"/api/review/analyze",{method:"POST",body:form});
        if(!response.ok) throw new Error("请检查 TrueIntent 后端版本。");
        data=await response.json();
        data.target=.9;
        data.strategy="fixed";
        data.selected=data.groups.map(g=>({group:g.name,arms:g.shortlist.picks.slice(0,2).map(p=>p.arm)}));
      }
      if (!Array.isArray(data.groups) || !data.groups.length || data.groups.length>60 || new Set(data.groups.map(g=>g.name)).size!==data.groups.length ||
          !Array.isArray(data.selected) || data.selected.length!==data.groups.length || ![24,72,168].includes(data.hours) || typeof data.demo!=="boolean" ||
          !probability(data.target) || !Number.isInteger(data.calibration?.observations) ||
          !["adaptive","fixed"].includes(data.strategy) || !data.groups.every(g=>{
            const row=data.selected.find(s=>s.group===g.name);
            return typeof g.name==="string" && Array.isArray(row?.arms) && row.arms.length>=1 && row.arms.length<=3 &&
              probability(g.shortlist.outside_top_two_risk) && Number.isFinite(g.break_even_cost_pp) &&
              row.arms.every((a,i)=>typeof a==="string" && a===g.shortlist.picks[i].arm &&
                probability(g.shortlist.picks[i].coverage) && probability(g.net_rates[a]));
          })) throw new SyntaxError();
      report=data;
      $("reviewGroup").replaceChildren(...data.groups.map(g=>new Option(g.name,g.name)));
      render();
      $("reviewResult").hidden=false;
    } catch (e) {
      $("reviewError").textContent=file?"无法读取。请选择决策台导出的完整 JSON 报告。":"示例加载失败，请检查本地服务地址与版本。";
    } finally {
      $("reviewDemo").disabled=$("reviewFile").disabled=false;
    }
  }
  $("reviewDemo").onclick=()=>read();
  $("reviewFile").onchange=event=>{
    const file=event.target.files[0];
    if(file) void read(file);
    event.target.value="";
  };
}
document.addEventListener("DOMContentLoaded",setupReviewPanel);
