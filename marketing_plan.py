"""营销方案生成：本地规则版。

输入产品资料、渠道、目标、周期和预算，输出可执行的内容节奏、渠道组合、
预算拆分、素材缺口、阶段执行矩阵、指标口径与风险清单。
不调用 AI，不编造事实；所有数值由本文件确定性计算，并在 generate 末尾自检。
"""
from __future__ import annotations

import copy
import re

import content_gaps
import engine

GOALS = {
    "品牌曝光": {
        "kpis": ["曝光量", "互动率", "收藏/转发", "主页访问"],
        "focus": "先让更多人记住产品与真实卖点，避免一开始就硬推价格。",
    },
    "新品种草": {
        "kpis": ["互动率", "收藏量", "搜索/咨询", "首单转化"],
        "focus": "用真实场景和使用体验降低第一次尝试的门槛。",
    },
    "节点促销": {
        "kpis": ["点击率", "咨询量", "下单量", "核销/发货"],
        "focus": "先确认活动机制、库存和价格，再集中放大表达。",
    },
    "复购促活": {
        "kpis": ["复购率", "老客互动", "评价/晒单", "私域留存"],
        "focus": "把老客反馈变成新内容，用服务与真实体验带动复购。",
    },
}

# 指标只给口径与采集方式，不给目标值：没有实测数据就不承诺效果
KPI_DEFS = {
    "曝光量": ("内容被平台展示的次数", "平台后台数据面板，按发布渠道分别记录"),
    "互动率": ("点赞、评论、收藏、转发之和除以曝光量", "后台导出后按单篇计算，不用估算值"),
    "收藏/转发": ("单篇被收藏与被转发的次数", "平台后台，逐篇记录"),
    "主页访问": ("点击进入账号主页的人次", "平台后台主页数据"),
    "收藏量": ("单篇被收藏的次数", "平台后台，逐篇记录"),
    "搜索/咨询": ("通过站内搜索或私信产生的咨询数", "客服记录或私信后台，人工统计"),
    "首单转化": ("首次下单人数除以咨询人数", "订单后台与咨询记录对照"),
    "点击率": ("点击次数除以曝光量", "投放后台或平台数据面板"),
    "咨询量": ("活动期内收到的问题与询价条数", "客服记录，按天统计"),
    "下单量": ("活动期内的成交单数", "订单后台，剔除退款单"),
    "核销/发货": ("核销或实际发货的订单数加履约异常数", "核销系统与发货记录"),
    "复购率": ("复购人数除以已购人数", "订单后台按用户去重统计"),
    "老客互动": ("老客点赞、评论、晒单的条数", "评论区与私域群，人工标记"),
    "评价/晒单": ("带图或带使用描述的评价条数", "平台评价区，剔除代写与刷单"),
    "私域留存": ("周期末仍在群或好友列表的活跃人数", "私域工具后台，按活跃度分层"),
}

CATEGORY_AUDIENCE = {
    "农产品": "关注产地、新鲜度、家庭日常食用与性价比的人群；适合用产地、采摘和售后信息建立信任。",
    "食品": "关注配料、口感、方便储存与家庭分享的消费者；适合用试吃、搭配和保存场景种草。",
    "美妆": "关注成分、肤感、使用场景和真实体验的消费者；避免医疗功效暗示。",
    "数码": "关注性能、使用场景、价格与售后的消费者；用参数、实测和对比降低决策成本。",
    "家居": "关注空间利用、材质、安装便利与家庭场景的消费者；用真实居家场景展示细节。",
    "通用": "对产品真实卖点和具体使用场景感兴趣的人群；先补齐事实，再扩大传播。",
}

CHANNEL_ROLES = {
    "xiaohongshu": ("种草与信任", "图文笔记、使用场景、真实体验、问答"),
    "douyin": ("曝光与转化", "短视频、口播、对比演示、直播切片"),
    "gongzhonghao": ("深度解释", "图文长文、选购指南、品牌故事、FAQ"),
    "pengyouquan": ("私域与复购", "短文案、海报、老客回访、朋友圈互动"),
}

# 渠道占比随目标变化：目标决定主战场，而不是所有目标都均分
GOAL_CHANNEL_SHARES = {
    "品牌曝光": {"xiaohongshu": 40, "douyin": 25, "gongzhonghao": 20, "pengyouquan": 15},
    "新品种草": {"xiaohongshu": 45, "douyin": 30, "gongzhonghao": 10, "pengyouquan": 15},
    "节点促销": {"xiaohongshu": 20, "douyin": 45, "gongzhonghao": 10, "pengyouquan": 25},
    "复购促活": {"xiaohongshu": 15, "douyin": 20, "gongzhonghao": 15, "pengyouquan": 50},
}

CHANNEL_REASONS = {
    ("品牌曝光", "xiaohongshu"): "图文适合长期沉淀搜索与信任",
    ("品牌曝光", "douyin"): "短视频负责首轮触达与记忆点",
    ("品牌曝光", "gongzhonghao"): "长文承接搜索与深度了解",
    ("品牌曝光", "pengyouquan"): "熟人圈层做二次扩散",
    ("新品种草", "xiaohongshu"): "笔记是种草主阵地，评论可直接答疑",
    ("新品种草", "douyin"): "演示类内容降低尝试门槛",
    ("新品种草", "gongzhonghao"): "少量长文补齐选购信息",
    ("新品种草", "pengyouquan"): "老客与熟人先试用再扩散",
    ("节点促销", "xiaohongshu"): "节点内容做比价与清单",
    ("节点促销", "douyin"): "即时转化主战场，配合直播切片",
    ("节点促销", "gongzhonghao"): "活动规则与售后说明集中澄清",
    ("节点促销", "pengyouquan"): "私域提醒与老客复购",
    ("复购促活", "xiaohongshu"): "晒单与真实评价沉淀",
    ("复购促活", "douyin"): "老客使用场景二次创作",
    ("复购促活", "gongzhonghao"): "服务与售后说明维护信任",
    ("复购促活", "pengyouquan"): "私域为主要复购渠道",
}

# 阶段类型 × 渠道：给出动作与产出物，替代笼统的阶段描述
PHASE_CHANNEL_ACTIONS = {
    "open": {
        "xiaohongshu": ("发 2–3 篇真实场景笔记，测试标题与封面", "笔记草稿 2–3 篇"),
        "douyin": ("拍 2 条 15 秒口播，测试开头钩子", "短视频 2 条"),
        "gongzhonghao": ("发 1 篇选购或答疑长文，承接搜索", "长文 1 篇"),
        "pengyouquan": ("把产品图与短文案发给老客与熟人圈层", "短文案 1–2 条"),
    },
    "push": {
        "xiaohongshu": ("围绕数据最好的场景连续发布，评论区做问答", "笔记 3–5 篇"),
        "douyin": ("放大表现最好的钩子，补对比演示与直播切片", "视频 3–5 条"),
        "gongzhonghao": ("把高频问题整理成 FAQ 长文", "FAQ 长文 1 篇"),
        "pengyouquan": ("老客回访并邀请晒单，避免代写评价", "回访话术 + 海报"),
    },
    "close": {
        "xiaohongshu": ("整理评论问题，沉淀为下一轮选题", "选题清单 1 份"),
        "douyin": ("复盘完播与互动，标记可复用镜头", "复盘表 1 份"),
        "gongzhonghao": ("更新价格、活动与售后说明，避免过期信息", "更新后长文"),
        "pengyouquan": ("活动结束即下架或更新促销信息", "更新后文案"),
    },
}

# 可核对事实的识别线索：带数字、单位、认证、产地、规格、时效的描述优先当卖点
FACT_PATTERN = re.compile(
    r"(\d|克|千克|斤|毫升|升|度|天|小时|年|月|元|包|盒|袋|罐|箱|片|颗|粒|只|家|亩|产地|原产|认证|检测|标准|规格|保质|包邮|发货|现摘|当天|冷链)"
)


def _split(features: str) -> list[str]:
    parts = []
    for part in re.split(r"[，,。；;、\n\r]+", features or ""):
        part = part.strip()
        if part and part not in parts:
            parts.append(part)
    return parts


def _dedupe(parts: list[str]) -> list[str]:
    """去掉被更长片段完全包含的短片段，保留信息更多的表达。"""
    kept = []
    for part in sorted(parts, key=len, reverse=True):
        if any(part in other and part != other for other in kept):
            continue
        kept.append(part)
    return kept


def _is_fact(part: str) -> bool:
    return bool(FACT_PATTERN.search(part))


def _classify(features: str) -> dict:
    """把素材切成可用卖点、可核对事实与被合规预审标记的表述三类。"""
    facts, claims, blocked = [], [], []
    for part in _dedupe(_split(features)):
        audit = engine.audit(part)
        high = audit.get("counts", {}).get("high", 0)
        if high:
            blocked.append({
                "text": part,
                "words": [item["word"] for item in audit.get("violations", []) if item["severity"] == "high"],
                "suggest": [item["suggest"] for item in audit.get("violations", []) if item["severity"] == "high"],
            })
            continue
        (facts if _is_fact(part) else claims).append(part)
    # 事实优先，其次信息量；情感表达排在后面并标注需事实支撑
    points = (facts + claims)[:4]
    return {
        "points": points,
        "facts": facts,
        "claims": [part for part in claims if part in points],
        "blocked": blocked,
    }


def _channels(platform: str) -> list[str]:
    if platform in engine.PLATFORMS:
        return [platform]
    return list(engine.PLATFORMS)


def _channel_rows(channels: list[str], points: list[str], goal: str) -> list[dict]:
    rows = []
    single = len(channels) == 1
    shares = GOAL_CHANNEL_SHARES.get(goal, GOAL_CHANNEL_SHARES["品牌曝光"])
    for key in channels:
        role, content = CHANNEL_ROLES[key]
        share = 100 if single else shares[key]
        reason = CHANNEL_REASONS.get((goal, key), "按目标分配的辅助渠道")
        if single:
            reason = "只投单渠道，全部预算集中在此"
        rows.append({
            "key": key,
            "name": engine.PLATFORMS[key]["name"],
            "role": role,
            "content": content,
            "share": share,
            "reason": reason,
            "proof": points[0] if points else "待补充真实卖点",
        })
    return rows


def _rhythm(days: int) -> list[dict]:
    if days == 7:
        phases = [
            ("预热", "第 1–2 天", "测试素材与标题，建立承接"),
            ("集中", "第 3–5 天", "放大表现好的内容与渠道"),
            ("收口", "第 6–7 天", "复盘数据，沉淀下一轮选题"),
        ]
    elif days == 30:
        phases = [
            ("测试", "第 1–5 天", "小范围测试卖点、标题与渠道"),
            ("放量", "第 6–20 天", "集中发布，按数据逐步加码"),
            ("收口", "第 21–30 天", "复盘高互动主题，安排复购/回访"),
        ]
    else:
        phases = [
            ("预热", "第 1–3 天", "确认事实与素材，测试两个开头"),
            ("集中", "第 4–10 天", "按渠道节奏连续发布，放大有效主题"),
            ("收口", "第 11–14 天", "整理数据与评论，形成复盘清单"),
        ]
    return [
        {"phase": phase, "days": span, "focus": focus, "actions": _phase_actions(phase)}
        for phase, span, focus in phases
    ]


def _phase_kind(phase: str) -> str:
    if phase in ("预热", "测试"):
        return "open"
    if phase in ("集中", "放量"):
        return "push"
    return "close"


def _phase_actions(phase: str) -> list[str]:
    if phase in ("预热", "测试"):
        return [
            "用真实素材做 2–3 个标题/开头版本，先小范围测试。",
            "明确评论、私信或店铺的承接方式，避免流量来了接不住。",
            "先核对产品事实、价格、库存与售后规则。",
        ]
    if phase in ("集中", "放量"):
        return [
            "围绕高互动主题连续发布，不在多个卖点之间频繁跳转。",
            "把高频问题整理成问答内容，减少重复解释成本。",
            "只放大数据表现好的内容，不因焦虑同时铺所有选题。",
        ]
    return [
        "记录曝光、互动、咨询/转化和评论问题。",
        "把有效选题和无效表达分别归档，作为下一轮素材。",
        "对节日/促销内容，在活动结束后及时下架或更新。",
    ]


def _matrix(rhythm: list[dict], channels: list[str]) -> list[dict]:
    """阶段 × 渠道的执行矩阵：每个阶段每个渠道给一条动作和产出物。"""
    rows = []
    for phase in rhythm:
        kind = _phase_kind(phase["phase"])
        for key in channels:
            action, output = PHASE_CHANNEL_ACTIONS[kind][key]
            rows.append({
                "phase": phase["phase"],
                "days": phase["days"],
                "channel": engine.PLATFORMS[key]["name"],
                "channel_key": key,
                "action": action,
                "output": output,
            })
    return rows


def _budget_rows(budget: int) -> list[dict]:
    items = [
        ("内容制作", 40),
        ("流量投放/加热", 30),
        ("达人/合作/样品", 20),
        ("机动与复盘", 10),
    ]
    rows = [{"item": name, "share": share, "amount": int(budget * share / 100) if budget else 0} for name, share in items]
    if budget:
        diff = budget - sum(row["amount"] for row in rows)
        rows[0]["amount"] += diff
    return rows


def _gaps(product: str, features: str, category: str, limit: int = 5) -> dict:
    """复用方向补全的扫描结果：营销方案要用它决定「写什么」，而不只是「怎么写」。"""
    result = content_gaps.analyze(product, "", category=category, limit=limit, source=features)
    items = [
        {
            "name": item["name"],
            "priority": item["priority"],
            "available": item["available"],
            "angle": item["angle"],
            "evidence": item["evidence"],
        }
        for item in result["recommended"]
    ]
    return {
        "score": result["score"],
        "level": result["level"],
        "covered_count": result["covered_count"],
        "total": result["total"],
        "available_count": result["available_count"],
        "summary": result["summary"],
        "items": items,
    }


def _topics(product: str, points: list[str], goal: str, gaps: dict) -> list[str]:
    first = points[0] if points else "真实卖点"
    topics = []
    kind = "节点促销" if goal == "节点促销" else goal
    if kind == "复购促活":
        topics.append("老客回访：邀请真实用户复述使用感受，避免代写评价。")
    if kind == "节点促销":
        topics.append("节点清单：把产品放进具体的礼赠/囤货/家庭分享场景，不制造虚假稀缺。")
    topics.append(f"卖点拆解：把「{first}」放进一个具体使用场景，讲清楚为什么值得选。")
    # 缺口优先：素材里已有事实的方向可以直接写，缺事实的方向必须先确认
    for item in gaps["items"]:
        if item["available"]:
            topics.append(f"补「{item['name']}」：{item['angle']}（素材已有，可直接写）")
        else:
            topics.append(f"补「{item['name']}」：{item['angle']}（先向产品方确认事实，再写）")
        if len(topics) >= 5:
            break
    topics.append("真实问答：把价格、规格、保存/使用方式和售后规则一次说清。")
    return topics[:6]


def _risks(audit: dict, blocked: list[dict]) -> list[str]:
    risks = []
    if audit.get("counts", {}).get("high", 0):
        risks.append("当前素材自检存在高风险词，先改写后再用于投放；不要直接把风险词复制到广告图。")
    if blocked:
        words = sorted({word for item in blocked for word in item["words"]})
        risks.append(f"已剔除 {len(blocked)} 条被判定含高危词的表述（{'、'.join(words)}），人工确认是误判还是改写后再用。")
    risks.extend([
        "不承诺销量、流量或投资回报；KPI 是过程目标，不是保证结果。",
        "价格、库存、活动时间和售后规则要以实际页面为准，发布前再次确认。",
        "平台规则不同：小红书重真实分享，抖音重内容表达，公众号重信息真实，朋友圈重私域关系。",
        "AI 只辅助文案与画面；事实、标签、版权和最终发布仍需人工确认。",
    ])
    return risks


def _kpi_rows(goal: str) -> list[dict]:
    rows = []
    for name in GOALS[goal]["kpis"]:
        definition, method = KPI_DEFS.get(name, ("待定义", "待确定采集方式"))
        rows.append({"name": name, "definition": definition, "method": method})
    return rows


def share_text(share) -> str:
    """占比渲染：模型没给时显示「未给出」，不冒充 0。"""
    return f"{share}%" if isinstance(share, (int, float)) else "未给出"


def validate(plan: dict) -> list[str]:
    """自检：占比合计、金额合计、执行矩阵完整性与文案非空。"""
    issues = []
    if not plan["channel_rows"]:
        issues.append("渠道组合为空")
    else:
        shares = [row["share"] for row in plan["channel_rows"] if isinstance(row.get("share"), (int, float))]
        if len(shares) == len(plan["channel_rows"]) and sum(shares) != 100:
            issues.append(f"渠道占比合计为 {sum(shares)}，应为 100")
    budget_total = sum(row["share"] for row in plan["budget_rows"])
    if budget_total != 100:
        issues.append(f"预算占比合计为 {budget_total}，应为 100")
    if plan["budget"]:
        amount = sum(row["amount"] for row in plan["budget_rows"])
        if amount != plan["budget"]:
            issues.append(f"预算金额合计为 {amount}，应为 {plan['budget']}")
    if not plan["rhythm"]:
        issues.append("执行节奏为空")
    expected = len(plan["rhythm"]) * len(plan["channel_rows"])
    if len(plan["matrix"]) != expected:
        issues.append(f"执行矩阵 {len(plan['matrix'])} 行，应为 {expected} 行")
    if not plan["topics"]:
        issues.append("内容选题为空")
    return issues


def generate(
    product: str,
    features: str,
    platform: str = "xiaohongshu",
    goal: str = "品牌曝光",
    days: int = 14,
    budget: int = 0,
) -> dict:
    product = (product or "").strip() or "好品山东"
    features = (features or "").strip()
    goal = goal if goal in GOALS else "品牌曝光"
    days = days if days in (7, 14, 30) else 14
    budget = max(0, int(budget or 0))
    channels = _channels(platform)
    classified = _classify(features)
    points = classified["points"]
    category = content_gaps.detect_category(f"{product} {features}") or "通用"
    audience = CATEGORY_AUDIENCE.get(category, CATEGORY_AUDIENCE["通用"])
    gaps = _gaps(product, features, category)
    positioning = (
        f"围绕「{goal}」，用可核对的真实信息建立信任，"
        f"把「{points[0] if points else '真实卖点'}」讲成连续内容，而不是一次性硬广。"
    )
    theme = {
        "品牌曝光": f"{product}·真实卖点透明计划",
        "新品种草": f"{product}·真实场景体验",
        "节点促销": f"{product}·节点备选清单",
        "复购促活": f"{product}·老客口碑回访",
    }[goal]
    audit = engine.audit(f"{product}\n{features}")
    rhythm = _rhythm(days)
    channel_rows = _channel_rows(channels, points, goal)
    plan = {
        "product": product,
        "features": features,
        "platform": platform,
        "channels": channels,
        "goal": goal,
        "days": days,
        "budget": budget,
        "category": category,
        "audience": audience,
        "positioning": positioning,
        "theme": theme,
        "points": points,
        "claims": classified["claims"],
        "blocked": classified["blocked"],
        "channel_rows": channel_rows,
        "rhythm": rhythm,
        "matrix": _matrix(rhythm, channels),
        "budget_rows": _budget_rows(budget),
        "topics": _topics(product, points, goal, gaps),
        "gaps": gaps,
        "kpis": GOALS[goal]["kpis"],
        "kpi_rows": _kpi_rows(goal),
        "focus": GOALS[goal]["focus"],
        "risks": _risks(audit, classified["blocked"]),
        "audit": audit,
        "budget_label": f"¥{budget:,}" if budget else "未填写（按比例）",
        "mode": "本地规则引擎",
        "ai_generated": False,
        "ai_model": "",
        "warning": "",
    }
    plan["issues"] = validate(plan)
    plan["markdown"] = to_markdown(plan)
    return plan


def _safe_ai_text(value: str) -> bool:
    return engine.audit(str(value or "").strip())["counts"]["high"] == 0


def merge_ai(plan: dict, ai_plan: dict, model: str = "", warning: str = "") -> dict:
    """把 AI 方案摘要合并进本地完整方案。

    结构、预算、节奏、合规清单仍用本地确定性结果；AI 只增强策略表达。
    AI 文本若命中高风险词，保留本地对应字段，避免绕过合规预检。
    """
    merged = copy.deepcopy(plan)
    for key in ("theme", "positioning", "audience"):
        value = str(ai_plan.get(key) or "").strip()
        if value and _safe_ai_text(value):
            merged[key] = value
    for key in ("points", "topics", "kpis"):
        value = ai_plan.get(key)
        if isinstance(value, list):
            cleaned = [str(item).strip() for item in value if str(item).strip() and _safe_ai_text(item)]
            if cleaned:
                merged[key] = cleaned
    channel_content = ai_plan.get("channel_content") or []
    if isinstance(channel_content, list):
        mapping = {
            str(item.get("platform")): str(item.get("content") or "").strip()
            for item in channel_content
            if isinstance(item, dict) and item.get("content") and _safe_ai_text(item.get("content"))
        }
        for row in merged.get("channel_rows", []):
            if row.get("key") in mapping:
                row["content"] = mapping[row["key"]]
    merged["mode"] = "AI 增强"
    merged["ai_generated"] = True
    merged["ai_model"] = model
    merged["warning"] = warning
    merged["issues"] = validate(merged)
    merged["markdown"] = to_markdown(merged)
    return merged


def to_markdown(plan: dict) -> str:
    lines = [
        f"# {plan['product']} 营销方案",
        "",
        f"- 目标：{plan['goal']}",
        f"- 周期：{plan['days']} 天",
        f"- 预算：{plan['budget_label']}",
        f"- 渠道：{' / '.join(row['name'] for row in plan['channel_rows'])}",
        f"- 生成模式：{plan.get('mode', '本地规则引擎')}",
        "",
        "## 1. 核心策略",
        f"- 人群：{plan['audience']}",
        f"- 定位：{plan['positioning']}",
        f"- 主题：{plan['theme']}",
        f"- 重点：{plan['focus']}",
        "",
        "## 2. 核心卖点",
    ]
    lines.extend(f"- {point}" for point in plan["points"] or ["待补充真实卖点"])
    if plan["claims"]:
        lines.append(f"- 需事实支撑：{'、'.join(plan['claims'])}（发布前补可核对信息）")
    for item in plan["blocked"]:
        lines.append(f"- 已剔除：{item['text']}（命中 {'、'.join(item['words'])}，需改写或删除）")
    lines.extend(["", "## 3. 渠道组合", "| 渠道 | 角色 | 内容形式 | 预算占比 | 分配理由 |", "| --- | --- | --- | --- | --- |"])
    lines.extend(
        f"| {row['name']} | {row['role']} | {row['content']} | {share_text(row['share'])} | {row['reason']} |"
        for row in plan["channel_rows"]
    )
    lines.extend(["", "## 4. 执行节奏", "| 阶段 | 时间 | 重点 |", "| --- | --- | --- |"])
    lines.extend(f"| {row['phase']} | {row['days']} | {row['focus']} |" for row in plan["rhythm"])
    lines.extend(["", "## 5. 预算拆分", "| 项目 | 占比 | 金额 |", "| --- | --- | --- |"])
    lines.extend(
        f"| {row['item']} | {row['share']}% | {row['amount'] or '—'} |"
        for row in plan["budget_rows"]
    )
    lines.extend(["", "## 6. 内容选题"])
    lines.extend(f"- {topic}" for topic in plan["topics"])
    lines.extend(["", "## 7. 指标与风险"])
    lines.append(f"- 过程指标：{'、'.join(plan['kpis'])}")
    lines.extend(f"- 风险：{risk}" for risk in plan["risks"])
    lines.extend([
        "",
        "## 8. 素材缺口清单",
        f"- 覆盖情况：{plan['gaps']['summary']}（{plan['gaps']['covered_count']}/{plan['gaps']['total']} 个方向，覆盖分 {plan['gaps']['score']}）",
        "",
        "| 方向 | 优先级 | 素材状态 | 补法 |",
        "| --- | --- | --- | --- |",
    ])
    lines.extend(
        f"| {item['name']} | {item['priority']} | {'素材已有' if item['available'] else '先补事实'} | {item['angle']} |"
        for item in plan["gaps"]["items"]
    )
    lines.extend(["", "## 9. 阶段执行矩阵", "| 阶段 | 时间 | 渠道 | 动作 | 产出物 |", "| --- | --- | --- | --- | --- |"])
    lines.extend(
        f"| {row['phase']} | {row['days']} | {row['channel']} | {row['action']} | {row['output']} |"
        for row in plan["matrix"]
    )
    lines.extend(["", "## 10. 指标口径与采集方式", "| 指标 | 定义 | 采集方式 |", "| --- | --- | --- |"])
    lines.extend(f"| {row['name']} | {row['definition']} | {row['method']} |" for row in plan["kpi_rows"])
    lines.extend(["", "> 指标只给口径与采集方式，不设目标值；实际数据以发布后的后台记录为准。"])
    if plan.get("issues"):
        lines.extend(["", "## 自检异常", *(f"- {issue}" for issue in plan["issues"])])
    return "\n".join(lines)
