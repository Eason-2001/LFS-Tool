# 第三方命理 / 星座接口封装
# 所有 appKey 只留在后端环境变量，前端不直接接触第三方服务
import json
import random
import re

import requests
from django.conf import settings

from . import tarot_data

HTTP_TIMEOUT = 12

SHOWAPI_BASE = "https://route.showapi.com"
FREE_HORO_BASE = "https://freehoroscopeapi.com/api/v1/get-horoscope"

# 中文生肖 → ShowAPI 生肖拼音码（2219 入参）
SX_PINYIN = {
    "鼠": "shu", "牛": "niu", "虎": "hu", "兔": "tu", "龙": "long",
    "蛇": "she", "马": "ma", "羊": "yang", "猴": "hou", "鸡": "ji",
    "狗": "gou", "猪": "zhu",
}

# 12 星座：起止月日、英文 sign、中文名。摩羯座跨年末年初，单独放最后兜底
ZODIAC_RANGES = [
    ((1, 20), (2, 18), "aquarius", "水瓶座"),
    ((2, 19), (3, 20), "pisces", "双鱼座"),
    ((3, 21), (4, 19), "aries", "白羊座"),
    ((4, 20), (5, 20), "taurus", "金牛座"),
    ((5, 21), (6, 21), "gemini", "双子座"),
    ((6, 22), (7, 22), "cancer", "巨蟹座"),
    ((7, 23), (8, 22), "leo", "狮子座"),
    ((8, 23), (9, 22), "virgo", "处女座"),
    ((9, 23), (10, 23), "libra", "天秤座"),
    ((10, 24), (11, 22), "scorpio", "天蝎座"),
    ((11, 23), (12, 21), "sagittarius", "射手座"),
]


def judge_zodiac(month, day):
    """按阳历月日判定星座，返回 (英文 sign, 中文名)；越界返回 None"""
    day = int(day)
    for (m1, d1), (m2, d2), en, cn in ZODIAC_RANGES:
        if month == m1 and day >= d1:
            return en, cn
        if month == m2 and day <= d2:
            return en, cn
    # 12/22 ~ 1/19 摩羯
    return "capricorn", "摩羯座"


def _showapi_get(code_point, params):
    """请求 ShowAPI 接入点，返回 (body, 错误信息)；成功时错误信息为 None"""
    key = settings.SHOWAPI_KEY
    if not key:
        return None, "命理服务未配置（缺少 SHOWAPI_KEY）"

    try:
        resp = requests.get(
            f"{SHOWAPI_BASE}/{code_point}",
            params={"appKey": key, **params},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        return None, f"命理请求失败: {exc}"

    body = payload.get("showapi_res_body") or {}
    if str(body.get("ret_code")) != "0":
        return None, body.get("remark") or "命理接口返回失败"
    return body, None


def _sx_to_pinyin(sx_text):
    """从生肖中文文本（如『属羊』『羊』）里匹配拼音码；上游若已返回拼音码则直接放行"""
    if not sx_text:
        return None
    for cn, py in SX_PINYIN.items():
        if cn in sx_text:
            return py
    if sx_text in SX_PINYIN.values():
        return sx_text
    return None


def fetch_ziwei(birth_time, gender):
    """1647 紫微斗数排盘：birth_time=yyyy-MM-dd HH，gender=m/f"""
    body, err = _showapi_get("1647-1", {"time": birth_time, "gender": gender})
    if err:
        return None, err
    result = body.get("result") or {}
    pan_list = result.get("pan") or []
    # 顶层不返回干支，命宫干支与主星从十二宫里取命宫宫位
    ming = next((p for p in pan_list if p.get("palace") == "命宫"), {})
    pan = {
        "wx": result.get("wx"),          # 五行局
        "mg": result.get("mg"),          # 命宫
        "mz": result.get("mz"),          # 命主
        "sz": result.get("sz"),          # 身主
        "sg": result.get("sg"),          # 身宫
        "yy": result.get("yy"),          # 阴阳
        "sx": result.get("sx"),          # 生肖（中文）
        "branch": ming.get("branch"),    # 命宫干支
        "ming_main": "、".join(ming.get("main") or []),  # 命宫主星
    }
    return pan, None


def fetch_zodiac_fortune(sx_pinyin, need_month=True):
    """2219 生肖运势：今日 +（可选）本月"""
    params = {"sx": sx_pinyin}
    if need_month:
        params["needMonth"] = "1"
    body, err = _showapi_get("2219-1", params)
    if err:
        return None, err
    return {
        "shenxiao": body.get("shenxiao"),
        "day": body.get("day"),
        "month": body.get("month"),
    }, None


def fetch_huangli(ymd):
    """856-2 当日黄历宜忌：ymd=yyyyMMdd"""
    body, err = _showapi_get("856-2", {"ymd": ymd})
    if err:
        return None, err
    return {
        "nongli": body.get("nongli"),
        "ganzhi": body.get("ganzhi"),
        "zhishen": body.get("zhishen"),
        "yi": body.get("yi"),
        "ji": body.get("ji"),
        "chongsha": body.get("chongsha"),
        "nayin": body.get("nayin"),
    }, None


def translate_to_zh(text):
    """32-10 英译中：返回 (译文, 错误信息)；失败时译文为 None"""
    if not text:
        return text, None
    body, err = _showapi_get("32-10", {"q": text, "from": "en", "to": "zh"})
    if err:
        return None, err
    tr = body.get("translation") or []
    if not tr:
        return None, "翻译结果为空"
    return tr[0], None


def fetch_monthly_horoscope(sign_en):
    """freehoroscopeapi 免 key 月度星座运势，英文原文经 32-10 译为中文；翻译失败降级保留英文"""
    try:
        resp = requests.get(
            f"{FREE_HORO_BASE}/monthly",
            params={"sign": sign_en},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        return None, f"星座运势请求失败: {exc}"

    data = payload.get("data") or {}
    en_text = data.get("horoscope")
    if not en_text:
        return None, "未获取到本月运势"

    zh_text, terr = translate_to_zh(en_text)
    return {
        "date": data.get("date"),
        "period": "本月",
        "sign": data.get("sign"),
        "horoscope": zh_text or en_text,
        "horoscope_en": en_text,
        "translate_failed": bool(terr),
    }, None


# ---------- 塔罗牌（本地牌库，无第三方依赖） ----------

# 牌阵：daily 每日一牌 / three 三牌占卜 / love 爱情占卜
TAROT_SPREADS = {
    "daily": {"count": 1, "positions": ["今日指引"], "label": "每日一牌"},
    "three": {"count": 3, "positions": ["过去", "现在", "未来"], "label": "三牌占卜"},
    "love": {"count": 3, "positions": ["你的期待", "关系现状", "未来走向"], "label": "爱情占卜"},
}


def draw_tarot(spread):
    """按牌阵从不重复的牌堆中随机抽牌，并随机决定正位 / 逆位，返回结构化牌阵"""
    cfg = TAROT_SPREADS[spread]
    picked = random.sample(tarot_data.TAROT_DECK, cfg["count"])
    cards = []
    for position, card in zip(cfg["positions"], picked):
        upright = random.random() < 0.5
        cards.append(
            {
                "position": position,
                "id": card["id"],
                "name": card["name"],
                "name_en": card["name_en"],
                "suit": card.get("suit", "major"),
                "upright": upright,
                "keywords": card["keywords_up"] if upright else card["keywords_down"],
                "reading": card["up"] if upright else card["down"],
            }
        )
    return cards


def get_tarot_card(card_id, upright):
    """按牌 id 查单张牌详情（只读，不落库）；找不到返回 None"""
    card = next((c for c in tarot_data.TAROT_DECK if c["id"] == card_id), None)
    if not card:
        return None
    return {
        "id": card["id"],
        "name": card["name"],
        "name_en": card["name_en"],
        "suit": card.get("suit", "major"),
        "upright": upright,
        "keywords": card["keywords_up"] if upright else card["keywords_down"],
        "reading": card["up"] if upright else card["down"],
    }


# ---------- 大模型个性化解读（DeepSeek，OpenAI 兼容；未配置则回退本地牌意） ----------

LLM_TIMEOUT = 25
LLM_RETRY = 2

SUIT_LABEL = {
    "major": "大阿卡纳",
    "wands": "权杖",
    "cups": "圣杯",
    "swords": "宝剑",
    "pents": "星币",
}

# 本地兜底时用来判断牌意正负倾向的词表
POSITIVE_WORDS = (
    "成功", "顺利", "达成", "收获", "稳定", "肯定", "前进", "清晰",
    "兑现", "成长", "突破", "回升", "信任", "丰盛", "喜悦", "掌控",
)
NEGATIVE_WORDS = (
    "延误", "受阻", "落空", "冲突", "损失", "混乱", "拖延", "失败",
    "受限", "消耗", "焦虑", "失控", "停滞", "失衡", "压抑", "错过",
)


def _extract_json(content):
    """从模型返回里取出 JSON 对象；容忍 ```json 围栏、前后多余文字和不规范的转义"""
    text = (content or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = text.strip("`")
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        candidates.append(text[start : end + 1])
    for item in candidates:
        # strict=False 允许字符串里出现真实换行等控制字符，模型偶尔会这样写
        for kwargs in ({"strict": False}, {}):
            try:
                parsed = json.loads(item, **kwargs)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


_FIELD_RE = {
    "verdict": r'"verdict"\s*:\s*"((?:[^"\\]|\\.)*)"',
    "summary": r'"summary"\s*:\s*"((?:[^"\\]|\\.)*)"',
}


def _salvage_fields(content):
    """JSON 整体解析失败时，按字段把 verdict / summary / cards 抢回来。

    这样即便模型少个括号、多半句废话，也不会把整坨原始 JSON 丢给用户看。
    """
    text = content or ""
    found = {}
    for key, pattern in _FIELD_RE.items():
        match = re.search(pattern, text, re.S)
        if match:
            try:
                found[key] = json.loads('"' + match.group(1) + '"')
            except ValueError:
                found[key] = match.group(1)
    cards_match = re.search(r'"cards"\s*:\s*\[(.*?)\]', text, re.S)
    if cards_match:
        items = []
        for m in re.finditer(r'"((?:[^"\\]|\\.)*)"', cards_match.group(1), re.S):
            try:
                items.append(json.loads('"' + m.group(1) + '"'))
            except ValueError:
                items.append(m.group(1))
        if items:
            found["cards"] = items
    return found


def _tone_score(card):
    """按牌意文字的正负倾向粗打分，供本地兜底给出一个明确方向"""
    text = f"{card.get('reading') or ''} {card.get('keywords') or ''}"
    score = 0
    for w in POSITIVE_WORDS:
        if w in text:
            score += 1
    for w in NEGATIVE_WORDS:
        if w in text:
            score -= 1
    return score


def build_local_analysis(cards, question):
    """大模型不可用（未配置 Key / 超时 / 解析失败）时的本地兜底解读。

    用牌库标准牌意拼出逐牌解读与整体结论，保证前端永远有内容可展示，
    不会出现“点了抽牌却什么答案都没弹出来”的情况。
    """
    q = (question or "").strip() or "你现在想问的事"
    q_short = q[:40]

    # 结论方向主要由「现在 / 未来」这两张定，单牌直接看那一张
    weights = []
    for idx, c in enumerate(cards):
        w = 2 if idx == len(cards) - 1 else 1
        weights.append(_tone_score(c) * w)
    total = sum(weights)
    if total > 0:
        verdict = f"关于「{q_short}」：牌面整体偏向有推进空间，但节奏偏慢，接下来两到三周是观察窗口。"
    elif total < 0:
        verdict = f"关于「{q_short}」：牌面提示现在卡在某个环节上，这两到三周内先别硬推。"
    else:
        verdict = f"关于「{q_short}」：牌面信号一半一半，结果取决于你接下来两周先动哪一步。"

    card_texts = []
    for c in cards:
        dir_cn = "正位" if c["upright"] else "逆位"
        kw = str(c.get("keywords") or "").replace("·", "、")
        reading = str(c.get("reading") or "").strip()
        tone = _tone_score(c)
        if tone > 0:
            move = "顺着这条往下做，把这一步先完成再看反应，别在同一件事上反复加码。"
        elif tone < 0:
            move = "先停下来核对：这件事上有没有一个你能立刻查清的事实（对方态度、流程到哪一步、钱和时间够不够），查清再决定要不要继续。"
        else:
            move = "把这件事拆成一件明天能做完的小动作，做完按结果再定下一步。"
        card_texts.append(
            f"「{c['position']}」位置是{c['name']}（{dir_cn}，关键词：{kw}）。"
            f"这张牌指出的具体信号是：{reading}"
            f" 对应到你问的这件事，{move}"
        )

    if len(cards) == 1:
        one = cards[0]
        dir_cn = "正位" if one["upright"] else "逆位"
        summary = (
            f"关于「{q_short}」，这次抽到的是{one['name']}（{dir_cn}），"
            f"牌面说的是：{str(one.get('reading') or '').strip()} "
            f"接下来两到三周，就按这个方向做一件具体的事、看一个具体反馈，"
            f"别把它当成最终结论，当成这段时间的行动提示。"
        )
    else:
        chain = "；".join(
            f"{c['position']}是{c['name']}{'正位' if c['upright'] else '逆位'}，"
            f"指向{str(c.get('reading') or '').strip()}"
            for c in cards
        )
        summary = (
            f"关于「{q_short}」，三张牌连起来是：{chain}。"
            f"接下来两周先动「现在」这一张指向的点，它是最卡的地方；"
            f"「未来」那张是照这个节奏走下去大概会到的结果，可以拿来验证你判断得对不对。"
        )
    return {"verdict": verdict, "cards": card_texts, "summary": summary}
    return {"verdict": "", "cards": card_texts, "summary": summary}


SYSTEM_PROMPT = (
    "你是一位做过上万次面对面咨询的塔罗师，说话直接、落地，专门把牌面对应用户当下的具体处境。\n"
    "硬性要求：\n"
    "1. 先答后论。第一句必须正面回答用户提出的那个问题，能判断就判断（例如“偏向会成”“这两三周内不适合动”“对方目前没有主动的意愿”），"
    "不许先讲牌的历史、不许反问用户、不许用“要看具体情况/因人而异/取决于你自己”这类话开头。\n"
    "2. 每张牌都必须写满四件事：牌名与正逆位 → 这张牌本身的意象说明什么状态 → 这个状态对应到用户问题的哪个具体方面 → "
    "一条明天就能执行的动作（要说清“做什么、对谁、说什么或准备什么”，不能只写“多沟通”“调整心态”）。\n"
    "3. 绝对禁止这些万能句式：保持平常心、顺其自然、一切都会好起来、相信自己的直觉、多沟通多包容、"
    "机会与挑战并存、时间会给你答案、心态最重要、跟随内心的声音、该来的总会来。\n"
    "4. 该给概率就给概率（例如“七成概率对方近期不会回消息”“大概率还要再等两到四周”），但必须给倾向，不许两头都说。\n"
    "5. 用户问题只要涉及时间，就要给一个可以核对的时间窗（例如“接下来两到三周”“这个月内”）。\n"
    "6. 语言口语化，不堆“能量场、宇宙、高频、频率”这类玄学词，不用排比句凑字数。\n"
    "7. 不替用户做重大决定（分手、辞职、投资），但要明确告诉他现在该做什么、不该做什么。"
)


def analyze_tarot(cards, question, spread_label=""):
    """结合用户提问与抽到的牌，调用大模型生成具体解读。

    返回 {"verdict": 一句话结论, "cards": [每牌分析...], "summary": 整体结论}；
    Key 未配置 / 多次调用失败时返回 None，由调用方改用 build_local_analysis 兜底。
    """
    if not getattr(settings, "LLM_API_KEY", ""):
        return None

    question = (question or "").strip() or "未填写具体问题"
    suit_rows = []
    for i, c in enumerate(cards, 1):
        suit_cn = SUIT_LABEL.get(c["suit"], c["suit"])
        dir_cn = "正位" if c["upright"] else "逆位"
        suit_rows.append(
            f"{i}. 位置「{c['position']}」：{c['name']}（{c['name_en']}，{suit_cn}，{dir_cn}）"
            f" 关键词：{c['keywords']}\n   参考牌意：{c['reading']}"
        )
    cards_block = "\n".join(suit_rows)

    card_slots = ", ".join(f'"第{i}张牌分析"' for i in range(1, len(cards) + 1))
    user_prompt = (
        f"牌阵：{spread_label or '未指定'}\n"
        f"用户提问：{question}\n\n"
        f"抽到的牌（按位置顺序）：\n{cards_block}\n\n"
        "请只输出一个 JSON 对象，不要任何多余文字，格式为：\n"
        f'{{"verdict": "三十字内，直接回答用户的问题：给判断和最关键的那条理由", '
        f'"cards": [{card_slots}], '
        '"summary": "针对提问的完整结论，三到五句：先明确回答能不能/该不该/什么时候，再给两到三条具体的下一步动作，'
        '动作要能照着做，并带上时间窗"}\n'
        f"cards 数组长度必须正好是 {len(cards)}。"
    )

    payload = {
        "model": settings.LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 900,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }
    endpoint = f"{settings.LLM_API_BASE.rstrip('/')}/chat/completions"

    # 偶发超时 / 5xx 直接换一次重试，避免用户侧“等半天什么都没有”
    content = ""
    for _ in range(LLM_RETRY):
        try:
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=LLM_TIMEOUT)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
            content = ""
            continue
        if (content or "").strip():
            break

    if not (content or "").strip():
        return None

    parsed = _extract_json(content)
    if parsed is None:
        # 模型没按 JSON 输出：按字段抢救，抢不到就返回 None 交给本地兜底，
        # 绝不把原始 JSON 文本当成答案展示给用户
        salvaged = _salvage_fields(content)
        if not salvaged.get("summary") and not salvaged.get("cards"):
            return None
        parsed = salvaged

    ai_cards = parsed.get("cards") or []
    summary = str(parsed.get("summary") or "").strip()
    verdict = str(parsed.get("verdict") or "").strip()
    # 长度与牌数对齐：不足补 None，超出截断
    ai_cards = (list(ai_cards) + [None] * len(cards))[: len(cards)]
    if not summary:
        return None
    return {"verdict": verdict, "cards": ai_cards, "summary": summary}
