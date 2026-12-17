# 好品山东 · GEO合规智能传播工作台

面向山东农产品与中小企业的营销内容工作台：**生成 → 合规预审 → 传播预判**。

保留原来的 Streamlit 基本页面与操作路径，视觉与能力做了一轮升级；默认使用本地规则引擎，**不配置 API Key 也能完整跑通**。

> 代码仓库：<https://github.com/ceciliaou/haopinshandong>
>
> 在线体验：<https://haopinshandong-bhfdlfwuiqdfko8sn3eafv.streamlit.app/>
>
> 一页式使用说明：[一页式使用说明.docx](一页式使用说明.docx)

## 运行

```powershell
cd D:\projecttext
.\.venv\Scripts\python -m streamlit run app.py
```

打开 http://localhost:8501 。
演示模式：http://localhost:8501/?demo=1 会自动生成一组示例，方便截图。

依赖见 `requirements.txt`（`streamlit`、`openai`、`pillow`）。

## 文件

| 文件 | 作用 |
| --- | --- |
| `app.py` | Streamlit 页面：侧边栏、主题样式、八个页签、交互 |
| `engine.py` | 本地规则引擎：9 类合规词库、本地生成、传播评分 |
| `expander.py` | 素材扩写：品类事实抽取、分品类短语库、长文结构、饱满度评估 |
| `marketing_plan.py` | 营销方案本地引擎：本地模式生成结构、占比与金额自检、Markdown 渲染；AI 增强失败时回退于此。 |
| `plan_ai.py` | 营销方案的模型链路：提示词、JSON 解析、越界事实核对、组装与校验（模型写内容，本地只校验与渲染） |
| `prompting.py` | AI 提示词：system 角色、指令优先级、平台语体、正反示例、JSON 解析 |
| `evaluation.py` | 离线评测：本地生成质量、提示词契约、解析器回归 |
| `poster.py` | 广告图本地排版与 AI 背景合成 |
| `content_gaps.py` | 内容缺口模块：29 个方向、品类加权、覆盖检测、补全提纲 |
| `content.py` | 作品说明与前几轮对话沉淀：设计思路、传播理念、创新点、AI 工具、时间线 |
| `compliance.py` | 兼容旧接口 `check_compliance()`，内部复用 `engine.audit()` |
| `.streamlit/config.toml` | Streamlit 主题色与运行配置 |

## 页面结构

1. **智能生成**：产品名称 + 特点 + 渠道，生成 3 条 ≤80 字文案；选择「全部渠道」时每个渠道各 1 条（共 4 条）；逐条合规分、风险提示、一键合规优化、下载。
2. **素材扩写**：先选产品种类（农产品/食品/美妆/数码/家居/通用），再输入几句原始素材，选择渠道、风格和篇幅；按品类扩写成 400 字左右的完整文案。生成后可一键「送去方向补全」。
3. **方向补全**：编辑产品资料和当前广告文案，扫描 29 个方向；补全句会按语义插入对应段落，生成补全文案后可直接跳转到合规预审。支持「读取侧边栏」。
4. **合规预审**：粘贴文案，输出合规分、风险等级、命中词、原文标注和逐条建议；支持「使用侧边栏资料 / 同步到侧边栏」，并可一键「送到传播预判」。
5. **传播预判**：七维评分、进度条、归因与优化建议。
6. **营销方案**：与智能生成共用同一个侧边栏 AI 开关。本地模式用规则生成主题、定位、人群、卖点、渠道、节奏、预算、选题与指标；AI 增强模式由模型撰写，本地做结构、占比合计、事实越界与高危词校验；AI 失败自动回退本地。可下载 Markdown。
7. **广告图生成**：本地海报排版，文字先过合规；可调用**独立配置的图像服务**生成无文字背景，再由本地排版叠加图上文案。
8. **作品说明**：作品简介、设计思路、传播理念、创新点、AI 工具、从对话到作品的时间线。

## 两种模式

- **本地规则引擎（默认）**：词库、模板、标签、评分全部离线；没有 Key 也能用。
- **AI 增强（可选）**：配置 `SILICONFLOW_API_KEY` 后，可调用 `deepseek-ai/DeepSeek-V3.2` 生成；智能生成与营销方案共用同一模型、密钥和 AI 开关，网络或额度异常自动回退本地。
- **AI 广告图背景（独立图像服务）**：图像服务与文案模型完全解耦，可单独接一家 AI，用独立密钥；只要配了图像密钥即出现「AI 生成广告图」，不再要求先切到「AI 增强」。

密钥读取顺序：环境变量 → `.env` → `.evn` → Streamlit Secrets。页面不会显示密钥，代码中也不再写死 Key。

## 图像服务单独接入其它 AI

图片生成由 `image_provider.py` 单独负责，读 `IMAGE_*` 配置，和文案用的 `SILICONFLOW_API_KEY` 互不影响。

| 配置项 | 说明 |
| --- | --- |
| `IMAGE_PROVIDER` | `siliconflow` / `ark` / `zhipu` / `openai` / `custom`，默认 `siliconflow` |
| `IMAGE_API_KEY` | 该图像服务自己的密钥；接别家时必须单独填 |
| `IMAGE_MODEL` | 留空用该供应商默认模型 |
| `IMAGE_BASE_URL` | 仅 `custom` 或自建网关时填写 |
| `IMAGE_SIZE` | 可选，直接指定像素尺寸（如 `1024x1536`），绕过按渠道比例的映射 |

本地开发写进 `.env` 或 `.evn`（参考 `.env.example`）；线上写入 Streamlit Secrets 后 Reboot app：

```toml
IMAGE_PROVIDER = "ark"
IMAGE_API_KEY = "sk-图像服务的Key"
IMAGE_MODEL = "doubao-seedream-3-0-t2i-250415"
```

说明：

- 只有 `IMAGE_PROVIDER=siliconflow` 时才会复用 `SILICONFLOW_API_KEY`；接别家必须显式配置 `IMAGE_API_KEY`，否则页面提示「未配置图像服务密钥」，本地海报仍可用。
- 各供应商请求体形态不同（siliconflow / ark / zhipu / openai 兼容），由 `build_payload` 统一处理；返回的 url 或 b64 都能解析。
- AI 只出无字画面；文字、尺寸裁剪、合规声明仍由 `poster.py` 排版，提示词里明确禁止文字、Logo、认证标志、人物正脸。
- 单测：`python -m unittest tests.test_image_provider -v`。

### 用硅基流动自己的模型

硅基流动是默认供应商，只需一把 Key，不用改代码：

```toml
IMAGE_PROVIDER = "siliconflow"
IMAGE_API_KEY  = "sk-硅基流动的Key"
IMAGE_MODEL    = "Kwai-Kolors/Kolors"
```

不填 `IMAGE_API_KEY` 时会复用 `SILICONFLOW_API_KEY`（同一家才允许）。界面「广告图生成 → AI 背景图」里有模型下拉，可直接切换，无需改配置：

| 模型 | 特点 | 3:4 输出 |
| --- | --- | --- |
| `Kwai-Kolors/Kolors` | 通用文生图，默认，最便宜 | 960×1280 |
| `OpenMOSS-Team/MOSS-Image` | 官方定位偏海报/信息图，¥0.30 一张 | 896×1152 |
| `Qwen/Qwen-Image` | 质量更高，参数里用的是 `cfg` 而非 `guidance_scale` | 1472×1140 |
| `black-forest-labs/FLUX.1-schnell` | 4 步出图，最快，适合调试 | 960×1280 |

要点：

- 各模型的推荐尺寸不同，混用会被服务端拒绝；适配层按官方手册为每个模型维护了独立尺寸表。
- `guidance_scale` 只对 Kolors 有效，`cfg` 只对 Qwen-Image 有效，MOSS-Image 不接收 `negative_prompt`，这些差异都在 `model_params` 里处理。
- 生成图默认带「AI 生成」水印（`X-Enable-Watermark` 默认 1）。按生成式 AI 内容标识要求建议保留，不要为了画面干净去关掉。
- 返回的图片 URL 有效期 1 小时，适配层拿到后立即下载进内存再排版，不做长期缓存。

> 注意：当前 `.evn` 是本机私有的 Key 文件，分发/提交前请删除或改用环境变量，避免密钥泄露。

## Streamlit Community Cloud 接入 AI

1. 用 GitHub 登录 <https://share.streamlit.io/>，选择 `ceciliaou/haopinshandong` 仓库；
2. Main file 填 `app.py`，部署；
3. 进入应用的 **Settings → Secrets**，填写：

```toml
SILICONFLOW_API_KEY = "sk-你的Key"
```

4. 保存后点击 **Reboot app**；
5. 打开应用，在侧边栏选择「AI 增强（DeepSeek-V3.2）」即可。

代码已支持读取 `st.secrets`，不需要改代码。没有配置 Secret 时，应用会自动使用本地规则引擎。

> 公开链接使用服务端 Key 时，任何访客都能消耗额度。建议使用单独的限额 Key、在 SiliconFlow 控制台设置额度/告警，并定期轮换；不要把高额度主 Key 直接放到公开应用。

## Prompt 与离线评测

- AI 调用使用 `system + user + assistant few-shot + user` 消息结构，system 中声明指令优先级、事实/合规底线、平台语体、正反示例和 JSON Schema。
- 四个平台分别有小红书、抖音、公众号、朋友圈的语体细则，不再只靠平台名称区分。
- 模型要求输出 JSON：`{"copies":[{"text":"...","platform":"...","angle":"..."}]}`；解析器优先 JSON，失败时才回退旧版按行解析。
- 运行 `python evaluation.py` 可离线检查本地生成质量、提示词契约和解析器；无需 API Key。

## 视觉

- 深海军蓝 + 墨绿 + 金色的「山东产地」主题；
- 侧边栏品牌区、首屏 Hero、指标卡、风险卡、时间线；
- 胶囊式功能导航：当前项深色填充，支持从素材扩写跳到方向补全、从补全直接跳到合规预审；
- 方向补全改为两栏：左侧「缺口与补全」直接填句，右侧「补全文案」生成、下载、审查；顶部保留覆盖度摘要与已覆盖方向；
- 素材扩写独立成页：左侧原始素材，右侧渠道/风格/篇幅，下方正文、饱满度与补全建议；
- 补全文案可直接下载，或点「补全并审查」同步到合规预审并即时显示结果；
- 自适应窄屏；页签化减少单页信息密度；
- 所有用户输入在注入 HTML 前做转义，风险标注由引擎生成。

## 验证

- `python -m py_compile app.py engine.py content.py content_gaps.py compliance.py expander.py prompting.py evaluation.py poster.py marketing_plan.py plan_ai.py` 通过。
- `python -m unittest discover -s tests -v`：63 项回归通过，覆盖合规、方向库、素材扩写、语义补全、提示词契约、JSON 解析、离线评测、营销方案（本地引擎 + 模型链路解析）、图片供应层。
- `python evaluation.py`：离线评测，不调用模型；输出合规率、长度率、平台语体率、多样性、提示词契约和解析器指标。
- 无头 Edge + CDP 实际走通：素材扩写 → 送去方向补全 → 合规预审 → 传播预判；同时渲染页签。
- 截图为项目根目录 `screenshots/` 下的 `home.png`、`expand.png`、`audit.png`、`gap.png`、`predict.png`、`about.png`。

## 说明

- 合规词库与评分是启发式规则，适合发布前自查，不能替代法务审核。
- 传播评分是文案特征评估，不代表平台真实流量。
- 作品公网链接尚未部署，`content.WORK["link"]` 可在部署后替换。
