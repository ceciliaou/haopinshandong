"""好品山东 · GEO合规智能传播工作台（Streamlit 页面）。

保留原来的「输入产品信息 → 生成 → 合规检查 → 传播预判」主流程，
把本地规则引擎、合规预审、传播评分与作品说明装进同一页面。
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import textwrap
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

import streamlit as st

import content
import content_gaps
import engine
import expander
import image_provider
import marketing_plan
import plan_ai
import poster
import prompting

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="好品山东 · GEO合规智能传播工作台",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

MODEL_NAME = "deepseek-ai/DeepSeek-V3.2"
BASE_URL = "https://api.siliconflow.cn/v1"
PLATFORM_KEYS = list(engine.PLATFORMS.keys())
GEN_PLATFORM_KEYS = PLATFORM_KEYS + ["all"]
PLATFORM_LABELS = {key: f'{engine.PLATFORMS[key]["icon"]} {engine.PLATFORMS[key]["name"]}' for key in PLATFORM_KEYS}
PLATFORM_LABELS["all"] = "🌐 全部渠道"


def _load_env() -> str:
    """读取 .env / .evn，不覆盖已经存在的环境变量，也不打印密钥。返回命中的文件名。"""
    used = ""
    for filename in (".env", ".evn"):
        path = Path(__file__).with_name(filename)
        if not path.exists():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "SILICONFLOW_API_KEY":
                used = used or filename
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return used


def _streamlit_secret(name: str) -> str:
    """读取 Streamlit Cloud 的 Secrets；本地没有配置时返回空字符串。"""
    try:
        value = st.secrets.get(name, "")
        return str(value).strip()
    except Exception:
        return ""


_ENV_FILE = _load_env()
API_KEY = (os.getenv("SILICONFLOW_API_KEY", "") or _streamlit_secret("SILICONFLOW_API_KEY")).strip()
API_KEY_SOURCE = (
    f"{_ENV_FILE} 文件" if _ENV_FILE else ("Streamlit Secrets" if _streamlit_secret("SILICONFLOW_API_KEY") else "未配置")
)
API_KEY_MASK = (API_KEY[:6] + "…" + API_KEY[-4:]) if len(API_KEY) > 12 else ("未配置" if not API_KEY else "过短")

# 图像服务独立配置：与文案模型解耦，可单独接入其它 AI
IMAGE_PROVIDER = (
    os.getenv("IMAGE_PROVIDER", "") or _streamlit_secret("IMAGE_PROVIDER") or "siliconflow"
).strip()
IMAGE_API_KEY = (os.getenv("IMAGE_API_KEY", "") or _streamlit_secret("IMAGE_API_KEY")).strip()
IMAGE_BASE_URL = (os.getenv("IMAGE_BASE_URL", "") or _streamlit_secret("IMAGE_BASE_URL")).strip()
IMAGE_MODEL = (
    os.getenv("IMAGE_MODEL", "")
    or _streamlit_secret("IMAGE_MODEL")
    or os.getenv("SILICONFLOW_IMAGE_MODEL", "")
).strip()
IMAGE_SIZE = (os.getenv("IMAGE_SIZE", "") or _streamlit_secret("IMAGE_SIZE")).strip()
# 只有「同一家 siliconflow」才允许复用文案密钥；接别家必须显式配 IMAGE_API_KEY
IMAGE_KEY = IMAGE_API_KEY or (API_KEY if IMAGE_PROVIDER == "siliconflow" else "")
IMAGE_KEY_READY = bool(IMAGE_KEY)
IMAGE_KEY_HINT = (
    ""
    if IMAGE_API_KEY
    else ("（复用 SILICONFLOW_API_KEY）" if IMAGE_KEY else "")
)


# ---------------------------------------------------------------------------
# 视觉样式
# ---------------------------------------------------------------------------

CSS = """
<style>
:root {
  --ink:#102a43; --muted:#627d98; --brand:#0b3a56; --brand-2:#0f766e;
  --gold:#c69e5a; --gold-hi:#e3c68a; --bg:#f5f7fa; --card:#ffffff; --line:#dbe4ee;
  /* 语义色：状态只用这三个来源，不再各写一套 */
  --danger:#b42318; --danger-bg:#fee4e2;
  --warn:#b54708; --warn-bg:#fef0c7;
  --ok:#0f7b4b; --ok-bg:#e7f6ee;
}
.stApp { background:
  radial-gradient(1200px 500px at 10% -10%, #e8f1f8 0%, transparent 55%),
  radial-gradient(900px 500px at 100% 0%, #eef8f4 0%, transparent 45%),
  var(--bg);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stAppDeployButton"], .stDeployButton { display: none !important; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1280px; }

/* 侧边栏 */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0a2a43 0%, #0d3b55 55%, #0b4a54 100%);
  border-right: 1px solid rgba(255,255,255,.06);
}
[data-testid="stSidebar"] * { color: #e6f1f8; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: #ffffff; }
[data-testid="stSidebar"] input, [data-testid="stSidebar"] textarea {
  color: #102a43 !important; background: #f8fbfd !important; border-radius: 10px !important;
}
[data-testid="stSidebar"] [data-baseweb="select"] * { color: #102a43 !important; }
[data-testid="stSidebar"] [data-testid="stAlert"] *,
[data-testid="stSidebar"] .stAlert * { color: #102a43 !important; }
[data-testid="stSidebar"] [data-testid="stAlert"] svg,
[data-testid="stSidebar"] .stAlert svg { color: #0f766e !important; }
[data-testid="stSidebar"] [data-testid="stAlert"] a,
[data-testid="stSidebar"] .stAlert a { color: #0f766e !important; }
[data-testid="stSidebar"] .stButton > button {
  background: linear-gradient(135deg, #d9b478, #c69e5a); color: #14213d; border: 0;
  font-weight: 800; border-radius: 12px; padding: .65rem 1rem;
}
[data-testid="stSidebar"] .stButton > button:hover { filter: brightness(1.04); }
[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,.14); }
.side-brand { display:flex; align-items:center; gap:10px; margin: 4px 0 2px; }
.side-mark {
  width: 38px; height: 38px; border-radius: 11px; display:grid; place-items:center;
  background: linear-gradient(135deg, #e3c68a, #c69e5a); color:#0b2b45; font-weight:900; font-size:18px;
}
.side-title { font-size: 18px; font-weight: 800; letter-spacing:.02em; color:#fff; }
.side-sub { font-size: 11px; color: rgba(230,241,248,.65); letter-spacing:.14em; }
.side-label {
  font-size: 11px; font-weight: 800; letter-spacing:.14em;
  color: rgba(230,241,248,.58);
  margin: 16px 0 6px;
}
.engine-chip {
  display:flex; align-items:center; gap:8px; padding:10px 12px; border-radius:12px;
  background: rgba(255,255,255,.07); border:1px solid rgba(255,255,255,.12);
  font-size:12px; line-height:1.5; color:#dcecf5; margin-top: 10px;
}
.dot { width:8px; height:8px; border-radius:50%; background:#54d38a; box-shadow:0 0 0 4px rgba(84,211,138,.15); flex:none; }
.dot.off { background:#f6ad55; box-shadow:0 0 0 4px rgba(246,173,85,.15); }

/* 首屏 */
.hero {
  position: relative; overflow: hidden; border-radius: 22px; padding: 36px 40px 30px;
  background:
    radial-gradient(600px 260px at 88% 10%, rgba(227,198,138,.16), transparent 60%),
    linear-gradient(120deg, #092a40 0%, #0b3a56 55%, #0e5b58 100%);
  color: #fff; box-shadow: 0 24px 50px rgba(9,38,61,.18); margin-bottom: 18px;
}
.hero:after {
  content:""; position:absolute; right:-70px; bottom:-110px; width:300px; height:300px;
  border-radius:50%; border:1px solid rgba(255,255,255,.12);
}
.hero-kicker { font-size: 11px; letter-spacing:.24em; color:#f6d58b; font-weight:800; }
.hero h1 { font-size: 34px; line-height:1.2; margin: 10px 0 8px; color:#fff; font-weight: 900; }
.hero h1 span { color:#f6d58b; }
.hero p { color: rgba(255,255,255,.78); font-size: 14px; margin: 0; }
.hero-badges { display:flex; flex-wrap:wrap; gap:8px; margin-top: 18px; }
.hero-badge {
  padding: 5px 11px; border-radius: 999px; font-size: 12px; color:#eaf6ff;
  border:1px solid rgba(255,255,255,.18); background: rgba(255,255,255,.08);
}

/* 通用卡片 */
.card {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 18px 20px; box-shadow: 0 8px 24px rgba(16,42,67,.05);
}
.card h3 { margin: 0 0 6px; font-size: 16px; color: var(--ink); }
.card p { margin: 0; color: var(--muted); font-size: 13px; line-height: 1.75; }
.section-kicker {
  font-size: 11px; font-weight: 800; letter-spacing:.16em; color: var(--brand-2);
  margin: 6px 0 10px;
}
.section-title { font-size: 20px; font-weight: 800; color: var(--ink); margin: 0 0 6px; }
.section-desc { color: var(--muted); font-size: 13px; margin: 0 0 14px; }
.stat-grid { display:grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 12px; margin: 12px 0 18px; }
.stat {
  background:#fff; border:1px solid var(--line); border-radius:14px; padding:14px 16px;
}
.stat .label { font-size:11px; color:var(--muted); letter-spacing:.08em; font-weight:700; }
.stat .value { font-size:26px; font-weight:900; color:var(--ink); line-height:1.2; margin-top:2px; }
.stat .hint { font-size:11px; color:var(--muted); }

/* 文案卡 */
.copy-card {
  background:#fff; border:1px solid var(--line); border-radius:16px; padding:18px 20px;
  box-shadow: 0 8px 22px rgba(16,42,67,.05); margin-bottom: 10px;
}
.copy-top { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px; }
.copy-index {
  font-size:11px; font-weight:900; color:#fff; background:var(--brand);
  padding:2px 8px; border-radius:6px; letter-spacing:.08em;
}
.pill { font-size:11px; font-weight:800; padding:3px 9px; border-radius:999px; }
.copy-meta { margin-left:auto; font-size:11px; color:var(--muted); }
.copy-text { color:var(--ink); font-size:14px; line-height:1.9; white-space:pre-wrap; }

/* 风险 */
.risk-mark { padding:1px 4px; border-radius:4px; font-weight:700; }
.risk-high { background:var(--danger-bg); color:var(--danger); }
.risk-mid { background:var(--warn-bg); color:var(--warn); }
.risk-low { background:#fdf6e3; color:#8a6116; }
.annotated {
  background:#fbfcfe; border:1px solid var(--line); border-radius:14px; padding:16px 18px;
  font-size:14px; line-height:2.1; color:var(--ink); white-space:pre-wrap;
}
.risk-item {
  display:flex; gap:10px; align-items:flex-start; padding:12px 14px; border:1px solid var(--line);
  border-radius:12px; background:#fff; margin-bottom:8px;
}
.risk-item .tag { font-size:11px; font-weight:800; padding:2px 8px; border-radius:6px; flex:none; }
.risk-item .body { font-size:13px; color:var(--ink); line-height:1.65; }
.risk-item .body small { color:var(--muted); }

/* 关键词 / 徽章 */
.keyword-row { display:flex; flex-wrap:wrap; gap:7px; margin: 4px 0 14px; }
.keyword-chip {
  padding:4px 11px; border-radius:999px; background:#eef6f4; color:#0f766e;
  border:1px solid #cfe9e2; font-size:12px; font-weight:700;
}
.tag-chip {
  padding:4px 10px; border-radius:999px; background:#fdf6e3; color:#8a6116;
  border:1px solid #ecdcb4; font-size:11.5px; font-weight:700;
}

/* 内容缺口 / 方向补全 */
.gap-summary { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:10px; margin:14px 0 8px; }
.gap-summary > div { background:#fff; border:1px solid var(--line); border-radius:12px; padding:10px 14px; }
.gap-summary b { display:block; font-size:22px; color:var(--ink); line-height:1.25; }
.gap-summary span { font-size:11px; color:var(--muted); }
.gap-row-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px; }
.gap-row-note { margin-left:auto; font-size:11px; color:var(--muted); }
.gap-covered-label { font-size:11px; font-weight:700; color:var(--muted); margin-right:2px; }
.expand-title { font-size:21px; font-weight:900; color:var(--ink); line-height:1.45; margin:8px 0 4px; }
@media (max-width: 900px) {
  .gap-summary { grid-template-columns:repeat(2, minmax(0,1fr)); }
  .gap-row-note { margin-left:0; }
}
.gap-card {
  background:#fff; border:1px solid var(--line); border-radius:14px; padding:16px 18px;
  margin-bottom:10px; box-shadow:0 6px 18px rgba(16,42,67,.04);
}
.gap-head { display:flex; align-items:center; gap:9px; flex-wrap:wrap; margin-bottom:6px; }
.gap-name { font-size:15px; font-weight:800; color:var(--ink); }
.gap-stage { margin-left:auto; font-size:11px; color:var(--muted); }
.gap-priority { font-size:11px; font-weight:800; padding:2px 8px; border-radius:999px; }
.gap-priority.high { background:var(--danger-bg); color:var(--danger); }
.gap-priority.mid { background:var(--warn-bg); color:var(--warn); }
.gap-priority.low { background:#eef6f4; color:var(--brand-2); }
.gap-priority.ready { background:var(--ok-bg); color:var(--ok); }
.gap-why { font-size:12.5px; color:var(--muted); line-height:1.7; margin:0 0 8px; }
.gap-angle { font-size:12.5px; color:var(--ink); line-height:1.7; margin-bottom:7px; }
.gap-template {
  background:#fbfcfe; border:1px dashed #cfe0ec; border-radius:10px;
  padding:9px 11px; font-size:12.5px; color:#334e68; line-height:1.7;
}
.gap-source { margin-top:8px; padding:6px 9px; border-radius:8px; font-size:12px; line-height:1.6; }
.gap-source.ready { background:var(--ok-bg); color:var(--ok); }
.gap-source.missing { background:#fdf6e3; color:#8a6116; }
.gap-outline {
  background: linear-gradient(135deg, #0b3d5c, #0f4d63);
  color:#eaf6ff; border-radius:16px; padding:18px 22px; margin-top:6px;
}
.gap-outline .section-kicker { color:#f6d58b; }
.gap-outline p { margin:4px 0; font-size:13px; line-height:1.8; color:#eaf6ff; }
.gap-outline b { color:#fff; }

/* 时间线 */
.timeline { border-left:2px solid #cfe0ec; margin-left:6px; padding-left:18px; }
.timeline-item { position:relative; margin-bottom:16px; }
.timeline-item:before {
  content:""; position:absolute; left:-25px; top:6px; width:10px; height:10px; border-radius:50%;
  background:#0f766e; box-shadow:0 0 0 4px #e3f3ee;
}
.timeline-stage { font-size:11px; font-weight:800; letter-spacing:.12em; color:#0f766e; }
.timeline-title { font-size:14px; font-weight:800; color:var(--ink); margin:2px 0; }
.timeline-summary { font-size:12.5px; color:var(--muted); line-height:1.7; }

/* 页签 / 按钮 / 输入 */
/* 页签：胶囊式切换，当前项高对比填充（兼容新旧 Streamlit 结构） */
.stTabs [data-baseweb="tab-list"],
.stTabs [role="tablist"] {
  gap: 6px;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 6px;
  width: fit-content;
  max-width: 100%;
  box-shadow: 0 8px 22px rgba(16,42,67,.06);
  margin-bottom: 10px;
  overflow-x: auto;
}
.stTabs [data-baseweb="tab"],
.stTabs [data-testid="stTab"] {
  height: auto;
  min-height: 42px;
  padding: 9px 18px !important;
  border-radius: 10px !important;
  color: #486581 !important;
  font-weight: 700;
  border: 1px solid transparent;
  background: transparent;
  transition: background .15s, color .15s, box-shadow .15s;
}
.stTabs [data-testid="stTab"] p {
  margin: 0 !important;
  color: inherit !important;
  font-weight: 700 !important;
}
.stTabs [data-baseweb="tab"]:hover,
.stTabs [data-testid="stTab"]:hover {
  background: #eef4f8 !important;
  color: var(--brand) !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"],
.stTabs [data-testid="stTab"][aria-selected="true"] {
  background: linear-gradient(135deg, #0b3d5c, #0f766e) !important;
  color: #ffffff !important;
  border-color: transparent !important;
  box-shadow: 0 8px 18px rgba(11,61,92,.20);
}
.stTabs [data-testid="stTab"][aria-selected="true"] p { color: #ffffff !important; }
.stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"],
.stTabs .react-aria-SelectionIndicator { display: none !important; }
.stTabs [data-baseweb="tab-panel"] { padding-top: 6px; }
[data-testid="stButtonGroup"] { margin: 2px 0 10px; }
[data-testid="stButtonGroup"] button[data-variant="segmented_control"] {
  background: #ffffff; border: 1px solid var(--line); border-radius: 10px;
  color: var(--ink); padding: 6px 11px; box-shadow: none;
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"] p {
  font-size: 12.5px; font-weight: 800; color: var(--ink);
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"]:hover {
  border-color: #9fd8d0; background: #f2fbf8;
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] {
  background: linear-gradient(135deg, #0b3d5c, #0f766e); border-color: transparent;
  box-shadow: 0 6px 14px rgba(11,61,92,.20);
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] p {
  color: #ffffff;
}
.stButton > button { border-radius: 10px; border:1px solid var(--line); font-weight: 700; }
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #0b3d5c, #0f766e); border: 0; color:#fff;
  padding: .55rem 1.1rem;
}
.stButton > button[kind="primary"]:hover { filter: brightness(1.06); }
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] { border-radius: 10px; }
div[data-testid="stMetric"] {
  background:#fff; border:1px solid var(--line); border-radius:14px; padding:12px 14px;
}
.quote {
  border-left: 4px solid var(--gold); background:#fdf8ee; padding:16px 20px; border-radius:0 12px 12px 0;
  color:#5b4a1f; font-size:14px; line-height:1.9;
}
.footer-note { color:var(--muted); font-size:11px; text-align:center; margin-top: 26px; }

@media (max-width: 900px) {
  .hero { padding: 26px 22px 22px; }
  .hero h1 { font-size: 26px; }
  .stat-grid { grid-template-columns: repeat(2, minmax(0,1fr)); }
}
</style>
"""

st.markdown(CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def block(markup: str) -> None:
    st.markdown(textwrap.dedent(markup).strip(), unsafe_allow_html=True)


def level_pill(result: dict) -> str:
    meta = engine.LEVEL_META[result["level"]]
    return f'<span class="pill" style="color:{meta["color"]};background:{meta["bg"]}">{meta["label"]} · 合规分 {result["score"]}</span>'


def stat(label: str, value: str, hint: str = "") -> str:
    return f'<div class="stat"><div class="label">{html.escape(label)}</div><div class="value">{html.escape(str(value))}</div><div class="hint">{html.escape(hint)}</div></div>'


def suggest_gap_fill(item: dict, source: str) -> str:
    """从产品资料里找一条包含证据关键词的短句，作为补全输入框的默认值。"""
    if not item.get("available"):
        return ""
    for clause in re.split(r"[，,；;。！？\n]", source or ""):
        clause = clause.strip()
        if clause and any(word in clause for word in item.get("evidence", [])):
            return clause
    return ""


def sync_gap_from_sidebar() -> None:
    """按钮回调：重新读取侧边栏资料。"""
    st.session_state["gap_source"] = st.session_state["features"]
    st.session_state["gap_sync_flash"] = "已读取侧边栏产品资料，建议重新扫描内容缺口。"


def sync_audit_to_sidebar() -> None:
    """按钮回调：把合规预审文案写回侧边栏。"""
    text = str(st.session_state.get("audit_text", "")).strip()
    if not text:
        st.session_state["audit_sync_flash"] = "待审核文案为空，未同步。"
        return
    st.session_state["features"] = text
    st.session_state["audit_sync_flash"] = "已把合规预审文案同步到侧边栏。"


def sync_audit_from_sidebar() -> None:
    """按钮回调：用侧边栏资料替换待审核文案。"""
    st.session_state["audit_text"] = st.session_state["features"]
    st.session_state["audit_result"] = None
    st.session_state["audit_sync_flash"] = "已读取侧边栏产品资料，重新预审即可。"


def parse_ai_copies(raw: str, count: int = 3, platform: str | None = None) -> list[str]:
    """兼容旧接口；实际解析在 prompting.parse_ai_response 中。"""
    return prompting.parse_ai_copies(raw, count=count, platform=platform)


def ai_generate(product: str, features: str, platform: str, count: int = 3) -> list[str]:
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    messages = prompting.build_messages(product, features, platform, count)
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.7,
        max_tokens=900,
        timeout=45,
    )
    raw = (response.choices[0].message.content or "").strip()
    parsed = prompting.parse_ai_response(raw, count=count, platform=platform)
    copies = parsed["copies"]
    if not copies:
        raise RuntimeError("AI 返回为空或格式无法解析")
    return [copy + ("" if "AI生成" in copy else "（AI生成）") for copy in copies]


def ai_plan_caller(messages: list[dict]) -> str:
    """营销方案与智能生成共用同一个模型与密钥；只返回模型原文。"""
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.6,
        max_tokens=3000,
        timeout=90,
    )
    return (response.choices[0].message.content or "").strip()


def ai_generate_plan(messages: list[dict]) -> str:
    """营销方案专用：把 messages 交给同一文案模型，返回原文。"""
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.5,
        max_tokens=2200,
        timeout=90,
    )
    return (response.choices[0].message.content or "").strip()


def _ai_error_message(exc: Exception) -> str:
    if type(exc).__name__ == "AuthenticationError" or getattr(exc, "status_code", None) == 401:
        return "API Key 无效或已失效（401），请更新 SILICONFLOW_API_KEY 后重启/Reboot"
    return f"调用失败：{type(exc).__name__}"


def _image_error_message(exc: Exception) -> str:
    if isinstance(exc, image_provider.ImageProviderError):
        return str(exc)
    code = getattr(exc, "code", None)
    if code == 401:
        return "图像服务密钥无效或已失效（401），请更新 IMAGE_API_KEY 后重启/Reboot"
    if code == 429:
        return "图像服务额度不足或请求过快（429），请稍后再试"
    if code:
        return f"图片服务返回 HTTP {code}"
    if isinstance(exc, urlerror.URLError):
        return "图片服务连接失败，请检查网络"
    return f"{type(exc).__name__}"


def ai_generate_image(
    product: str,
    facts: str,
    platform: str,
    extra_prompt: str = "",
    model: str = "",
) -> dict:
    """通过独立图像服务生成无文字背景图。

    供应商、密钥、模型、尺寸全部来自 IMAGE_* 配置，与文案模型无关。
    只生成画面，不生成图上文字 / Logo / 认证标识；文案由 poster.py 排版。
    """
    prompt = image_provider.build_prompt(product, facts, extra_prompt)
    return image_provider.generate(
        prompt,
        provider=IMAGE_PROVIDER,
        api_key=IMAGE_KEY,
        base_url=IMAGE_BASE_URL,
        model=model or IMAGE_MODEL,
        ratio=poster.RATIOS.get(platform, "3:4"),
        size_override=IMAGE_SIZE,
    )


@st.cache_data(show_spinner=False, max_entries=48)
def _poster_cached(
    product: str,
    copy: str,
    platform: str,
    facts: tuple[str, ...],
    template: str,
    price: str,
    brand: str,
    background: bytes | None = None,
) -> dict:
    """广告图排版结果缓存：同参数复用，避免重复渲染。"""
    return poster.build_poster(
        product, copy, platform, facts=list(facts), template=template,
        price=price, brand=brand, background=background,
    )


def build_generation(product: str, features: str, platform: str, use_ai: bool) -> dict:
    # 全部渠道：每个渠道各生成 1 条，共 4 条
    if platform == "all":
        channels = list(engine.PLATFORMS.keys())
        items = []
        warnings = []
        ai_success = 0
        for channel in channels:
            channel_copies: list[str] = []
            if use_ai and API_KEY:
                try:
                    channel_copies = ai_generate(product, features, channel, count=1)
                    if channel_copies:
                        ai_success += 1
                except Exception as exc:  # 单个渠道失败不影响其他渠道
                    warnings.append(
                        f"{engine.PLATFORMS[channel]['name']} AI 生成失败，已回退本地：{_ai_error_message(exc)}"
                    )
            if not channel_copies:
                channel_copies = engine.generate_local(product, features, channel, count=1)
            text = channel_copies[0]
            items.append({"text": text, "audit": engine.audit(text), "platform": channel})
        mode = "AI 增强" if ai_success == len(channels) else ("混合模式" if ai_success else "本地规则引擎")
        return {
            "product": product,
            "features": features,
            "platform": "all",
            "mode": mode,
            "items": items,
            "warning": "；".join(warnings),
        }

    mode = "AI 增强"
    warning = ""
    copies: list[str] = []
    if use_ai and API_KEY:
        try:
            copies = ai_generate(product, features, platform)
        except Exception as exc:  # 网络/额度/模型异常时回退本地
            warning = f"AI 生成失败，已回退本地规则引擎：{_ai_error_message(exc)}"
    if not copies:
        mode = "本地规则引擎"
        copies = engine.generate_local(product, features, platform)
    if len(copies) < 3:
        copies = (copies + engine.generate_local(product, features, platform))[:3]

    items = []
    for text in copies[:3]:
        items.append({"text": text, "audit": engine.audit(text), "platform": platform})
    return {"product": product, "features": features, "platform": platform, "mode": mode, "items": items, "warning": warning}


def render_copy_card(index: int, item: dict, platform: str) -> None:
    result = item["audit"]
    item_platform = item.get("platform", platform)
    block(
        f"""
        <div class="copy-card">
          <div class="copy-top">
            <span class="copy-index">0{index}</span>
            {level_pill(result)}
            <span class="copy-meta">{len(item["text"])} 字 · {engine.PLATFORMS[item_platform]["name"]}</span>
          </div>
          <div class="copy-text">{html.escape(item["text"]).replace(chr(10), "<br>")}</div>
        </div>
        """
    )
    if result["violations"]:
        with st.expander(f"查看 {len(result['violations'])} 条风险提示"):
            for violation in result["violations"]:
                st.markdown(
                    f"- **{violation['word']}**（{engine.SEVERITY_LABEL[violation['severity']]}，"
                    f"{violation['category']}）：{violation['suggest']}"
                )
    if st.button("以此条出广告图", key=f"to_poster_{index}", use_container_width=True):
        st.session_state["poster_text"] = item["text"]
        st.session_state["poster_facts"] = "\n".join(
            [seg for seg in re.split(r"[，,。；;\n]+", st.session_state["features"]) if seg.strip()][:3]
        )
        st.session_state["poster_result"] = None
        st.session_state["poster_batch"] = None
        st.session_state["nav_target"] = NAV_POSTER
        st.rerun()


def render_risk_result(result: dict) -> None:
    block(
        f"""
        <div class="stat-grid">
          {stat("合规分", f"{result['score']}/100", "越高越合规")}
          {stat("风险等级", result["level_label"], f"风险分 {result['risk_score']}")}
          {stat("命中词", result["total"], f"{len(result['violations'])} 类")}
          {stat("高危 / 中危", f"{result['counts']['high']} / {result['counts']['mid']}", f"低危 {result['counts']['low']}")}
        </div>
        """
    )
    block(f'<div class="section-kicker">原文标注</div><div class="annotated">{result["annotated"].replace(chr(10), "<br>")}</div>')
    if result["violations"]:
        st.markdown("##### 逐条修改建议")
        for violation in result["violations"]:
            color = engine.LEVEL_META[{"high": "high", "mid": "mid", "low": "low"}[violation["severity"]]]["color"]
            block(
                f"""
                <div class="risk-item">
                  <span class="tag" style="color:{color};background:{engine.LEVEL_META[violation['severity']]['bg']}">
                    {engine.SEVERITY_LABEL[violation['severity']]}
                  </span>
                  <div class="body">
                    <strong>{html.escape(violation['word'])}</strong>
                    <small>· {html.escape(violation['category'])} · 出现 {violation['count']} 次</small><br>
                    {html.escape(violation['suggest'])}
                  </div>
                </div>
                """
            )
    else:
        st.success("未检测到明显违规词，可以继续优化表达。")


# ---------------------------------------------------------------------------
# 侧边栏
# ---------------------------------------------------------------------------

for key, value in {
    "product": "烟台红富士苹果",
    "features": "脆甜多汁，产地直发，果园现摘现发，果径 80mm 以上，坏果包赔。",
    "platform": "xiaohongshu",
    "gen": None,
    "poster_text": "",
    "poster_facts": "",
    "poster_price": "",
    "poster_result": None,
    "poster_batch": None,
    "audit_result": None,
    "gap_result": None,
    "plan_result": None,
}.items():
    st.session_state.setdefault(key, value)

with st.sidebar:
    block(
        """
        <div class="side-brand">
          <div class="side-mark">鲁</div>
          <div>
            <div class="side-title">好品山东</div>
            <div class="side-sub">GEO COMPLIANCE STUDIO</div>
          </div>
        </div>
        """
    )
    st.markdown('<div class="side-label">产品信息</div>', unsafe_allow_html=True)
    product = st.text_input("产品名称", key="product")
    features = st.text_area("产品特点", key="features", height=120)
    platform = st.selectbox(
        "传播渠道",
        GEN_PLATFORM_KEYS,
        format_func=lambda key: PLATFORM_LABELS[key],
        key="platform",
    )

    st.markdown('<div class="side-label">生成模式</div>', unsafe_allow_html=True)
    mode_options = ["本地规则引擎（0 API）", "AI 增强（DeepSeek-V3.2）"]
    mode = st.radio("生成模式", mode_options, index=0, label_visibility="collapsed")
    if mode.startswith("AI"):
        if API_KEY:
            st.success("已检测到 API Key，生成时会校验调用是否成功。", icon="✅")
        else:
            st.info("未配置 SILICONFLOW_API_KEY，将自动使用本地引擎。", icon="ℹ️")

    generate = st.button("生成并检查", type="primary", use_container_width=True)

    st.markdown('<div class="side-label">引擎状态</div>', unsafe_allow_html=True)
    if API_KEY:
        block('<div class="engine-chip"><span class="dot"></span><div><b>AI 增强可用</b><br>默认仍走本地规则引擎</div></div>')
    else:
        block('<div class="engine-chip"><span class="dot off"></span><div><b>本地模式</b><br>词库 / 模板 / 评分全部离线</div></div>')

    st.markdown('<div class="side-label">图像服务</div>', unsafe_allow_html=True)
    if IMAGE_KEY_READY:
        block(
            f'<div class="engine-chip"><span class="dot"></span><div><b>{html.escape(image_provider.provider_label(IMAGE_PROVIDER))}</b>'
            f'<br>{html.escape(image_provider.effective_model(IMAGE_PROVIDER, IMAGE_MODEL)) or "未指定模型"}</div></div>'
        )
    else:
        block('<div class="engine-chip"><span class="dot off"></span><div><b>未配置图像密钥</b><br>仅本地海报排版</div></div>')

    st.markdown("---")
    st.caption("合规词库 9 类 · 本地生成 · 内容缺口 · 传播评分")
    st.caption("运行时 0 API 也可完整使用")

if generate:
    use_ai = mode.startswith("AI")
    with st.spinner("正在生成并做合规检查..."):
        st.session_state["gen"] = build_generation(product, features, platform, use_ai=use_ai and bool(API_KEY))
    new_copy = st.session_state["gen"]["items"][0]["text"]
    st.session_state["audit_text"] = new_copy
    st.session_state["gap_text"] = new_copy
    st.session_state["gap_source"] = st.session_state["features"]
    st.session_state["predict_text"] = new_copy
    st.session_state["audit_result"] = None
    st.session_state["gap_result"] = None
    st.session_state["gap_review"] = None
    st.session_state["gap_merged"] = None
    st.session_state["gap_flash"] = None
    st.session_state["gap_reviewed_text"] = ""
    for gap_key in [key for key in st.session_state.keys() if key.startswith("gap_fill_")]:
        del st.session_state[gap_key]
    st.session_state["predict_result"] = None
    st.session_state["gen_fixed"] = None
    st.session_state["expand_source"] = st.session_state["features"]
    st.session_state["expand_platform"] = platform if platform in PLATFORM_KEYS else "xiaohongshu"
    st.session_state["expand_category"] = content_gaps.detect_category(st.session_state["product"])
    st.session_state["expand_last_product"] = st.session_state["product"]
    st.session_state["expand_result"] = None
    st.session_state["expand_body"] = ""
    st.session_state["expand_seed"] = 0
    st.session_state["expand_flash"] = None

# 演示模式：?demo=1 自动生成，方便截图和演示
if st.query_params.get("demo") == "1" and st.session_state.get("gen") is None:
    st.session_state["gen"] = build_generation(
        st.session_state["product"], st.session_state["features"], st.session_state["platform"], use_ai=False
    )

# 方向补全 → 合规预审：先把待审文案写入状态，再进入页签
if "audit_pending" in st.session_state:
    pending_text = st.session_state.pop("audit_pending")
    st.session_state["audit_text"] = pending_text
    st.session_state["audit_result"] = engine.audit(pending_text)


# ---------------------------------------------------------------------------
# 首屏
# ---------------------------------------------------------------------------

block(
    """
    <div class="hero">
      <div class="hero-kicker">GOOD PRODUCTS · SHANDONG</div>
      <h1>好品山东 <span>·</span> GEO合规智能传播工作台</h1>
      <p>输入产品信息 → 生成营销文案 → 自动合规检查 → 方向补全 → 传播预判</p>
      <div class="hero-badges">
        <span class="hero-badge">🛡️ 9 类合规词库</span>
        <span class="hero-badge">🧩 本地规则生成</span>
        <span class="hero-badge">🧭 内容缺口扫描</span>
        <span class="hero-badge">📈 七维传播评分</span>
        <span class="hero-badge">⚡ 0 API 可离线</span>
      </div>
    </div>
    """
)

NAV_OPTIONS = ["✍️ 智能生成", "📝 素材扩写", "🧭 方向补全", "🛡️ 合规预审", "📈 传播预判", "🎯 营销方案", "🖼️ 广告图生成", "📦 作品说明"]
NAV_GEN, NAV_EXPAND, NAV_GAP, NAV_AUDIT, NAV_PREDICT, NAV_PLAN, NAV_POSTER, NAV_ABOUT = NAV_OPTIONS
if "nav_target" in st.session_state:
    st.session_state["nav_control"] = st.session_state.pop("nav_target")
nav = st.segmented_control(
    "功能导航",
    NAV_OPTIONS,
    default=None if "nav_control" in st.session_state else NAV_GEN,
    key="nav_control",
    label_visibility="collapsed",
    selection_mode="single",
)
if not nav:
    nav = NAV_GEN

# ---------------------------------------------------------------------------
# 1. 智能生成
# ---------------------------------------------------------------------------

if nav == NAV_GEN:
    gen = st.session_state.get("gen")
    if not gen:
        block(
            """
            <div class="section-kicker">START HERE</div>
            <div class="section-title">从一条真实的产品信息开始</div>
            <div class="section-desc">在左侧填写产品名称、特点与传播渠道，点击「生成并检查」。默认走本地规则引擎，不联网也能用。</div>
            """
        )
        col1, col2, col3 = st.columns(3)
        with col1:
            block('<div class="card"><h3>1 · 生成</h3><p>按渠道生成 3 条短文案，突出产地、口感、售后等可举证信息。</p></div>')
        with col2:
            block('<div class="card"><h3>2 · 检查</h3><p>逐条扫描极限词、医疗功效、收益承诺、功效宣称等 9 类风险，给出修改建议。</p></div>')
        with col3:
            block('<div class="card"><h3>3 · 预判</h3><p>从标题、情感、话题、实用价值等七个维度看传播潜力，并给出补强建议。</p></div>')
    else:
        if gen.get("warning"):
            st.warning(gen["warning"])
        platform_label = "全渠道" if gen["platform"] == "all" else engine.PLATFORMS[gen["platform"]]["name"]
        block(
            f"""
            <div class="section-kicker">GENERATED COPY</div>
            <div class="section-title">{html.escape(gen['product'])} · {platform_label}文案</div>
            <div class="section-desc">生成模式：{html.escape(gen['mode'])} · 共 {len(gen['items'])} 条 · 每条 ≤80 字</div>
            """
        )
        for index, item in enumerate(gen["items"], 1):
            render_copy_card(index, item, gen["platform"])
        with st.expander(f"复制纯文本（{len(gen['items'])} 条）"):
            for item in gen["items"]:
                st.code(item["text"], language=None)

        total_risks = sum(len(item["audit"]["violations"]) for item in gen["items"])
        average = round(sum(item["audit"]["score"] for item in gen["items"]) / len(gen["items"]))
        block(
            f"""
            <div class="stat-grid">
              {stat("平均合规分", f"{average}/100", "满分 100")}
              {stat("文案条数", len(gen["items"]), "可下载")}
              {stat("待处理风险", total_risks, "点击展开查看")}
              {stat("生成模式", gen["mode"], "本地优先")}
            </div>
            """
        )

        action1, action2, action3 = st.columns([1.1, 1, 1.2])
        with action1:
            if st.button("一键合规优化", key="fix_generated", use_container_width=True):
                fixed = []
                changes = []
                for item in gen["items"]:
                    clean, replaced = engine.sanitize(item["text"])
                    fixed.append({"text": clean, "audit": engine.audit(clean), "platform": item.get("platform", gen["platform"])})
                    changes.extend(replaced)
                st.session_state["gen_fixed"] = {"items": fixed, "changes": changes}
        with action2:
            all_text = "\n\n".join(item["text"] for item in gen["items"])
            st.download_button(
                "下载全部文案" if gen["platform"] == "all" else "下载三条文案",
                data=all_text,
                file_name="好品山东_生成文案.txt",
                mime="text/plain",
                use_container_width=True,
            )
        with action3:
            st.caption("建议：先处理风险提示，再到「传播预判」看看潜力。")

        fixed = st.session_state.get("gen_fixed")
        if fixed:
            st.markdown("##### ✅ 合规优化版")
            for index, item in enumerate(fixed["items"], 1):
                render_copy_card(index, item, gen["platform"])
            with st.expander("复制优化版纯文本"):
                for item in fixed["items"]:
                    st.code(item["text"], language=None)
            if fixed["changes"]:
                with st.expander(f"查看替换明细（{len(fixed['changes'])} 处）"):
                    for old, new in fixed["changes"]:
                        st.markdown(f"- `{old}` → `{new}`")
            else:
                st.info("未发现需要替换的风险词。")

# ---------------------------------------------------------------------------
# 2. 合规预审
# ---------------------------------------------------------------------------

if nav == NAV_AUDIT:
    block(
        """
        <div class="section-kicker">COMPLIANCE AUDIT</div>
        <div class="section-title">发布前，先把风险摊开看</div>
        <div class="section-desc">支持粘贴任意文案；命中词会在原文里标红，并给出逐条修改建议。</div>
        """
    )
    default_audit = ""
    if st.session_state.get("gen"):
        default_audit = "\n".join(item["text"] for item in st.session_state["gen"]["items"])
    st.session_state.setdefault("audit_text", default_audit)
    sync_flash = st.session_state.pop("audit_sync_flash", "")
    if sync_flash:
        st.success(sync_flash)
    sync_col1, sync_col2 = st.columns(2)
    with sync_col1:
        st.button("使用侧边栏资料", key="audit_from_sidebar", use_container_width=True, on_click=sync_audit_from_sidebar)
    with sync_col2:
        st.button("同步到侧边栏", key="audit_to_sidebar", use_container_width=True, on_click=sync_audit_to_sidebar)
    if st.button("填入风险示例", key="load_audit_demo"):
        demo_text = "国家级认证的最佳苹果，100%纯天然，根治便秘，投资回报率高达500%，加微信享内部价。"
        st.session_state["audit_text"] = demo_text
        st.session_state["audit_result"] = engine.audit(demo_text)
    audit_text = st.text_area(
        "待审核文案",
        height=150,
        key="audit_text",
        placeholder="粘贴需要审核的文案...",
    )
    audit_col, predict_col = st.columns(2)
    with audit_col:
        if st.button("开始预审", type="primary", key="run_audit", use_container_width=True):
            if not audit_text.strip():
                st.warning("请先输入文案。")
            else:
                st.session_state["audit_result"] = engine.audit(audit_text)
    with predict_col:
        if st.button("送到传播预判", key="audit_to_predict", use_container_width=True):
            if not audit_text.strip():
                st.warning("请先输入文案。")
            else:
                st.session_state["audit_result"] = engine.audit(audit_text)
                st.session_state["predict_text"] = audit_text
                st.session_state["predict_result"] = None
                current_platform = st.session_state.get("platform", "xiaohongshu")
                st.session_state["predict_platform"] = current_platform if current_platform in PLATFORM_KEYS else "xiaohongshu"
                st.session_state["predict_flash"] = "已把合规文案带入传播预判。"
                st.session_state["nav_target"] = NAV_PREDICT
                st.rerun()
    if st.session_state.get("audit_result"):
        render_risk_result(st.session_state["audit_result"])

# ---------------------------------------------------------------------------
# 3. 素材扩写
# ---------------------------------------------------------------------------

if nav == NAV_EXPAND:
    block(
        """
        <div class="section-kicker">MATERIAL EXPANSION</div>
        <div class="section-title">把三句话，扩成一篇能发的文案</div>
        <div class="section-desc">基于原始简短素材补结构、补场景、补细节；只复述素材里的事实，缺的信息会变成补全建议。</div>
        """
    )

    flash = st.session_state.pop("expand_flash", "")
    if flash:
        st.success(flash)

    default_expand_platform = st.session_state.get("platform", "xiaohongshu")
    if default_expand_platform not in PLATFORM_KEYS:
        default_expand_platform = "xiaohongshu"
    if st.session_state.get("expand_platform") not in PLATFORM_KEYS:
        st.session_state["expand_platform"] = default_expand_platform
    st.session_state.setdefault("expand_style", expander.STYLES[0])
    st.session_state.setdefault("expand_length", "标准")
    st.session_state.setdefault("expand_seed", 0)
    st.session_state.setdefault("expand_source", st.session_state["features"])
    detected_category = content_gaps.detect_category(product)
    if detected_category == "通用":
        detected_category = content_gaps.detect_category(f"{product} {st.session_state['features']}")
    if detected_category not in expander.CATEGORIES:
        detected_category = "通用"
    if st.session_state.get("expand_last_product") != product:
        st.session_state["expand_category"] = detected_category
        st.session_state["expand_last_product"] = product
        st.session_state["expand_result"] = None
        st.session_state["expand_body"] = ""
    if st.session_state.get("expand_category") not in expander.CATEGORIES:
        st.session_state["expand_category"] = detected_category

    input_col, setting_col = st.columns([1.3, 1], gap="large")
    with input_col:
        expand_source = st.text_area(
            "原始简短素材",
            height=170,
            key="expand_source",
            placeholder="例如：烟台苹果，脆甜多汁，现摘现发，果径80mm以上，坏果包赔。",
        )
        st.caption("几句话、几个卖点即可。扩写会保留这些事实，不会自动编造检测、价格或产地。")
    with setting_col:
        expand_category = st.selectbox(
            "产品种类（先确认）",
            expander.CATEGORIES,
            key="expand_category",
        )
        st.caption("先选品类，扩写会按该品类的场景、句式和用法生成。")
        expand_platform = st.selectbox(
            "目标渠道",
            PLATFORM_KEYS,
            format_func=lambda key: PLATFORM_LABELS[key],
            key="expand_platform",
        )
        expand_style = st.selectbox("表达风格", expander.STYLES, key="expand_style")
        expand_length = st.selectbox("篇幅", list(expander.LENGTHS.keys()), key="expand_length")
        button_col, reroll_col = st.columns(2)
        with button_col:
            run_expand = st.button("扩写成完整文案", type="primary", key="run_expand", use_container_width=True)
        with reroll_col:
            reroll = st.button("换一版", key="reroll_expand", use_container_width=True)

    def _run_expand() -> bool:
        if not expand_source.strip():
            st.warning("请先输入几句原始素材。")
            return False
        result = expander.expand(
            product,
            expand_source,
            expand_platform,
            expand_style,
            expand_length,
            seed=st.session_state.get("expand_seed", 0),
            category=expand_category,
        )
        st.session_state["expand_result"] = result
        st.session_state["expand_body"] = result["body"]
        return True

    if run_expand:
        _run_expand()
    if reroll:
        st.session_state["expand_seed"] = st.session_state.get("expand_seed", 0) + 1
        _run_expand()

    result = st.session_state.get("expand_result")
    if result:
        block(
            f"""
            <div class="stat-grid">
              {stat("文案字数", result["char_count"], f"目标约 {result.get('target', 0)} 字")}
              {stat("饱满度", f"{result['fullness']}%", result["fullness_level"])}
              {stat("采用素材", len(result["used"]), "个方向")}
              {stat("待补事实", len(result["missing"]), "个方向")}
            </div>
            """
        )
        st.progress(result["fullness"] / 100, text=f"{result['fullness_level']} · {result['category']} · {result['style']} · {PLATFORM_LABELS[result['channel']]}")
        if result.get("title"):
            block(f'<div class="expand-title">{html.escape(result["title"])}</div>')

        st.session_state.setdefault("expand_body", result["body"])
        body_text = st.text_area(
            "扩写后的正文（可继续编辑）",
            height=420,
            key="expand_body",
        )
        full_text = (result["title"] + "\n\n" if result.get("title") else "") + body_text

        action_col, audit_col = st.columns([1, 1])
        with action_col:
            st.download_button(
                "下载扩写文案",
                data=full_text,
                file_name="好品山东_扩写文案.txt",
                mime="text/plain",
                use_container_width=True,
            )
        with audit_col:
            if st.button("送去方向补全", type="primary", key="expand_to_gap", use_container_width=True):
                if not body_text.strip():
                    st.warning("文案为空，无法进行方向分析。")
                else:
                    st.session_state["gap_text"] = full_text
                    st.session_state["gap_source"] = expand_source
                    st.session_state["gap_category"] = result["category"] if result["category"] in content_gaps.CATEGORY_LABELS else "自动识别"
                    st.session_state["gap_result"] = None
                    st.session_state["gap_review"] = None
                    st.session_state["gap_merged"] = None
                    st.session_state["gap_reviewed_text"] = ""
                    for gap_key in [key for key in st.session_state.keys() if key.startswith("gap_fill_")]:
                        del st.session_state[gap_key]
                    st.session_state["audit_text"] = full_text
                    st.session_state["audit_result"] = None
                    st.session_state["gap_import_flash"] = "已把扩写文案带入方向分析；确认产品资料后点「扫描内容缺口」。"
                    st.session_state["nav_target"] = NAV_GAP
                    st.rerun()

        with st.expander("这篇用了哪些素材 / 还可以补什么"):
            if result["used"]:
                block(
                    '<div class="keyword-row">'
                    + "".join(f'<span class="keyword-chip">{html.escape(name)}</span>' for name in result["used"])
                    + "</div>"
                )
            else:
                st.caption("素材信息较少，建议先补一两个具体事实。")
            if result["suggestions"]:
                st.markdown("**补上会更饱满：**")
                for suggestion in result["suggestions"]:
                    st.markdown(f"- {suggestion}")
            st.caption("本地扩写只复述素材中的事实；价格、检测、认证等具体信息请以商品页和包装为准。")


# ---------------------------------------------------------------------------
# 4. 方向补全
# ---------------------------------------------------------------------------

if nav == NAV_GAP:
    block(
        """
        <div class="section-kicker">CONTENT GAP RADAR</div>
        <div class="section-title">先补全，再送审</div>
        <div class="section-desc">左边补缺口，右边出文案；补完直接送合规审查。</div>
        """
    )

    review = st.session_state.get("gap_review")
    sync_flash = st.session_state.pop("gap_sync_flash", "")
    if sync_flash:
        st.success(sync_flash)
    import_flash = st.session_state.pop("gap_import_flash", "")
    if import_flash:
        st.success(import_flash)
    if review:
        flash = st.session_state.pop("gap_flash", "")
        if flash:
            st.success(flash)
        block('<div class="section-kicker">补全文案审查</div>')
        block(
            f"""
            <div class="stat-grid">
              {stat("合规分", f"{review['score']}/100", "补全文案")}
              {stat("风险等级", review["level_label"], f"风险分 {review['risk_score']}")}
              {stat("命中词", review["total"], f"{len(review['violations'])} 类")}
              {stat("可继续", "是" if review["level"] in ("safe", "low") else "先修改", "发布前复核")}
            </div>
            """
        )
        if review["violations"]:
            for violation in review["violations"][:3]:
                st.markdown(
                    f"- **{violation['word']}**（{engine.SEVERITY_LABEL[violation['severity']]}）：{violation['suggest']}"
                )
            st.caption("完整标注与逐条建议已同步到「合规预审」页签。")
        else:
            st.success("未检测到明显违规词，可进入发布前人工复核。")
        if st.session_state.get("gap_merged") and st.session_state.get("gap_review") and \
                st.session_state.get("gap_reviewed_text") != st.session_state.get("gap_merged"):
            st.warning("补全文案在审查后有修改，请重新审查。")
        st.divider()

    st.session_state.setdefault("gap_source", st.session_state["features"])
    source_col, copy_col = st.columns(2)
    with source_col:
        gap_source = st.text_area(
            "产品资料 / 可补充数据",
            height=100,
            key="gap_source",
            placeholder="产地、品种、采摘、检测、售后...",
        )
    with copy_col:
        default_gap = st.session_state["features"]
        if st.session_state.get("gen"):
            default_gap = st.session_state["gen"]["items"][0]["text"]
        st.session_state.setdefault("gap_text", default_gap)
        gap_text = st.text_area(
            "当前广告文案",
            height=100,
            key="gap_text",
            placeholder="粘贴一条正在使用的广告文案...",
        )

    category_col, scan_col, sync_col = st.columns([1.2, 1, 1], vertical_alignment="bottom")
    with category_col:
        gap_category = st.selectbox(
            "品类",
            content_gaps.CATEGORY_LABELS,
            key="gap_category",
        )
    with scan_col:
        if st.button("扫描内容缺口", type="primary", key="run_gap", use_container_width=True):
            if not gap_text.strip():
                st.warning("请先输入一段广告文案。")
            else:
                for key in list(st.session_state.keys()):
                    if key.startswith("gap_fill_") or key in ("gap_merged", "gap_review", "gap_flash", "gap_reviewed_text"):
                        del st.session_state[key]
                st.session_state["gap_result"] = content_gaps.analyze(
                    product, gap_text, gap_category, source=gap_source
                )
    with sync_col:
        st.button("读取侧边栏", key="sync_gap_from_sidebar", use_container_width=True, on_click=sync_gap_from_sidebar)

    gap = st.session_state.get("gap_result")
    if gap:
        block(
            f"""
            <div class="gap-summary">
              <div><b>{gap['score']}%</b><span>方向覆盖</span></div>
              <div><b>{html.escape(gap['category'])}</b><span>识别品类</span></div>
              <div><b>{gap['covered_count']}/{gap['total']}</b><span>已覆盖</span></div>
              <div><b>{gap['available_count']}</b><span>素材已有</span></div>
            </div>
            """
        )
        st.progress(gap["score"] / 100, text=f"{gap['level']} · {gap['summary']}")
        block(
            '<div class="keyword-row" style="margin-bottom:6px;"><span class="gap-covered-label">已覆盖</span>'
            + ("".join(f'<span class="keyword-chip">{html.escape(item["name"])}</span>' for item in gap["covered"]) or '<span class="text-muted">还没有覆盖任何方向</span>')
            + "</div>"
        )

        left, right = st.columns([1.25, 1], gap="large")
        with left:
            block('<div class="section-kicker">缺口与补全</div>')
            for item in gap["recommended"]:
                priority_class = "high" if item["weight"] >= 1.3 else ("mid" if item["weight"] >= 1.0 else "low")
                badge_class = "ready" if item["available"] else priority_class
                badge_text = "素材已有" if item["available"] else item["priority"]
                note = (
                    "产品资料已有：" + "、".join(item["evidence"])
                    if item["available"]
                    else "产品资料也没有，先补事实"
                )
                with st.container(border=True):
                    block(
                        f"""
                        <div class="gap-row-head">
                          <span class="gap-priority {badge_class}">{badge_text}</span>
                          <span class="gap-name">{html.escape(item["name"])}</span>
                          <span class="gap-row-note">{html.escape(note)}</span>
                        </div>
                        """
                    )
                    fill_key = f"gap_fill_{item['key']}"
                    st.session_state.setdefault(fill_key, suggest_gap_fill(item, gap_source))
                    st.text_input(
                        f"{item['name']}｜补一句",
                        key=fill_key,
                        placeholder=item["template"],
                        help=f"{item['why']} {item['angle']}",
                        label_visibility="collapsed",
                    )

            if len(gap["missing"]) > len(gap["recommended"]):
                with st.expander(f"还有 {len(gap['missing']) - len(gap['recommended'])} 个方向未展开"):
                    st.write("、".join(item["name"] for item in gap["missing"][len(gap["recommended"]):]))

        with right:
            block('<div class="section-kicker">补全文案</div>')
            if st.button("生成补全文案", key="build_gap_copy", use_container_width=True):
                fills = []
                for item in gap["recommended"]:
                    fill = str(st.session_state.get(f"gap_fill_{item['key']}", "")).strip()
                    if not fill:
                        continue
                    fills.append({
                        "key": item["key"],
                        "name": item["name"],
                        "stage": item["stage"],
                        "text": fill,
                    })
                if not fills:
                    st.warning("请至少补充一条内容，再生成补全文案。")
                else:
                    merged = content_gaps.merge_copy(gap_text, fills)
                    st.session_state["gap_merged"] = merged["text"]
                    st.session_state["gap_merge_info"] = (
                        f"已把 {len(merged['inserted'])} 条补全插入对应段落"
                        + (f"，跳过 {len(merged['skipped'])} 条重复内容" if merged["skipped"] else "")
                    )
                    st.session_state["audit_text"] = merged["text"]
                    st.session_state["audit_result"] = engine.audit(merged["text"])

            if st.session_state.get("gap_merge_info"):
                st.caption(st.session_state.pop("gap_merge_info"))

            if st.session_state.get("gap_merged"):
                merged_text = st.text_area(
                    "补全后的广告文案",
                    height=190,
                    key="gap_merged",
                    label_visibility="collapsed",
                )
                st.download_button(
                    "下载补全文案",
                    data=merged_text,
                    file_name="好品山东_补全文案.txt",
                    mime="text/plain",
                    use_container_width=True,
                )
                if st.button("补全并审查", type="primary", key="gap_to_audit", use_container_width=True):
                    if not merged_text.strip():
                        st.warning("补全文案为空，无法审查。")
                    else:
                        st.session_state["audit_pending"] = merged_text
                        st.session_state["audit_sync_flash"] = "已从方向补全进入合规审查。"
                        st.session_state["nav_target"] = NAV_AUDIT
                        st.rerun()
            else:
                st.caption("填写左侧补全句后，点「生成补全文案」。")

            outline_text = (
                f"【{gap['category']}】内容缺口分析\n"
                f"方向覆盖：{gap['score']}%（{gap['covered_count']}/{gap['total']}）\n"
                f"判断：{gap['level']}\n\n"
                "已覆盖：" + "、".join(item["name"] for item in gap["covered"]) + "\n\n"
                "建议补全：\n" + "\n".join(gap["outline"]) + "\n\n"
                "可填空句式：\n" + "\n".join(
                    f"- {item['name']}（{'素材已有：' + '、'.join(item['evidence']) if item['available'] else '先补事实'}）：{item['template']}"
                    for item in gap["recommended"]
                )
            )
            with st.expander("补全提纲 / 下载"):
                for line in gap["outline"]:
                    st.markdown(f"- {line}")
                st.download_button(
                    "下载补全提纲",
                    data=outline_text,
                    file_name="好品山东_内容补全提纲.txt",
                    mime="text/plain",
                )

# ---------------------------------------------------------------------------
# 5. 传播预判
# ---------------------------------------------------------------------------

if nav == NAV_PREDICT:
    block(
        """
        <div class="section-kicker">CONTENT POTENTIAL</div>
        <div class="section-title">发布前，先估一估传播力</div>
        <div class="section-desc">七维定性评分，用于自查，不代表平台实际流量。</div>
        """
    )
    default_predict = st.session_state["features"]
    if st.session_state.get("gen"):
        default_predict = st.session_state["gen"]["items"][0]["text"]
    st.session_state.setdefault("predict_text", default_predict)
    predict_flash = st.session_state.pop("predict_flash", "")
    if predict_flash:
        st.success(predict_flash)
    predict_text = st.text_area(
        "待评估文案",
        height=150,
        key="predict_text",
    )
    predict_platform = st.selectbox(
        "投放渠道",
        PLATFORM_KEYS,
        format_func=lambda key: PLATFORM_LABELS[key],
        key="predict_platform",
    )
    if st.button("开始预判", type="primary", key="run_predict"):
        st.session_state["predict_result"] = engine.predict(predict_text, predict_platform)

    prediction = st.session_state.get("predict_result")
    if prediction:
        potential = prediction["potential"]
        block(
            f"""
            <div class="card" style="margin-bottom:14px;">
              <div style="display:flex;align-items:flex-end;gap:14px;flex-wrap:wrap;">
                <div style="font-size:52px;font-weight:900;line-height:1;color:{potential['color']}">{prediction['total']}</div>
                <div>
                  <div style="font-size:18px;font-weight:800;color:{potential['color']}">{potential['level']}</div>
                  <div style="color:#627d98;font-size:13px;">{potential['desc']}</div>
                </div>
              </div>
            </div>
            """
        )
        for key, name, _weight, desc in prediction["dims"]:
            score = prediction["scores"][key]
            st.markdown(f"**{name}** · {desc}")
            st.progress(score / 100, text=f"{score} 分")

        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown("##### 归因")
            for item in prediction["attributions"]:
                st.markdown(f"- {item}")
        with col_b:
            st.markdown("##### 优化建议")
            for item in prediction["suggestions"]:
                st.markdown(f"- {item}")

# ---------------------------------------------------------------------------
# 6. 营销方案
# ---------------------------------------------------------------------------

if nav == NAV_PLAN:
    block(
        """
        <div class="section-kicker">MARKETING PLAN</div>
        <div class="section-title">把产品信息变成一份可执行的营销方案</div>
        <div class="section-desc">与智能生成共用同一个 AI 开关：本地模式用规则生成，AI 增强模式由模型撰写，失败自动回退本地；不编造事实。</div>
        """
    )
    st.session_state.setdefault("plan_goal", "品牌曝光")
    st.session_state.setdefault("plan_days", 14)
    plan_col1, plan_col2, plan_col3 = st.columns([1.3, 1, 1])
    with plan_col1:
        plan_goal = st.radio(
            "营销目标",
            list(marketing_plan.GOALS.keys()),
            key="plan_goal",
            horizontal=True,
        )
    with plan_col2:
        plan_days = st.selectbox(
            "方案周期",
            [7, 14, 30],
            format_func=lambda value: f"{value} 天",
            key="plan_days",
        )
    with plan_col3:
        plan_budget = st.number_input(
            "预算（元，可选）",
            min_value=0,
            value=0,
            step=500,
            key="plan_budget",
        )
    current_plan_platform = "全部渠道" if platform == "all" else engine.PLATFORMS[platform]["name"]
    plan_audit = engine.audit(f"{product}\n{features}")
    st.caption(
        f"当前产品：{product} · 渠道：{current_plan_platform} · 素材自检：{plan_audit['score']}/100"
        f"（{plan_audit['level_label']}） · 方案只使用当前资料，不自动补造事实。"
    )
    st.caption(
        f"当前生成模式：{mode} · 营销方案与智能生成共用同一模型、密钥和 AI 开关。"
        f"{'' if API_KEY else ' 未检测到 API Key，AI 模式会回退本地。'}"
    )
    if st.button("生成营销方案", type="primary", key="run_plan", use_container_width=True):
        local_plan = marketing_plan.generate(
            product, features, platform, plan_goal, plan_days, int(plan_budget or 0),
        )
        plan = local_plan
        if mode.startswith("AI"):
            if not API_KEY:
                plan["warnings"] = ["未配置 SILICONFLOW_API_KEY，已使用本地营销方案。"]
            else:
                with st.spinner("模型正在撰写营销方案…"):
                    try:
                        plan = plan_ai.generate(
                            product, features, platform, plan_goal, plan_days, int(plan_budget or 0),
                            caller=ai_plan_caller,
                        )
                        plan["mode"] = "AI 增强"
                        plan["ai_generated"] = True
                        plan["ai_model"] = MODEL_NAME
                    except Exception as exc:
                        plan = local_plan
                        plan["warnings"] = [
                            "AI 营销方案生成失败，已回退本地规则引擎："
                            + (str(exc) if isinstance(exc, ValueError) else _ai_error_message(exc))
                        ]
        plan["markdown"] = marketing_plan.to_markdown(plan)
        st.session_state["plan_result"] = plan
        st.session_state["plan_error"] = None

    if st.session_state.get("plan_error"):
        st.error(f"方案生成失败：{st.session_state['plan_error']}")
    plan = st.session_state.get("plan_result")
    if not plan:
        st.info("填写左侧产品资料，选择目标、周期和预算后，点击「生成营销方案」。")
    else:
        st.caption(
            f"来源：{plan.get('mode', '本地规则引擎')} · "
            "AI 模式由模型撰写；本地模式走规则，失败自动回退。"
        )
        for warning in plan.get("warnings", []):
            st.warning(warning)
        if plan.get("audit", {}).get("counts", {}).get("high", 0):
            st.warning("当前素材含高风险词，方案中的表达需先按合规建议改写后再发布。")
        block(
            f"""
            <div class="card" style="margin-bottom:14px;">
              <div class="section-kicker">PLAN SNAPSHOT</div>
              <div style="font-size:22px;font-weight:900;color:#0b3d5c;">{html.escape(plan['theme'])}</div>
              <div style="color:#486581;margin-top:6px;line-height:1.7;">
                {html.escape(plan['positioning'])}
              </div>
            </div>
            """
        )
        plan_stat1, plan_stat2, plan_stat3, plan_stat4 = st.columns(4)
        with plan_stat1:
            st.metric("目标", plan["goal"])
        with plan_stat2:
            st.metric("周期", f"{plan['days']} 天")
        with plan_stat3:
            st.metric("预算", plan["budget_label"])
        with plan_stat4:
            st.metric("渠道", " / ".join(row["name"] for row in plan["channel_rows"]))
        def _md_table(header: list, rows: list) -> str:
            """整表一次渲染：Streamlit 里分开调用 markdown 不会拼成表格。"""
            def cell(value) -> str:
                return str(value).replace("|", "／").replace("\n", " ")

            lines = [
                "| " + " | ".join(cell(h) for h in header) + " |",
                "| " + " | ".join("---" for _ in header) + " |",
            ]
            lines.extend("| " + " | ".join(cell(c) for c in row) + " |" for row in rows)
            return "\n".join(lines)

        st.markdown("##### 目标人群")
        st.write(plan["audience"])
        st.markdown("##### 核心卖点")
        for point in plan["points"] or ["待补充真实卖点"]:
            st.markdown(f"- {point}")
        if plan.get("claims"):
            st.caption("以下表述偏主观，发布前需补可核对的事实：" + "、".join(plan["claims"]))
        if plan.get("blocked"):
            st.warning(
                f"已从卖点中剔除 {len(plan['blocked'])} 条被判定含高危词的表述，请人工确认是误判还是改写后再用。"
            )
            st.markdown(
                _md_table(
                    ["原表述", "命中词", "建议"],
                    [
                        [item["text"], "、".join(item["words"]), "；".join(item["suggest"]) or "改写或删除"]
                        for item in plan["blocked"]
                    ],
                )
            )
        st.markdown("##### 渠道组合")
        st.markdown(
            _md_table(
                ["渠道", "角色", "内容形式", "预算占比", "分配理由"],
                [
                    [row["name"], row["role"], row["content"], marketing_plan.share_text(row["share"]), row["reason"]]
                    for row in plan["channel_rows"]
                ],
            )
        )
        st.markdown("##### 执行节奏")
        st.markdown(
            _md_table(
                ["阶段", "时间", "重点"],
                [[row["phase"], row["days"], row["focus"]] for row in plan["rhythm"]],
            )
        )
        st.markdown("##### 预算拆分")
        st.markdown(
            _md_table(
                ["项目", "占比", "金额"],
                [
                    [row["item"], f"{row['share']}%", f"¥{row['amount']:,}" if row["amount"] else "—"]
                    for row in plan["budget_rows"]
                ],
            )
        )
        st.markdown("##### 内容选题")
        for topic in plan["topics"]:
            st.markdown(f"- {topic}")
        st.markdown("##### 风险与边界")
        for risk in plan["risks"]:
            st.markdown(f"- {risk}")
        gaps = plan["gaps"]
        st.markdown("##### 素材缺口清单")
        st.caption(
            f"覆盖 {gaps['covered_count']}/{gaps['total']} 个方向，覆盖分 {gaps['score']}（{gaps['level']}）。{gaps['summary']}"
        )
        st.markdown(
            _md_table(
                ["方向", "优先级", "素材状态", "补法"],
                [
                    [item["name"], item["priority"], "素材已有" if item["available"] else "先补事实", item["angle"]]
                    for item in gaps["items"]
                ],
            )
        )
        st.markdown("##### 阶段执行矩阵")
        st.markdown(
            _md_table(
                ["阶段", "时间", "渠道", "动作", "产出物"],
                [
                    [row["phase"], row["days"], row["channel"], row["action"], row["output"]]
                    for row in plan["matrix"]
                ],
            )
        )
        st.markdown("##### 指标口径与采集方式")
        st.caption("只给口径与采集方式，不设目标值；实际数据以发布后的后台记录为准。")
        st.markdown(
            _md_table(
                ["指标", "定义", "采集方式"],
                [[row["name"], row["definition"], row["method"]] for row in plan["kpi_rows"]],
            )
        )
        if plan.get("issues"):
            st.error("方案输出不完整：" + "；".join(plan["issues"]))
        st.download_button(
            "下载营销方案 Markdown",
            data=plan["markdown"].encode("utf-8"),
            file_name=f"{plan['product']}_营销方案.md",
            mime="text/markdown",
            key="download_plan",
            use_container_width=True,
        )

# ---------------------------------------------------------------------------
# 7. 广告图生成
# ---------------------------------------------------------------------------

if nav == NAV_POSTER:
    block(
        """
        <div class="section-kicker">AD VISUAL</div>
        <div class="section-title">文案定稿之后，出一张能直接发的广告图</div>
        <div class="section-desc">图上文字全部来自你确认过的文案，模型不参与落字；尺寸按渠道预设，高危表述先拦后出图。</div>
        """
    )
    gen = st.session_state.get("gen")
    if gen and gen.get("items"):
        options = [f"第 {i} 条 · {item['text'][:18]}" for i, item in enumerate(gen["items"], 1)] + ["手动输入"]
        picked = st.selectbox("文案来源", options, key="poster_source")
        if picked != "手动输入" and st.session_state.get("poster_source_last") != picked:
            st.session_state["poster_text"] = gen["items"][options.index(picked)]["text"]
            st.session_state["poster_source_last"] = picked
    if not st.session_state.get("poster_facts"):
        st.session_state["poster_facts"] = "\n".join(
            [seg for seg in re.split(r"[，,。；;\n]+", st.session_state["features"]) if seg.strip()][:3]
        )

    left, right = st.columns([1.02, 1])
    with left:
        poster_text = st.text_area("图上文案（会先过合规预审）", height=150, key="poster_text")
        poster_facts = st.text_area("事实条（每行一条，最多取 3 条）", height=104, key="poster_facts")
        template_key = st.radio(
            "版式",
            list(poster.TEMPLATES.keys()),
            format_func=lambda key: poster.TEMPLATES[key]["label"],
            horizontal=True,
            key="poster_template",
        )
        st.caption(poster.TEMPLATES[template_key]["desc"])
        poster_price = st.text_input("到手价（仅「价格促购」版式使用，可留空）", key="poster_price")
        current_platform = st.session_state.get("platform", "xiaohongshu")
        poster_platform = st.selectbox(
            "出图尺寸",
            PLATFORM_KEYS,
            index=PLATFORM_KEYS.index(current_platform) if current_platform in PLATFORM_KEYS else 0,
            format_func=lambda key: f'{PLATFORM_LABELS[key]} · {poster.SIZES[key][0]}×{poster.SIZES[key][1]}',
            key="poster_platform",
        )

    audited = engine.audit(poster_text)
    blocked = audited["counts"]["high"] > 0
    with right:
        block(
            f"""
            <style>
              .stat-grid.narrow {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
              .stat-grid.narrow .value {{ font-size: 22px; }}
            </style>
            <div class="stat-grid narrow">
              {stat("字数", f"{len(poster_text)} 字", "图上正文")}
              {stat("合规分", f"{audited['score']}/100", audited["level_label"])}
              {stat("高危命中", audited["counts"]["high"], ">0 则禁止出图")}
              {stat("输出尺寸", poster.RATIOS[poster_platform], f"{poster.SIZES[poster_platform][0]}×{poster.SIZES[poster_platform][1]}")}
            </div>
            """
        )
        if blocked:
            st.error("图上文案含高危表述，已阻止出图。请先在「合规预审」中按建议替换。")
        else:
            st.caption("图脚固定标注「示意图，以实物为准」，不生成证书、奖牌、检测报告等易被误读的元素。")

    action_left, action_right = st.columns(2)
    with action_left:
        generate_poster = st.button(
            "生成广告图",
            type="primary",
            use_container_width=True,
            disabled=blocked or not poster_text.strip(),
        )
    with action_right:
        generate_batch = st.button(
            "四渠道一次出齐",
            use_container_width=True,
            disabled=blocked or not poster_text.strip(),
        )

    facts_tuple = tuple([line.strip() for line in poster_facts.splitlines() if line.strip()][:3])
    if generate_poster:
        try:
            st.session_state["poster_result"] = _poster_cached(
                st.session_state["product"], poster_text, poster_platform,
                facts_tuple, template_key, poster_price.strip(), "好品山东",
            )
            st.session_state["poster_batch"] = None
            st.session_state["poster_ai_meta"] = None
        except poster.FontMissing as exc:
            st.error(str(exc))
    if generate_batch:
        try:
            made = [
                _poster_cached(st.session_state["product"], poster_text, key, facts_tuple, template_key, poster_price.strip(), "好品山东")
                for key in PLATFORM_KEYS
            ]
            st.session_state["poster_batch"] = {
                "zip": poster.build_zip(made, prefix="haopin"),
                "count": len(made),
                "size": sum(len(item["png"]) for item in made),
            }
            st.session_state["poster_result"] = made[PLATFORM_KEYS.index(poster_platform)] if poster_platform in PLATFORM_KEYS else made[0]
            st.session_state["poster_ai_meta"] = None
        except poster.FontMissing as exc:
            st.error(str(exc))

    st.divider()
    block(
        f"""
        <div class="section-kicker">AI VISUAL</div>
        <div class="section-title">AI 背景图（独立图像服务）</div>
        <div class="section-desc">图像服务单独配置：{html.escape(image_provider.provider_label(IMAGE_PROVIDER))}，与文案模型互不影响；AI 只生成无字画面，图上文字仍由本地海报排版。</div>
        """
    )
    if not IMAGE_KEY_READY:
        st.info(
            f"未配置图像服务密钥，AI 背景暂不可用；上方本地海报仍可正常出图。"
            f"当前指定供应商为 {image_provider.provider_label(IMAGE_PROVIDER)}，"
            f"接别家需单独设置 IMAGE_API_KEY。"
        )
        with st.expander("如何单独接入其它 AI"):
            st.code(
                "# .evn 或 .streamlit/secrets.toml\n"
                "IMAGE_PROVIDER=ark\n"
                "IMAGE_API_KEY=sk-xxx\n"
                "IMAGE_MODEL=doubao-seedream-3-0-t2i-250415\n"
                "IMAGE_BASE_URL=\n"
                "IMAGE_SIZE=",
                language="bash",
            )
            st.caption("IMAGE_PROVIDER 可选 siliconflow / ark / zhipu / openai / custom；改完重启应用生效。")
    else:
        model_opts = image_provider.model_options(IMAGE_PROVIDER)
        current_model = image_provider.effective_model(IMAGE_PROVIDER, IMAGE_MODEL)
        if len(model_opts) > 1:
            picked_model = st.selectbox(
                "图像模型",
                model_opts,
                index=model_opts.index(current_model) if current_model in model_opts else 0,
                key="poster_ai_model",
                help="不同模型的推荐尺寸和采样参数不同，适配层已按官方手册分别处理。",
            )
        else:
            picked_model = current_model
        ai_prompt = st.text_area(
            "AI 画面补充说明（可选）",
            height=80,
            key="poster_ai_prompt",
            placeholder="例如：果园清晨、自然光、木质桌面、干净背景……",
        )
        st.caption(
            f"当前图像服务：{image_provider.provider_label(IMAGE_PROVIDER)} · "
            f"模型 {picked_model or '未指定'}{IMAGE_KEY_HINT} · "
            f"画面比例 {poster.RATIOS[poster_platform]} · "
            f"输出尺寸 {image_provider.resolve_size(IMAGE_PROVIDER, poster.RATIOS[poster_platform], IMAGE_SIZE, picked_model)}"
        )
        ai_disabled = blocked or not poster_text.strip()
        if st.button(
            "AI 生成广告图",
            type="primary",
            key="generate_ai_poster",
            use_container_width=True,
            disabled=ai_disabled,
        ):
            try:
                with st.spinner("正在生成 AI 背景并排版，可能需要几十秒..."):
                    background = ai_generate_image(
                        st.session_state["product"],
                        poster_facts,
                        poster_platform,
                        ai_prompt,
                        picked_model,
                    )
                    result = _poster_cached(
                        st.session_state["product"],
                        poster_text,
                        poster_platform,
                        facts_tuple,
                        template_key,
                        poster_price.strip(),
                        "好品山东",
                        background=background["bytes"],
                    )
                st.session_state["poster_result"] = result
                st.session_state["poster_batch"] = None
                st.session_state["poster_ai_meta"] = {
                    "model": background["model"],
                    "provider": background.get("provider_label", ""),
                }
            except Exception as exc:
                st.error(f"AI 生图失败：{_image_error_message(exc)}")

    result = st.session_state.get("poster_result")
    if result:
        if result.get("warning"):
            st.warning(result["warning"])
        with st.expander("预览与下载", expanded=True):
            st.image(result["png"], use_container_width=True)
            st.caption(
                f"版式：{poster.TEMPLATES[result['template']]['label']} · "
                f"尺寸：{result['size'][0]}×{result['size'][1]} · "
                f"正文：{result['chars']} 字 · 字号 {result['body_size']}px"
                + ("（超出安全区已截断）" if result["truncated"] else "")
            )
            ai_meta = st.session_state.get("poster_ai_meta")
            if ai_meta:
                st.caption(
                    f"AI 背景：{ai_meta.get('provider') or image_provider.provider_label(IMAGE_PROVIDER)} · "
                    f"{ai_meta['model']} · 图上文字由本地海报排版；AI 仅生成画面，请核对产品外观。"
                )
            st.download_button(
                "下载 PNG",
                data=result["png"],
                file_name=f"好品山东_{result['platform']}_{result['key']}.png",
                mime="image/png",
                use_container_width=True,
            )

    batch = st.session_state.get("poster_batch")
    if batch:
        st.download_button(
            f"下载全部 {batch['count']} 张（约 {round(batch['size'] / 1024)} KB）",
            data=batch["zip"],
            file_name="好品山东_广告图_四渠道.zip",
            mime="application/zip",
            use_container_width=True,
        )

# ---------------------------------------------------------------------------
# 8. 作品说明
# ---------------------------------------------------------------------------

if nav == NAV_ABOUT:
    block(
        f"""
        <div class="section-kicker">ABOUT THE WORK</div>
        <div class="section-title">{html.escape(content.WORK['name'])}</div>
        <div class="section-desc">{html.escape(content.WORK['tagline'])}</div>
        <div class="quote">{html.escape(content.WORK['intro'])}</div>
        """
    )
    st.markdown(f"作品链接：[{content.WORK['link']}]({content.WORK['link']})")

    st.markdown("##### 设计思路")
    col1, col2 = st.columns(2)
    for index, item in enumerate(content.DESIGN_IDEAS):
        with (col1 if index % 2 == 0 else col2):
            block(f'<div class="card" style="margin-bottom:10px;"><h3>{html.escape(item["title"])}</h3><p>{html.escape(item["body"])}</p></div>')

    st.markdown("##### 传播理念")
    for item in content.COMMUNICATION_IDEAS:
        st.markdown(f"- {item}")

    st.markdown("##### 创新点")
    col3, col4 = st.columns(2)
    for index, item in enumerate(content.INNOVATIONS):
        with (col3 if index % 2 == 0 else col4):
            block(f'<div class="card" style="margin-bottom:10px;"><h3>{html.escape(item["title"])}</h3><p>{html.escape(item["body"])}</p></div>')

    st.markdown("##### 使用的 AI 工具")
    for tool in content.AI_TOOLS:
        block(f'<div class="card" style="margin-bottom:8px;"><h3>{html.escape(tool["name"])}</h3><p>{html.escape(tool["role"])}</p></div>')

    st.markdown("##### 从对话到作品")
    for item in content.CONVERSATION:
        block(
            f"""
            <div class="timeline">
              <div class="timeline-item">
                <div class="timeline-stage">{html.escape(item['stage'])}</div>
                <div class="timeline-title">{html.escape(item['title'])}</div>
                <div class="timeline-summary">{html.escape(item['summary'])}</div>
              </div>
            </div>
            """
        )

    st.markdown("##### 一句话原则")
    block('<div class="keyword-row">' + "".join(f'<span class="tag-chip">{html.escape(item)}</span>' for item in content.PRINCIPLES) + "</div>")

block('<div class="footer-note">好品山东 · GEO合规智能传播工作台 · 本地规则引擎优先，AI 增强可选</div>')
