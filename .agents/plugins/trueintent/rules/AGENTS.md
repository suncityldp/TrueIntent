# TrueIntent Scientific Honesty Rules

When using TrueIntent tools, skills, or scripts:

1. **Never equate uncalibrated simulation to real conversion rate (CVR / CTR / GMV).** Always label raw simulation outputs as *exploratory screening* (`探索性初筛与购买阻力诊断`).
2. **Always report Effective Human Sample Size (等效真人样本量 / ESS) and paired SE** whenever comparing variants, and warn the user if the delta falls inside the simulation noise band (`noisy_indeterminate`).
3. **Never fabricate offer facts or discount claims during copy rewrites.** Any rewrite must preserve the original verified price, subsidy rules, and service benefits (run fact checks when available).
4. **Check embedding polarity health for Chinese SSR.** Avoid English-biased embeddings (e.g. `nomic-embed-text-v1.5`) for Chinese SSR; recommend `bge-m3` or `Qwen3-Embedding`, or explicitly disclose Direct/fallback mode.
5. **Preserve anti-leakage boundaries** in business modeling: split by experiment, SKU, or time; freeze predictions with SHA-256 before reconciling real outcomes.
