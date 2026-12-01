"""Curated Chinese home-appliance experiment presets, audience templates, and local provider discovery."""

import asyncio
import httpx


EXPERIMENT_PRESETS = [
    {
        "id": "ac-subsidy-vs-service",
        "title": "空调 · 到手价 vs 免费送装拆旧",
        "subtitle": "同价同权益，测试价格表达与服务表达差异",
        "product": {
            "title": "家用新一级能效变频空调",
            "brand": "示范品牌",
            "description": "1.5 匹新一级能效，卧室适用，低噪变频。以下为演示预设，请按实际商品修改。",
            "final_price": 2999,
            "benefits": "免费送装及旧机拆卸；国补资格以商品页面实际规则为准",
        },
        "variants": [
            {"id": "A", "name": "突出到手价", "copy": "补贴后到手价 2999 元，具体国补资格以商品页面实际规则为准。"},
            {"id": "B", "name": "突出送装服务", "copy": "享免费送装及旧机拆卸，省心一步到位；最终到手价 2999 元，补贴资格以页面规则为准。"},
        ],
    },
    {
        "id": "fridge-tradein-vs-bundle",
        "title": "零嵌冰箱 · 以旧换新 vs 品质保鲜",
        "subtitle": "换新场景比较经济激励与产品价值卖点",
        "product": {
            "title": "508L 零嵌入双系统冰箱",
            "brand": "示范品牌",
            "description": "60cm 超薄零嵌、双蒸发器不串味、一级双变频。演示预设，可按需修改。",
            "final_price": 4599,
            "benefits": "免费上门拆旧运新、核心压缩机 10 年质保；补贴资格以页面核验为准",
        },
        "variants": [
            {"id": "A", "name": "以旧换新权益", "copy": "支持免费上门拆旧运新，补贴后到手价 4599 元（资格以页面规则为准），老冰箱一步换新。"},
            {"id": "B", "name": "零嵌保鲜卖点", "copy": "60cm 零嵌平齐橱柜，双系统独立制冷不串味，压缩机 10 年质保；到手价 4599 元，享免费拆旧。"},
        ],
    },
    {
        "id": "washer-price-boundary",
        "title": "洗烘套装 · 跨预算价格方案对比",
        "subtitle": "测试不同实际到手价与安装权益组合",
        "product": {
            "title": "10kg 直驱变频洗烘一体机",
            "brand": "示范品牌",
            "description": "DD 直驱静音电机、低温热泵柔烘、一级能效。演示预设。",
            "final_price": 3299,
            "benefits": "免费上门安装及旧机拆除",
        },
        "variants": [
            {"id": "A", "name": "标准价 + 免费送装", "copy": "直驱静音洗烘一体机，到手价 3299 元，包免费上门安装与旧机拆除。"},
            {
                "id": "B",
                "name": "直降促销价",
                "copy": "限时直降，实际到手价 2799 元，包免费上门安装与旧机拆除。",
                "offer": {"final_price": 2799, "benefits": "限时直降 500 元；免费上门安装及旧机拆除"},
            },
        ],
    },
]

AUDIENCE_TEMPLATES = [
    {
        "id": "appliance-stratified-24",
        "name": "标准分层 · 24 人（推荐正式初筛）",
        "description": "6 类核心中国家电人群 × 4 档预算/城市/渠道决策画像，含结构化属性，支持按店铺比例 IPF 加权",
        "personas": [
            # 1. 刚需换新（4人）
            {"id": "p01", "segment": "刚需换新", "need": "老家电突发故障，三天内急需换新恢复使用", "budget": 2800, "concern": "现货次日达与免费拆旧安装", "weight": 1.2, "attributes": {"city_tier": "新一线", "household": "三口之家", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p02", "segment": "刚需换新", "need": "出租屋老旧家电耗电大，打算换一台省心实用款", "budget": 2200, "concern": "实际到手价透明且无额外安装辅材费", "weight": 1.1, "attributes": {"city_tier": "一线", "household": "单身租房", "channel": "拼多多比价"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p03", "segment": "刚需换新", "need": "用了八年的旧机噪音太大，准备趁大促换静音一级能效款", "budget": 3600, "concern": "以旧换新补贴资格是否容易核验、旧机能否免费拉走", "weight": 1.2, "attributes": {"city_tier": "二三线", "household": "三口之家", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p04", "segment": "刚需换新", "need": "家里添了新生儿，急需升级更稳定健康的家用主力款", "budget": 4400, "concern": "售后响应速度、核心部件质保和安装规范", "weight": 1.0, "attributes": {"city_tier": "一线", "household": "三口之家", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            # 2. 价格敏感（4人）
            {"id": "p05", "segment": "价格敏感", "need": "非急需，专门蹲低价和国补叠券才肯下单", "budget": 2000, "concern": "标价与实际到手价是否有套路、满减门槛是否太高", "weight": 1.4, "attributes": {"city_tier": "县域下沉", "household": "年轻情侣", "channel": "拼多多比价"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p06", "segment": "价格敏感", "need": "多平台全网比价半个月，只买性价比最高且保价的款", "budget": 2500, "concern": "买完会不会马上降价、保价周期和隐藏收费", "weight": 1.4, "attributes": {"city_tier": "二三线", "household": "三口之家", "channel": "抖音直播"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p07", "segment": "价格敏感", "need": "预算严格卡在 3000 以内，超 100 块就会转向竞品", "budget": 2900, "concern": "国补地区限制、抢券难度和最终实付金额", "weight": 1.3, "attributes": {"city_tier": "新一线", "household": "年轻情侣", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p08", "segment": "价格敏感", "need": "打算替换客厅/卧室老机，追求低价位买到大品牌入门款", "budget": 2300, "concern": "低价款是否减配、安装支架和高空费怎么算", "weight": 1.2, "attributes": {"city_tier": "县域下沉", "household": "三代同堂", "channel": "拼多多比价"}, "provenance": "24人标准分层模板（探索性）"},
            # 3. 品质升级（4人）
            {"id": "p09", "segment": "品质升级", "need": "追求超低噪、新一级能效与长期稳定运行", "budget": 4800, "concern": "核心压缩机/电机配置真实性与十年质保细则", "weight": 1.0, "attributes": {"city_tier": "一线", "household": "三口之家", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p10", "segment": "品质升级", "need": "对外观质感、智能联动和细节做工要求高", "budget": 6000, "concern": "真实用户口碑、静音分贝实测和品牌旗舰服务", "weight": 0.9, "attributes": {"city_tier": "一线", "household": "年轻情侣", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p11", "segment": "品质升级", "need": "家中老人怕冷风直吹或噪音，希望换舒适度更高的中高端机型", "budget": 5200, "concern": "舒适体验是否夸大宣传、售后维修网点覆盖", "weight": 0.9, "attributes": {"city_tier": "新一线", "household": "三代同堂", "channel": "线下体验线上买"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p12", "segment": "品质升级", "need": "愿意为省电耐用多付溢价，希望未来十年不用操心", "budget": 7000, "concern": "整机保修范围、官方原厂安装团队资质", "weight": 0.8, "attributes": {"city_tier": "新一线", "household": "三口之家", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            # 4. 新房装修（4人）
            {"id": "p13", "segment": "新房装修", "need": "刚需小户型新房软装进场，注重尺寸精准与空间利用率", "budget": 3800, "concern": "预留尺寸是否合适、能否预约延迟发货和上门勘测", "weight": 1.0, "attributes": {"city_tier": "新一线", "household": "年轻情侣", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p14", "segment": "新房装修", "need": "改善型精装房追求零嵌/纯白极简风格统一", "budget": 6200, "concern": "嵌入式散热边距、外观色差和橱柜契合度", "weight": 0.9, "attributes": {"city_tier": "一线", "household": "三口之家", "channel": "线下体验线上买"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p15", "segment": "新房装修", "need": "二线城市婚房集中采购，需要严格按装修工期送装", "budget": 4500, "concern": "送装能否一天完成、安装材料收费标准是否公开", "weight": 1.0, "attributes": {"city_tier": "二三线", "household": "年轻情侣", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p16", "segment": "新房装修", "need": "翻新老房厨房/阳台，水电条件受限需专业改装评估", "budget": 4000, "concern": "免费上门预勘、老房打孔改管是否额外加价", "weight": 0.9, "attributes": {"city_tier": "一线", "household": "三代同堂", "channel": "线下体验线上买"}, "provenance": "24人标准分层模板（探索性）"},
            # 5. 多件套购（4人）
            {"id": "p17", "segment": "多件套购", "need": "同时采购冰洗空三件套，期望品牌套购满减和赠品最大化", "budget": 4200, "concern": "多件叠加满减规则是否冲突、国补能否逐件申领", "weight": 0.9, "attributes": {"city_tier": "新一线", "household": "三口之家", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p18", "segment": "多件套购", "need": "全屋家电一站配齐，图省事希望同一品牌统一送装和维保", "budget": 5500, "concern": "能否一次送齐、后续单一客服对接维修", "weight": 0.8, "attributes": {"city_tier": "二三线", "household": "三代同堂", "channel": "线下体验线上买"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p19", "segment": "多件套购", "need": "直播间看到套购福利动心，正在算拆单买还是合并买更划算", "budget": 3200, "concern": "套购价是否真比单买便宜、赠品价值是否虚标", "weight": 0.9, "attributes": {"city_tier": "二三线", "household": "年轻情侣", "channel": "抖音直播"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p20", "segment": "多件套购", "need": "给两套房同时备置基础家电，注重高性价比和批量配送保障", "budget": 3000, "concern": "多台安装收费透明度和延保政策", "weight": 0.8, "attributes": {"city_tier": "县域下沉", "household": "三代同堂", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            # 6. 服务优先（4人）
            {"id": "p21", "segment": "服务优先", "need": "在外地工作，给老家县城父母远程下单换新家电", "budget": 3500, "concern": "父母操作是否简单、上门师傅会不会乱收安装费或推销", "weight": 1.0, "attributes": {"city_tier": "县域下沉", "household": "银发长辈", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p22", "segment": "服务优先", "need": "工作极忙无暇反复沟通，愿意选送装拆旧全包的一价省心方案", "budget": 4600, "concern": "是否真的一口价包拆包清运、周末能否精准预约上门", "weight": 0.9, "attributes": {"city_tier": "一线", "household": "单身租房", "channel": "京东自营"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p23", "segment": "服务优先", "need": "之前遇到过不良安装体验，现在极度重视售后口碑和无理由退换", "budget": 3900, "concern": "只换不修条款、售后响应时效与官方直营保障", "weight": 0.9, "attributes": {"city_tier": "新一线", "household": "三口之家", "channel": "天猫官旗"}, "provenance": "24人标准分层模板（探索性）"},
            {"id": "p24", "segment": "服务优先", "need": "长辈独自居住，需要大字体/易操控且当地有实体售后点的品牌", "budget": 3200, "concern": "本地乡镇是否包送包装、故障上门是否免费", "weight": 0.9, "attributes": {"city_tier": "县域下沉", "household": "银发长辈", "channel": "线下体验线上买"}, "provenance": "24人标准分层模板（探索性）"},
        ],
    },
    {
        "id": "quick-3",
        "name": "快速测试 · 3 类核心人群",
        "description": "刚需换新、价格敏感、品质升级，适合低成本快速验证",
        "personas": [
            {"id": "p1", "segment": "刚需换新", "need": "旧家电故障，近期必须更换", "budget": 3500, "concern": "安装和拆旧是否省心、是否有额外收费", "weight": 1, "provenance": "预设模板（探索性）"},
            {"id": "p2", "segment": "价格敏感", "need": "准备添置或替换家电，重点比价", "budget": 2500, "concern": "最终到手价和补贴资格门槛", "weight": 1, "provenance": "预设模板（探索性）"},
            {"id": "p3", "segment": "品质升级", "need": "希望换更省电、静音、耐用的机型", "budget": 5000, "concern": "核心部件能效、品牌与售后质保", "weight": 1, "provenance": "预设模板（探索性）"},
        ],
    },
    {
        "id": "appliance-6",
        "name": "家电完整 · 6 类典型人群",
        "description": "覆盖刚需、新房装修、多件套购、价格敏感、品质升级、服务优先",
        "personas": [
            {"id": "p1", "segment": "刚需换新", "need": "旧机损坏急需替换，看重次日送装", "budget": 3500, "concern": "送装时效与拆旧是否免费", "weight": 1.2, "provenance": "预设模板（探索性）"},
            {"id": "p2", "segment": "新房装修", "need": "整屋进场，关注尺寸嵌入与外观统一", "budget": 5500, "concern": "安装尺寸规范、工期配合与整机质保", "weight": 1.0, "provenance": "预设模板（探索性）"},
            {"id": "p3", "segment": "多件套购", "need": "同时购置冰洗空，追求套购折上折", "budget": 4500, "concern": "满减叠加规则与统一配送安装", "weight": 0.9, "provenance": "预设模板（探索性）"},
            {"id": "p4", "segment": "价格敏感", "need": "非急需，等待合适低价入手", "budget": 2600, "concern": "到手价是否真低、有无隐性费用", "weight": 1.3, "provenance": "预设模板（探索性）"},
            {"id": "p5", "segment": "品质升级", "need": "追求一级能效、低噪静音与长期耐用", "budget": 6000, "concern": "核心部件质保年限与售后响应速度", "weight": 0.8, "provenance": "预设模板（探索性）"},
            {"id": "p6", "segment": "服务优先", "need": "给家中父母换新，自己不在现场", "budget": 3800, "concern": "免费送装拆旧、无额外推销收费", "weight": 0.8, "provenance": "预设模板（探索性）"},
        ],
    },
    {
        "id": "budget-ladder-4",
        "name": "价格弹性 · 4 档预算阶梯",
        "description": "2200 / 2800 / 3600 / 5000 元四档预算，适合测试降价与优惠门槛",
        "personas": [
            {"id": "p1", "segment": "低预算刚需", "need": "预算吃紧，希望控制在 2200 元内", "budget": 2200, "concern": "超预算就不买，关注真实到手价", "weight": 1, "provenance": "预设模板（探索性）"},
            {"id": "p2", "segment": "中低预算比价", "need": "希望 2800 元内买到一级能效款", "budget": 2800, "concern": "性价比与补贴资格是否容易满足", "weight": 1, "provenance": "预设模板（探索性）"},
            {"id": "p3", "segment": "中预算务实", "need": "3600 元内兼顾省电与省心服务", "budget": 3600, "concern": "安装、拆旧和保修条款是否透明", "weight": 1, "provenance": "预设模板（探索性）"},
            {"id": "p4", "segment": "高预算品质", "need": "预算充足，优先看性能与售后口碑", "budget": 5000, "concern": "能效参数、品牌可靠性与长期质保", "weight": 1, "provenance": "预设模板（探索性）"},
        ],
    },
]

LOCAL_CANDIDATE_URLS = (
    ("LM Studio (1234)", "http://127.0.0.1:1234/v1"),
    ("LM Studio (1235)", "http://127.0.0.1:1235/v1"),
    ("Ollama (11434)", "http://127.0.0.1:11434/v1"),
    ("llama.cpp / 本地服务 (8080)", "http://127.0.0.1:8080/v1"),
)

_EMBED_TOKENS = ("embed", "bge", "nomic", "e5-", "gte-", "m3", "jina-embeddings", "text-embedding")


def classify_models(model_ids: list[str]) -> tuple[list[str], list[str]]:
    embedding = [m for m in model_ids if any(tok in m.lower() for tok in _EMBED_TOKENS)]
    chat = [m for m in model_ids if m not in embedding]
    return chat, embedding


def suggest_embedding_prefix(model_id: str) -> str:
    lower = model_id.lower()
    if "nomic" in lower:
        return "classification: "
    return ""


def embedding_language_note(model_id: str) -> str:
    lower = model_id.lower()
    if "nomic" in lower or "-en" in lower:
        return "该向量模型偏重英文，中文 SSR 可能出现极性塌缩，建议优先选用 BGE-M3 或 Qwen3-Embedding 等中文/多语种模型。"
    return ""


async def probe_endpoint(label: str, base_url: str, api_key: str = "", client: httpx.AsyncClient | None = None) -> dict:
    url = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    owned = client is None
    if owned:
        client = httpx.AsyncClient(timeout=1.5)
    try:
        response = await client.get(f"{url}/models", headers=headers)
        response.raise_for_status()
        payload = response.json()
        model_ids = [str(item["id"]) for item in payload.get("data", []) if isinstance(item, dict) and item.get("id")]
        chat_models, embedding_models = classify_models(model_ids)
        suggested_embed = embedding_models[0] if embedding_models else ""
        return {
            "label": label,
            "base_url": url,
            "reachable": True,
            "models": model_ids,
            "chat_models": chat_models,
            "embedding_models": embedding_models,
            "suggested_chat_model": chat_models[0] if chat_models else (model_ids[0] if model_ids else ""),
            "suggested_embedding_model": suggested_embed,
            "suggested_embedding_prefix": suggest_embedding_prefix(suggested_embed),
            "embedding_warning": embedding_language_note(suggested_embed),
        }
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return {
            "label": label,
            "base_url": url,
            "reachable": False,
            "error": str(exc),
            "models": [],
            "chat_models": [],
            "embedding_models": [],
        }
    finally:
        if owned:
            await client.aclose()


async def discover_providers(base_url: str | None = None, api_key: str = "") -> dict:
    if base_url:
        url = base_url.rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError("接口地址须以 http:// 或 https:// 开头")
        result = await probe_endpoint("自定义接口", url, api_key=api_key)
        return {"endpoints": [result], "reachable_count": int(result["reachable"])}
    async with httpx.AsyncClient(timeout=1.2) as client:
        results = await asyncio.gather(*(probe_endpoint(label, url, client=client) for label, url in LOCAL_CANDIDATE_URLS))
    reachable = [item for item in results if item["reachable"]]
    return {"endpoints": results, "reachable_count": len(reachable)}
