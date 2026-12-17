"""离线评测：不调用模型，也能回归提示词契约、解析器和本地生成质量。

用法：
    python evaluation.py
"""
from __future__ import annotations

import json

import engine
import prompting

PLATFORMS = list(engine.PLATFORMS)

LOCAL_CASES = [
    ("烟台红富士苹果", "脆甜多汁，产地直发，果园现摘现发，果径80mm以上，坏果包赔。"),
    ("烟台大樱桃", "现摘现发，果径大，酸甜多汁，冷链发货。"),
    ("日照绿茶", "清香耐泡，春茶采摘，独立小包装。"),
    ("祛痘精华", "祛痘，清爽，油皮适用，水杨酸。"),
    ("降噪耳机", "主动降噪，40小时续航，蓝牙5.3。"),
    ("实木收纳架", "实木，免安装，适合小户型。"),
]

PLATFORM_MARKERS = {
    "xiaohongshu": ("这次可以冲", "最近在试", "被问爆"),
    "douyin": ("别再乱买", "怎么选", "同样的预算"),
    "gongzhonghao": ("怎么选", "关于", "真实体验"),
    "pengyouquan": ("最近在试", "用了几天", "不吹不黑"),
}

PARSER_FIXTURES = {
    "valid": {
        "raw": '{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔，适合日常吃。","platform":"xiaohongshu","angle":"产地"}]}',
        "structured": True,
    },
    "fenced": {
        "raw": '```json\n{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔，适合日常吃。","platform":"xiaohongshu"}]}\n```',
        "structured": True,
    },
    "wrong_platform": {
        "raw": '{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔。","platform":"douyin"}]}',
        "structured": False,
    },
    "plain_fallback": {
        "raw": "烟台苹果脆甜多汁，产地直发。\n坏果包赔，收到先检查。",
        "structured": False,
    },
}


def evaluate_local() -> dict:
    total = compliance = length_ok = style_ok = 0
    unique = set()
    total_texts = 0
    for product, features in LOCAL_CASES:
        for platform in PLATFORMS:
            copies = engine.generate_local(product, features, platform, count=3)
            for text in copies:
                total += 1
                total_texts += 1
                unique.add(text)
                report = engine.audit(text)
                compliance += int(report["counts"]["high"] == 0 and report["level"] in ("safe", "low"))
                length_ok += int(8 <= len(text) <= 80)
                style_ok += int(any(marker in text for marker in PLATFORM_MARKERS[platform]))
    return {
        "cases": len(LOCAL_CASES),
        "copies": total,
        "compliance_rate": round(compliance / total, 4) if total else 0,
        "length_rate": round(length_ok / total, 4) if total else 0,
        "platform_style_rate": round(style_ok / total, 4) if total else 0,
        "diversity_rate": round(len(unique) / total_texts, 4) if total_texts else 0,
    }


def evaluate_prompt_contract() -> dict:
    checked = passed = 0
    roles_ok = guides_ok = examples_ok = json_ok = 0
    for platform in PLATFORMS:
        messages = prompting.build_messages("烟台红富士苹果", "脆甜多汁，产地直发，果园现摘现发", platform, 3)
        checked += 1
        ok = True
        if [message["role"] for message in messages] != ["system", "user", "assistant", "user"]:
            ok = False
        else:
            roles_ok += 1
        system = messages[0]["content"]
        guide = prompting.PLATFORM_GUIDES[platform]
        if guide in system and "指令优先级" in system:
            guides_ok += 1
        else:
            ok = False
        if "正例" in system and "反例" in system and platform in prompting.NEGATIVE_EXAMPLES:
            examples_ok += 1
        else:
            ok = False
        example_json = messages[2]["content"]
        parsed = prompting.parse_ai_response(example_json, count=3, platform=platform)
        if parsed["structured"] and len(parsed["copies"]) == 3:
            json_ok += 1
        else:
            ok = False
        if ok:
            passed += 1
    return {
        "platforms": checked,
        "pass_rate": round(passed / checked, 4) if checked else 0,
        "roles_rate": round(roles_ok / checked, 4) if checked else 0,
        "platform_guide_rate": round(guides_ok / checked, 4) if checked else 0,
        "positive_negative_rate": round(examples_ok / checked, 4) if checked else 0,
        "few_shot_json_rate": round(json_ok / checked, 4) if checked else 0,
    }


def evaluate_parser() -> dict:
    structured_expected = structured_ok = 0
    fallback_expected = fallback_ok = 0
    details = {}
    for name, case in PARSER_FIXTURES.items():
        parsed = prompting.parse_ai_response(case["raw"], count=3, platform="xiaohongshu")
        structured = bool(parsed["structured"])
        if case["structured"]:
            structured_expected += 1
            structured_ok += int(structured and bool(parsed["copies"]))
        else:
            fallback_expected += 1
            fallback_ok += int(not structured and bool(parsed["copies"]))
        details[name] = {"structured": structured, "copies": len(parsed["copies"])}
    return {
        "structured_rate": round(structured_ok / structured_expected, 4) if structured_expected else 0,
        "fallback_rate": round(fallback_ok / fallback_expected, 4) if fallback_expected else 0,
        "details": details,
    }


def run_offline_evaluation() -> dict:
    local = evaluate_local()
    prompt = evaluate_prompt_contract()
    parser = evaluate_parser()
    overall = (
        local["compliance_rate"] >= 1.0
        and local["length_rate"] >= 1.0
        and local["platform_style_rate"] >= 0.9
        and local["diversity_rate"] >= 0.8
        and prompt["pass_rate"] >= 1.0
        and parser["structured_rate"] >= 1.0
        and parser["fallback_rate"] >= 1.0
    )
    return {
        "offline": True,
        "prompt_version": prompting.PROMPT_VERSION,
        "local": local,
        "prompt": prompt,
        "parser": parser,
        "overall_pass": overall,
    }


if __name__ == "__main__":
    print(json.dumps(run_offline_evaluation(), ensure_ascii=False, indent=2))
