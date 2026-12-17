"""营销方案生成：本地规则版。

输入产品资料、渠道、目标、周期和预算，输出可执行的内容节奏、
渠道组合、预算拆分、指标与风险清单。不调用 AI，不编造事实。
"""
from __future__ import annotations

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

CHANNEL_SHARES = {
    "xiaohongshu": 35,
    "douyin": 35,
    "gongzhonghao": 15,
    "pengyouquan": 15,
}


def _points(features: str, limit: int = 3) -> list[str]:
    parts = []
    for part in re.split(r"[，,。；;\n]+", features or ""):
        part = part.strip()
        if part and part not in parts:
            parts.append(part)
    return parts[:limit]


def _channels(platform: str) -> list[str]:
    if platform in engine.PLATFORMS:
        return [platform]
    return list(engine.PLATFORMS)


def _channel_rows(channels: list[str], points: list[str]) -> list[dict]:
    rows = []
    single = len(channels) == 1
    for key in channels:
        role, content = CHANNEL_ROLES[key]
        share = 100 if single else CHANNEL_SHARES[key]
        rows.append({
            "key": key,
            "name": engine.PLATFORMS[key]["name"],
            "role": role,
            "content": content,
            "share": share,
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


def _topics(product: str, points: list[str], goal: str) -> list[str]:
    first = points[0] if points else "真实卖点"
    topics = [
        f"卖点拆解：把「{first}」放进一个具体使用场景，讲清楚为什么值得选。",
        "真实问答：把价格、规格、保存/使用方式和售后规则一次说清。",
        "过程记录：用真实素材展示选品、打包、制作或使用过程，不摆拍。",
        "互动选题：让用户投票或提问，收集下一轮内容素材。",
    ]
    if goal == "复购促活":
        topics.insert(1, "老客回访：邀请真实用户复述使用感受，避免代写评价。")
    if goal == "节点促销":
        topics.insert(0, "节点清单：把产品放进具体的礼赠/囤货/家庭分享场景，不制造虚假稀缺。")
    return topics[:5]


def _risks(audit: dict) -> list[str]:
    risks = []
    if audit.get("counts", {}).get("high", 0):
        risks.append("当前素材自检存在高风险词，先改写后再用于投放；不要直接把风险词复制到广告图。")
    risks.extend([
        "不承诺销量、流量或投资回报；KPI 是过程目标，不是保证结果。",
        "价格、库存、活动时间和售后规则要以实际页面为准，发布前再次确认。",
        "平台规则不同：小红书重真实分享，抖音重内容表达，公众号重信息真实，朋友圈重私域关系。",
        "AI 只辅助文案与画面；事实、标签、版权和最终发布仍需人工确认。",
    ])
    return risks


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
    points = _points(features)
    category = content_gaps.detect_category(f"{product} {features}") or "通用"
    audience = CATEGORY_AUDIENCE.get(category, CATEGORY_AUDIENCE["通用"])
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
        "channel_rows": _channel_rows(channels, points),
        "rhythm": _rhythm(days),
        "budget_rows": _budget_rows(budget),
        "topics": _topics(product, points, goal),
        "kpis": GOALS[goal]["kpis"],
        "focus": GOALS[goal]["focus"],
        "risks": _risks(audit),
        "audit": audit,
        "budget_label": f"¥{budget:,}" if budget else "未填写（按比例）",
    }
    plan["markdown"] = to_markdown(plan)
    return plan


def to_markdown(plan: dict) -> str:
    lines = [
        f"# {plan['product']} 营销方案",
        "",
        f"- 目标：{plan['goal']}",
        f"- 周期：{plan['days']} 天",
        f"- 预算：{plan['budget_label']}",
        f"- 渠道：{' / '.join(row['name'] for row in plan['channel_rows'])}",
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
    lines.extend(["", "## 3. 渠道组合", "| 渠道 | 角色 | 内容形式 | 预算占比 |", "| --- | --- | --- | --- |"])
    lines.extend(
        f"| {row['name']} | {row['role']} | {row['content']} | {row['share']}% |"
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
    return "\n".join(lines)
