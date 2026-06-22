from __future__ import annotations

import html
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from xml.etree import ElementTree


APP_TITLE = "AI 招聘助手 Demo"
HOST = "127.0.0.1"

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
REPORT_DIR = DATA_DIR / "reports"
ENV_PATH = BASE_DIR / ".env"


def load_dotenv(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_dotenv()

PORT = int(os.getenv("PORT", "8000"))
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
LLM_ENABLED = bool(DEEPSEEK_API_KEY)

for directory in (UPLOAD_DIR, REPORT_DIR):
    directory.mkdir(parents=True, exist_ok=True)


DEFAULT_JD = """职位：AI 业务探索
核心使命：深入业务，用 AI（Prompt/Agent/工作流）识别并重塑重复性工作，从观察者变为流程重构者。
工作内容：
1. 挖掘业务痛点，判断哪些环节可由 AI 接管或增效。
2. 快速搭建 AI Agent 或自动化脚本，验证 AI 能干到什么程度。
3. 参与设计全新工作流 SOP，让想法在百万级 B2B 平台真实运行。
任职要求：
1. 熟悉 ChatGPT/Claude/通义千问，有搭建 Agent 或复杂 Prompt 实战经验。
2. 能听懂业务逻辑，也能与技术同频对话，主动提出解决方案。
3. 投递时请附上 AI 代表作：Demo、GitHub repo、Prompt 模板或协作记录。
加分项：电商/供应链/B 端业务认知，开发过自动化工具或分享过 AI 心得。"""


SAMPLE_RESUMES = [
    {
        "name": "小周_AI业务探索_简历.txt",
        "text": """姓名：小周
应聘方向：AI 业务探索
经历：在 B2B 供应链平台负责运营自动化，使用 ChatGPT、Claude 和通义千问搭建过线索清洗 Agent、客服质检 Prompt 工作流和周报自动生成脚本。能和销售、履约、技术团队一起梳理流程，输出 SOP 并做 A/B 验证。
项目：搭建过一个采购商意图识别 Demo，使用向量检索和规则打分判断高意向客户；另有 GitHub 项目记录 Prompt 模板、评估集和失败案例复盘。
技能：Python、Prompt Engineering、Agent 编排、Excel 自动化、飞书/钉钉机器人、B2B 业务分析。
风险：没有完整负责过百万级流量系统上线，偏原型验证和业务侧落地。""",
    },
    {
        "name": "小赵_新媒体运营_简历.txt",
        "text": """姓名：小赵
应聘方向：新媒体运营（AI 方向）
经历：运营过小红书和抖音矩阵，个人账号粉丝 2.3w，熟悉选题、脚本、拍摄、剪辑、复盘。使用 Midjourney、Runway 和 ChatGPT 批量生成图文及短视频脚本，沉淀过内容 SOP。
项目：为一家工厂定制业务做过 30 天内容增长实验，产出 2 条爆款，转化 80+ 条询盘。
技能：内容策划、短视频投放、热点追踪、数据复盘、AI 视觉生成。
风险：Agent 和自动化脚本经验较少，技术协作深度一般。""",
    },
]


SKILL_LEXICON = {
    "ai": ["ai", "人工智能", "大模型", "llm", "chatgpt", "claude", "通义", "kimi", "qwen"],
    "agent": ["agent", "智能体", "工作流", "workflow", "langchain", "dify", "flowise"],
    "prompt": ["prompt", "提示词", "提示工程"],
    "automation": ["自动化", "脚本", "机器人", "rpa", "提效"],
    "business": ["业务", "流程", "痛点", "sop", "落地", "重构"],
    "b2b": ["b2b", "供应链", "电商", "工厂", "采购"],
    "content": ["小红书", "抖音", "短视频", "图文", "内容", "矩阵", "kol", "mcn"],
    "data": ["数据", "复盘", "指标", "a/b", "增长", "算法"],
    "coding": ["python", "github", "demo", "api", "sqlite", "向量", "检索"],
}


QUESTION_BANK = {
    "ai": "请讲一个你用大模型解决真实业务问题的案例，说明输入、处理流程、输出和效果。",
    "agent": "你如何设计一个可稳定运行的 Agent 工作流？遇到工具调用失败时怎么兜底？",
    "prompt": "请展示一个你优化 Prompt 的过程：初版问题、迭代策略、最终评估标准分别是什么？",
    "automation": "如果要把一个人工周报流程自动化，你会怎样拆解任务、接入数据并做异常处理？",
    "business": "请描述你如何从业务访谈中识别可被 AI 重构的高价值环节。",
    "b2b": "你对 B2B/供应链业务链路的理解是什么？哪些节点最适合先做 AI 提效？",
    "content": "请设计一个 AI 辅助的小红书/抖音选题到复盘 SOP。",
    "data": "如何判断一个 AI 原型是否真正带来业务收益？你会跟踪哪些指标？",
    "coding": "请介绍一个你做过的 Demo 或自动化工具，重点说明架构、数据流和边界条件。",
}


@dataclass
class UploadedFile:
    field_name: str
    filename: str
    content_type: str
    data: bytes


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def deepseek_json(system_prompt: str, user_prompt: str, timeout: int = 45) -> dict[str, Any] | None:
    if not LLM_ENABLED:
        return None
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        f"{DEEPSEEK_BASE_URL}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"DeepSeek call failed: {exc}")
        return None

    content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    return parse_json_object(content)


def parse_json_object(content: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


def coerce_string_list(value: Any, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    items = []
    for item in value:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, dict):
            text = "；".join(str(v).strip() for v in item.values() if str(v).strip())
        else:
            text = str(item).strip()
        if text:
            items.append(text[:240])
    return items[:limit]


def extract_docx_text(data: bytes) -> str:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as temp:
        temp.write(data)
        temp_path = Path(temp.name)
    try:
        with zipfile.ZipFile(temp_path) as archive:
            document = archive.read("word/document.xml")
        root = ElementTree.fromstring(document)
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs: list[str] = []
        for para in root.iter(namespace + "p"):
            chunks: list[str] = []
            for node in para.iter():
                if node.tag == namespace + "t":
                    chunks.append(node.text or "")
                elif node.tag == namespace + "tab":
                    chunks.append("\t")
                elif node.tag == namespace + "br":
                    chunks.append("\n")
            line = "".join(chunks).strip()
            if line:
                paragraphs.append(line)
        return "\n".join(paragraphs)
    finally:
        temp_path.unlink(missing_ok=True)


def extract_pdf_text(data: bytes) -> str:
    # 尝试使用 PyMuPDF + RapidOCR 进行带 OCR 的解析
    try:
        import fitz
        from rapidocr_onnxruntime import RapidOCR
        
        text_parts = []
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp:
            temp.write(data)
            temp_path = Path(temp.name)
        try:
            doc = fitz.open(temp_path)
            ocr = RapidOCR()
            for page in doc:
                text = page.get_text()
                # 如果当前页能直接提取出足够的文本，则直接使用
                if text and len(text.strip()) > 20:
                    text_parts.append(text)
                else:
                    # 如果提取不出文本（大概率是纯图扫描版），使用 OCR
                    pix = page.get_pixmap(dpi=150)
                    img_bytes = pix.tobytes("png")
                    result, _ = ocr(img_bytes)
                    if result:
                        text_parts.append("\n".join([res[1] for res in result]))
            doc.close()
            return "\n".join(text_parts).strip()
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except PermissionError:
                pass
    except ImportError:
        pass

    # 如果没有 PyMuPDF + OCR，尝试单独使用 pdfplumber（非扫描版）
    try:
        import pdfplumber
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp:
            temp.write(data)
            temp_path = Path(temp.name)
        try:
            text_parts = []
            with pdfplumber.open(temp_path) as pdf:
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_parts.append(text)
            return "\n".join(text_parts).strip()
        finally:
            temp_path.unlink(missing_ok=True)
    except ImportError:
        # Lightweight best-effort PDF text extraction for demos...
        text_parts: list[str] = []
        actual_text = re.findall(rb"/ActualText\s*(?:<([0-9A-Fa-f]+)>|\((.*?)\))", data, re.S)
        for hex_value, literal_value in actual_text:
            if hex_value:
                raw = bytes.fromhex(hex_value.decode("ascii", "ignore"))
                for encoding in ("utf-16-be", "utf-8", "gb18030"):
                    try:
                        text_parts.append(raw.decode(encoding).lstrip("\ufeff"))
                        break
                    except UnicodeDecodeError:
                        continue
            elif literal_value:
                text_parts.append(literal_value.decode("utf-8", "ignore"))

        literal_strings = re.findall(rb"\(([^()]{3,500})\)\s*Tj", data)
        for value in literal_strings:
            decoded = value.decode("utf-8", "ignore")
            if decoded and sum(ch.isalnum() for ch in decoded) >= 3:
                text_parts.append(decoded)

        return "\n".join(text_parts).strip()


def text_from_upload(file: UploadedFile) -> str:
    suffix = Path(file.filename).suffix.lower()
    if suffix == ".docx":
        return extract_docx_text(file.data)
    if suffix == ".txt":
        for encoding in ("utf-8", "gb18030", "utf-16"):
            try:
                return file.data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return file.data.decode("utf-8", "ignore")
    if suffix == ".pdf":
        return extract_pdf_text(file.data)
    return file.data.decode("utf-8", "ignore")


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], list[UploadedFile]]:
    match = re.search(r"boundary=(.+)", content_type)
    if not match:
        return {}, []
    boundary = match.group(1).strip().strip('"').encode()
    fields: dict[str, str] = {}
    files: list[UploadedFile] = []
    for raw_part in body.split(b"--" + boundary):
        part = raw_part.strip(b"\r\n")
        if not part or part == b"--":
            continue
        header_blob, _, content = part.partition(b"\r\n\r\n")
        headers = header_blob.decode("utf-8", "ignore").split("\r\n")
        header_map: dict[str, str] = {}
        for header in headers:
            key, _, value = header.partition(":")
            header_map[key.lower()] = value.strip()
        disposition = header_map.get("content-disposition", "")
        name = re.search(r'name="([^"]+)"', disposition)
        filename = re.search(r'filename="([^"]*)"', disposition)
        if not name:
            continue
        content = content.rstrip(b"\r\n")
        if filename and filename.group(1):
            files.append(
                UploadedFile(
                    field_name=name.group(1),
                    filename=Path(filename.group(1)).name,
                    content_type=header_map.get("content-type", "application/octet-stream"),
                    data=content,
                )
            )
        else:
            fields[name.group(1)] = content.decode("utf-8", "ignore")
    return fields, files


def extract_requirements(jd_text: str) -> dict[str, Any]:
    normalized = normalize(jd_text)
    skills = {
        skill: [term for term in terms if term.lower() in normalized]
        for skill, terms in SKILL_LEXICON.items()
        if any(term.lower() in normalized for term in terms)
    }
    lines = [line.strip(" 　-•\t") for line in jd_text.splitlines() if line.strip()]
    role = "未识别岗位"
    for line in lines[:8]:
        if any(word in line for word in ("职位", "岗位", "方向", "Role", "Position")):
            role = re.sub(r"^(职位|岗位|应聘方向|Role|Position)[:：]?", "", line).strip() or line
            break
    if role == "未识别岗位" and lines:
        role = lines[0][:40]

    llm = deepseek_json(
        "你是招聘 JD 解析助手。只基于用户提供的 JD 输出严格 JSON，不要编造。",
        f"""请解析 JD，输出字段：
{{
  "role": "岗位名称",
  "must_have": ["必须能力"],
  "nice_to_have": ["加分能力"],
  "responsibilities": ["核心职责"],
  "keywords": ["用于匹配的关键词"]
}}

JD:
{jd_text[:6000]}""",
    )
    if llm:
        role = str(llm.get("role") or role).strip() or role
        keyword_text = " ".join(coerce_string_list(llm.get("keywords"), 20) + coerce_string_list(llm.get("must_have"), 20))
        enriched = normalize(keyword_text)
        for skill, terms in SKILL_LEXICON.items():
            if skill not in skills and any(term.lower() in enriched for term in terms):
                skills[skill] = [term for term in terms if term.lower() in enriched]
        must_have = coerce_string_list(llm.get("must_have"), 10) or list(skills.keys())[:8]
    else:
        must_have = list(skills.keys())[:8]

    return {
        "role": role,
        "skills": skills,
        "must_have": must_have,
        "raw_lines": lines[:16],
        "llm_enabled": LLM_ENABLED,
        "llm_used": bool(llm),
    }


def extract_candidate_profile(text: str, filename: str) -> dict[str, Any]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    joined = "\n".join(lines)
    name = Path(filename).stem
    for pattern in (r"姓名[:：]\s*([^\s，,；;]+)", r"候选人[:：]\s*([^\s，,；;]+)", r"Name[:：]\s*([^\s，,；;]+)"):
        match = re.search(pattern, joined)
        if match:
            name = match.group(1)
            break
    normalized = normalize(text)
    skills = {
        skill: [term for term in terms if term.lower() in normalized]
        for skill, terms in SKILL_LEXICON.items()
        if any(term.lower() in normalized for term in terms)
    }
    risks = [line for line in lines if any(word in line for word in ("风险", "不足", "缺少", "没有", "较少", "一般", "短板"))]
    highlights = [
        line
        for line in lines
        if any(word in line.lower() for word in ("项目", "经历", "成果", "技能", "demo", "github", "sop", "agent"))
    ][:6]

    llm = deepseek_json(
        "你是招聘简历解析助手。只基于简历原文抽取事实，不能补写不存在的经历。输出严格 JSON。",
        f"""请解析简历，输出字段：
{{
  "name": "候选人姓名",
  "skills": ["能力关键词"],
  "highlights": ["可验证的经历或成果"],
  "risks": ["不确定点、短板或需要追问的点"]
}}

简历文件名：{filename}
简历正文：
{text[:7000]}""",
    )
    if llm:
        name = str(llm.get("name") or name).strip() or name
        llm_skills = coerce_string_list(llm.get("skills"), 20)
        skill_text = normalize(" ".join(llm_skills))
        for skill, terms in SKILL_LEXICON.items():
            if skill not in skills and any(term.lower() in skill_text for term in terms):
                skills[skill] = [term for term in terms if term.lower() in skill_text]
        highlights = coerce_string_list(llm.get("highlights"), 8) or highlights
        risks = coerce_string_list(llm.get("risks"), 6) or risks

    return {
        "name": name,
        "filename": filename,
        "skills": skills,
        "highlights": highlights or lines[:5],
        "risks": risks[:4],
        "raw_text": text,
        "llm_used": bool(llm),
    }


def score_candidate(jd: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    jd_skills = set(jd["skills"])
    candidate_skills = set(candidate["skills"])
    matched = sorted(jd_skills & candidate_skills)
    missing = sorted(jd_skills - candidate_skills)
    extras = sorted(candidate_skills - jd_skills)
    coverage = len(matched) / max(len(jd_skills), 1)
    evidence_bonus = min(len(candidate["highlights"]) * 3, 15)
    risk_penalty = min(len(candidate["risks"]) * 5, 15)
    score = round(min(100, 35 + coverage * 55 + evidence_bonus - risk_penalty))
    decision = "推进正式面试" if score >= 75 else "进入人工复核" if score >= 60 else "暂缓推进"
    reasons = [
        f"覆盖 JD 关键能力 {len(matched)}/{max(len(jd_skills), 1)}：{', '.join(matched) or '暂无明显匹配'}。",
        f"可验证经历：{candidate['highlights'][0] if candidate['highlights'] else '简历信息较少，需要补充项目证据'}",
    ]
    if missing:
        reasons.append(f"待补齐能力：{', '.join(missing)}。")
    if candidate["risks"]:
        reasons.append(f"风险提示：{candidate['risks'][0]}")
    return {
        "score": score,
        "decision": decision,
        "matched": matched,
        "missing": missing,
        "extras": extras,
        "reasons": reasons,
    }


def generate_questions(jd: dict[str, Any], candidate: dict[str, Any], match: dict[str, Any]) -> list[dict[str, str]]:
    llm = deepseek_json(
        "你是资深面试官和招聘评估专家。请输出严格 JSON，不要输出 Markdown。",
        f"""请基于 JD、候选人简历证据和匹配结果，生成 10 道定制面试题。
要求：
1. 每道题必须能验证真实经历，避免泛泛而谈。
2. 覆盖匹配能力、缺口能力和风险点。
3. 输出 JSON：{{"questions":[{{"question":"...", "competency":"...", "difficulty":"低/中/高", "rubric":"..."}}]}}

JD 岗位：{jd.get("role")}
JD 必须能力：{jd.get("must_have")}
候选人：{candidate.get("name")}
简历亮点：{candidate.get("highlights")}
风险点：{candidate.get("risks")}
匹配能力：{match.get("matched")}
缺口能力：{match.get("missing")}""",
    )
    if llm and isinstance(llm.get("questions"), list):
        questions = []
        for index, item in enumerate(llm["questions"], start=1):
            if not isinstance(item, dict):
                continue
            question = str(item.get("question", "")).strip()
            if not question:
                continue
            questions.append(
                {
                    "id": str(index),
                    "question": question[:500],
                    "competency": str(item.get("competency", "综合能力")).strip()[:80],
                    "difficulty": str(item.get("difficulty", "中")).strip()[:10],
                    "rubric": str(item.get("rubric", "答案需包含真实场景、个人动作、结果和复盘。")).strip()[:500],
                }
            )
        if len(questions) >= 10:
            return questions[:10]

    focus = list(dict.fromkeys(match["matched"] + match["missing"] + list(candidate["skills"].keys()) + list(QUESTION_BANK.keys())))
    questions = []
    for index, skill in enumerate(focus[:10], start=1):
        difficulty = "高" if index in (3, 6, 9) else "中" if index % 2 else "低"
        base = QUESTION_BANK.get(skill, "请结合你的经历说明该能力如何帮助岗位达成业务目标。")
        questions.append(
            {
                "id": str(index),
                "question": base,
                "competency": skill,
                "difficulty": difficulty,
                "rubric": "优秀答案需包含真实场景、候选人的具体动作、量化结果、失败复盘或下一步优化。",
            }
        )
    while len(questions) < 10:
        index = len(questions) + 1
        questions.append(
            {
                "id": str(index),
                "question": f"请围绕岗位“{jd['role']}”设计一个入职后 30 天可交付的 AI 改进方案，并说明里程碑。",
                "competency": "role_plan",
                "difficulty": "高" if index >= 9 else "中",
                "rubric": "优秀答案需包含业务目标、数据来源、工具链、风险控制、验收指标和复盘机制。",
            }
        )
    return questions[:10]


def generate_followups(candidate: dict[str, Any], match: dict[str, Any]) -> list[str]:
    llm = deepseek_json(
        "你是面试追问生成器。只基于输入信息生成追问，输出严格 JSON。",
        f"""请生成 3-5 个追问，用于澄清简历模糊点、风险点和 JD 缺口。
输出 JSON：{{"followups":["..."]}}

候选人：{candidate.get("name")}
简历亮点：{candidate.get("highlights")}
风险点：{candidate.get("risks")}
匹配能力：{match.get("matched")}
缺口能力：{match.get("missing")}""",
    )
    if llm:
        followups = coerce_string_list(llm.get("followups"), 5)
        if len(followups) >= 3:
            return followups[:5]

    followups = []
    for risk in candidate["risks"][:2]:
        followups.append(f"你在简历中提到“{risk[:42]}”，请补充具体背景、影响范围和改进计划。")
    for missing in match["missing"][:3]:
        followups.append(f"JD 对 {missing} 要求较高，请说明你是否有相关实践，若没有会如何在入职后 30 天补齐？")
    if len(followups) < 3:
        followups.extend(
            [
                "请选一个最能代表你的项目，说明你本人负责的关键决策，而不是团队整体成果。",
                "如果业务方给出的需求很模糊，你会如何澄清目标并定义验收指标？",
                "请讲一次 AI 输出不稳定或出错的经历，你如何发现、定位并修复？",
            ]
        )
    return followups[:5]


def build_report(jd_text: str, resume_items: list[tuple[str, str]], saved_files: list[str] = None) -> dict[str, Any]:
    jd = extract_requirements(jd_text)
    candidates = []
    for filename, text in resume_items:
        profile = extract_candidate_profile(text, filename)
        match = score_candidate(jd, profile)
        candidates.append(
            {
                "profile": profile,
                "match": match,
                "questions": generate_questions(jd, profile, match),
                "followups": generate_followups(profile, match),
            }
        )
    candidates.sort(key=lambda item: item["match"]["score"], reverse=True)
    report = {
        "id": uuid.uuid4().hex[:10],
        "jd": jd,
        "candidates": candidates,
        "summary": {
            "total": len(candidates),
            "advance": sum(1 for item in candidates if item["match"]["decision"] == "推进正式面试"),
            "review": sum(1 for item in candidates if item["match"]["decision"] == "进入人工复核"),
        },
        "saved_files": saved_files or [],
        "files_kept": None,
    }
    (REPORT_DIR / f"{report['id']}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def render_page(report: dict[str, Any] | None = None, message: str = "") -> bytes:
    report_html = render_report(report) if report else ""
    llm_status = f"DeepSeek: {'已启用' if LLM_ENABLED else '未配置'}"
    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{APP_TITLE}</title>
  <style>{CSS}</style>
</head>
<body>
  <header>
    <div>
      <p class="eyebrow">Native AI Recruiting MVP</p>
      <h1>AI 招聘助手</h1>
      <p class="sub">上传或粘贴 JD 与简历，自动完成解析、匹配打分、推进建议、面试题和追问生成。</p>
    </div>
    <div class="status">
      <span>场景 A</span>
      <strong>简历解析与试题生成</strong>
      <em>{html.escape(llm_status)}</em>
    </div>
  </header>

  <main>
    <section class="panel input-panel">
      <form method="post" action="/analyze" enctype="multipart/form-data" onsubmit="showLoading()">
        <div class="grid">
          <label>
            <span>JD 文本</span>
            <textarea name="jd_text" spellcheck="false">{html.escape(DEFAULT_JD)}</textarea>
          </label>
          <label>
            <span>简历文本（多份用 --- 分隔）</span>
            <textarea name="resume_text" spellcheck="false" placeholder="可粘贴一份或多份简历；多份之间用 --- 分隔。上传简历文件时这里可以留空。"></textarea>
          </label>
        </div>
        <label class="sample-toggle">
          <input type="checkbox" name="use_samples" value="1">
          没有上传或粘贴简历时，使用内置样例快速演示
        </label>
        <div class="upload-row">
          <label class="file">
            <span>上传 JD（txt/docx/pdf）</span>
            <input type="file" name="jd_file" accept=".txt,.docx,.pdf">
          </label>
          <label class="file">
            <span>上传简历（可多选）</span>
            <input type="file" name="resume_files" accept=".txt,.docx,.pdf" multiple>
          </label>
          <button type="submit">生成评估报告</button>
        </div>
      </form>
      {f'<p class="message">{html.escape(message)}</p>' if message else ''}
    </section>
    {report_html}
  </main>
  <div id="loading-overlay" class="hidden">
    <div class="spinner"></div>
    <div class="loading-text" id="loading-text">正在准备解析环境...</div>
    <div class="loading-subtext">基于大模型的分析可能需要 30 到 60 秒，请耐心等待。</div>
    <div class="progress-container"><div class="progress-bar" id="progress-bar"></div></div>
  </div>
  <script>
    function showLoading() {{
      document.getElementById('loading-overlay').classList.remove('hidden');
      const bar = document.getElementById('progress-bar');
      const text = document.getElementById('loading-text');
      const stages = [
          {{p: 15, t: "正在解析上传的文件内容...", delay: 500}},
          {{p: 35, t: "提取 JD 并进行核心能力匹配...", delay: 3000}},
          {{p: 65, t: "调用大模型深度分析简历中 (约需20-40秒)...", delay: 6000}},
          {{p: 85, t: "正在生成结构化面试题与追问...", delay: 18000}},
          {{p: 95, t: "排版并生成最终评估报告...", delay: 35000}}
      ];
      stages.forEach(s => {{
          setTimeout(() => {{
              bar.style.width = s.p + '%';
              text.innerText = s.t;
          }}, s.delay);
      }});
    }}
  </script>
</body>
</html>"""
    return page.encode("utf-8")


def render_report(report: dict[str, Any]) -> str:
    candidate_cards = []
    for item in report["candidates"]:
        profile = item["profile"]
        match = item["match"]
        questions = "".join(
            f"""<tr><td>{q['id']}</td><td>{html.escape(q['question'])}</td><td>{html.escape(q['competency'])}</td><td>{q['difficulty']}</td><td>{html.escape(q['rubric'])}</td></tr>"""
            for q in item["questions"]
        )
        reasons = "".join(f"<li>{html.escape(reason)}</li>" for reason in match["reasons"])
        highlights = "".join(f"<li>{html.escape(line)}</li>" for line in profile["highlights"])
        followups = "".join(f"<li>{html.escape(q)}</li>" for q in item["followups"])
        candidate_cards.append(
            f"""<article class="candidate">
  <div class="candidate-head">
    <div>
      <p class="eyebrow">{html.escape(profile['filename'])}</p>
      <h2>{html.escape(profile['name'])}</h2>
    </div>
    <div class="score"><strong>{match['score']}</strong><span>{match['decision']}</span></div>
  </div>
  <div class="two-col">
    <div>
      <h3>匹配理由</h3>
      <ul>{reasons}</ul>
    </div>
    <div>
      <h3>简历证据</h3>
      <ul>{highlights}</ul>
    </div>
  </div>
  <h3>面试追问</h3>
  <ol class="followups">{followups}</ol>
  <h3>定制面试题</h3>
  <div class="table-wrap">
    <table>
      <thead><tr><th>#</th><th>题目</th><th>考察点</th><th>难度</th><th>评分标准</th></tr></thead>
      <tbody>{questions}</tbody>
    </table>
  </div>
</article>"""
        )
    skills = ", ".join(report["jd"]["must_have"]) or "未识别"
    llm_badge = "DeepSeek 已参与生成" if report["jd"].get("llm_used") else ("DeepSeek 已配置，当前结果使用规则兜底" if LLM_ENABLED else "本地规则模式")

    cleanup_html = ""
    saved_files = report.get("saved_files", [])
    files_kept = report.get("files_kept")
    if saved_files and files_kept is None:
        cleanup_html = f"""
        <div class="cleanup-box" style="margin-top: 16px; background: #fff3cd; padding: 14px; border-radius: 8px; border: 1px solid #ffe69c;">
          <form method="post" action="/cleanup" style="display: flex; gap: 12px; align-items: center; justify-content: space-between; flex-wrap: wrap; margin: 0;">
             <input type="hidden" name="report_id" value="{report['id']}">
             <span style="color: #664d03; font-weight: bold; font-size: 14px;">⚡ 提示：系统为您暂存了 {len(saved_files)} 个源文件。是否将其永久保存至 data/uploads 文件夹？</span>
             <div style="display: flex; gap: 10px;">
                 <button type="submit" name="decision" value="keep" style="height: 36px; padding: 0 16px; background: #198754; font-size: 14px; border-radius: 4px;">是，保留</button>
                 <button type="submit" name="decision" value="delete" style="height: 36px; padding: 0 16px; background: #dc3545; font-size: 14px; border-radius: 4px;">否，清理</button>
             </div>
          </form>
        </div>"""
    elif files_kept is True:
        cleanup_html = f"""<div style="margin-top: 16px; font-size: 13px; color: #198754; font-weight: bold;">✔ 已确认将 {len(saved_files)} 个源文件保留在 uploads 文件夹中。</div>"""
    elif files_kept is False:
        cleanup_html = f"""<div style="margin-top: 16px; font-size: 13px; color: #dc3545; font-weight: bold;">✔ 已清理本次解析产生的 {len(saved_files)} 个源文件。</div>"""

    return f"""<section class="report">
  <div class="report-head">
    <div>
      <p class="eyebrow">Report #{report['id']}</p>
      <h2>{html.escape(report['jd']['role'])}</h2>
      <p>识别关键能力：{html.escape(skills)}</p>
      <p class="llm-badge">{html.escape(llm_badge)}</p>
      {cleanup_html}
    </div>
    <div class="metrics">
      <span><b>{report['summary']['total']}</b>候选人</span>
      <span><b>{report['summary']['advance']}</b>推进</span>
      <span><b>{report['summary']['review']}</b>复核</span>
    </div>
  </div>
  {''.join(candidate_cards)}
</section>"""


class RecruitingHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/?"):
            self.respond_html(render_page())
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path == "/cleanup":
            length = int(self.headers.get("content-length", "0"))
            body = self.rfile.read(length).decode("utf-8")
            params = urllib.parse.parse_qs(body)
            report_id = params.get("report_id", [""])[0]
            decision = params.get("decision", [""])[0]
            
            report_path = REPORT_DIR / f"{report_id}.json"
            if not report_path.exists():
                self.respond_html(render_page(message="找不到对应的报告记录。"))
                return
                
            report = json.loads(report_path.read_text(encoding="utf-8"))
            saved_files = report.get("saved_files", [])
            
            if decision == "delete":
                for fname in saved_files:
                    fpath = UPLOAD_DIR / fname
                    fpath.unlink(missing_ok=True)
                report["files_kept"] = False
                msg = f"操作成功：已彻底清理 {len(saved_files)} 个上传文件。"
            else:
                report["files_kept"] = True
                msg = f"操作成功：已保留 {len(saved_files)} 个上传文件。"
                
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            self.respond_html(render_page(report=report, message=msg))
            return

        if self.path != "/analyze":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length)
        fields, files = parse_multipart(self.headers.get("content-type", ""), body)

        jd_text = fields.get("jd_text", "").strip()
        resume_items = split_resume_text(fields.get("resume_text", ""))
        warnings: list[str] = []
        saved_files: list[str] = []

        for file in files:
            if not file.data:
                continue
            target_name = f"{uuid.uuid4().hex}_{file.filename}"
            target = UPLOAD_DIR / target_name
            target.write_bytes(file.data)
            saved_files.append(target_name)
            extracted = text_from_upload(file).strip()
            if not extracted:
                warnings.append(f"{file.filename} 未解析出可用文本；如果是扫描版 PDF，请先转成可复制文本的 PDF、DOCX 或 TXT。")
                continue
            if file.field_name == "jd_file" or (
                file.filename.lower().endswith((".txt", ".docx", ".pdf")) and "jd" in file.filename.lower()
            ):
                jd_text = extracted
            else:
                resume_items.append((file.filename, extracted))

        if not resume_items and fields.get("use_samples") == "1":
            resume_items = [(item["name"], item["text"]) for item in SAMPLE_RESUMES]

        if not jd_text:
            self.respond_html(render_page(message="请提供 JD 文本或上传 JD 文件。"))
            return
        if not resume_items:
            detail = " ".join(warnings)
            self.respond_html(render_page(message=f"请提供至少一份简历文本或上传简历文件。{detail}"))
            return

        report = build_report(jd_text, resume_items, saved_files)
        self.respond_html(render_page(report=report, message=" ".join(warnings)))

    def respond_html(self, content: bytes) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format % args}")


def split_resume_text(text: str) -> list[tuple[str, str]]:
    blocks = [block.strip() for block in re.split(r"\n\s*---+\s*\n", text) if block.strip()]
    return [(f"粘贴简历_{index}.txt", block) for index, block in enumerate(blocks, start=1)]


CSS = """
:root {
  color-scheme: light;
  --bg: #f4f6f8;
  --ink: #16202a;
  --muted: #5f6c7a;
  --line: #d8dee6;
  --panel: #ffffff;
  --brand: #0f7b6c;
  --accent: #b8324a;
  --soft: #e7f3f0;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
  background: var(--bg);
  color: var(--ink);
}
header {
  min-height: 260px;
  padding: 44px clamp(20px, 5vw, 72px);
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  background:
    linear-gradient(120deg, rgba(15, 123, 108, .94), rgba(22, 32, 42, .92)),
    url("https://images.unsplash.com/photo-1551836022-d5d88e9218df?auto=format&fit=crop&w=1800&q=80");
  background-size: cover;
  background-position: center;
  color: #fff;
}
h1, h2, h3, p { margin: 0; }
h1 { font-size: 42px; line-height: 1.1; margin-top: 8px; }
h2 { font-size: 24px; line-height: 1.25; }
h3 { font-size: 16px; margin: 20px 0 10px; }
.sub { max-width: 720px; margin-top: 14px; color: rgba(255,255,255,.84); font-size: 17px; }
.eyebrow { text-transform: uppercase; letter-spacing: 0; font-size: 12px; color: var(--muted); }
header .eyebrow { color: rgba(255,255,255,.72); }
.status {
  min-width: 190px;
  padding: 16px;
  border: 1px solid rgba(255,255,255,.28);
  background: rgba(255,255,255,.12);
  border-radius: 8px;
}
.status span, .status strong { display: block; }
.status strong { margin-top: 6px; }
.status em {
  display: block;
  margin-top: 10px;
  font-style: normal;
  color: rgba(255,255,255,.78);
  font-size: 13px;
}
main { max-width: 1240px; margin: -34px auto 56px; padding: 0 20px; }
.panel, .candidate, .report {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: 0 16px 40px rgba(20, 32, 42, .08);
}
.input-panel { padding: 22px; }
.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}
label span { display: block; font-weight: 700; margin-bottom: 8px; }
textarea {
  width: 100%;
  min-height: 260px;
  resize: vertical;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 14px;
  font: 14px/1.55 Consolas, "Microsoft YaHei", monospace;
  color: var(--ink);
}
.upload-row {
  margin-top: 18px;
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  align-items: end;
  gap: 14px;
}
.file {
  padding: 12px;
  border: 1px dashed #b9c3ce;
  border-radius: 6px;
  background: #fafbfc;
}
.sample-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  color: var(--muted);
  font-weight: 600;
}
.sample-toggle input { width: 16px; height: 16px; }
input[type=file] { width: 100%; }
button {
  height: 52px;
  border: 0;
  border-radius: 6px;
  padding: 0 22px;
  background: var(--brand);
  color: #fff;
  font-weight: 700;
  cursor: pointer;
}
.message { margin-top: 12px; color: var(--accent); }
.llm-badge { margin-top: 8px; color: var(--brand); font-weight: 700; }
.report { margin-top: 22px; padding: 22px; }
.report-head, .candidate-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  border-bottom: 1px solid var(--line);
  padding-bottom: 18px;
}
.metrics { display: flex; gap: 10px; flex-wrap: wrap; }
.metrics span, .score {
  background: var(--soft);
  border: 1px solid #c6e2dc;
  border-radius: 8px;
  padding: 10px 12px;
  min-width: 92px;
  text-align: center;
}
.metrics b, .score strong { display: block; font-size: 28px; color: var(--brand); }
.score span { display: block; margin-top: 4px; color: var(--muted); font-size: 13px; }
.candidate { margin-top: 18px; padding: 20px; box-shadow: none; }
.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 22px;
}
ul, ol { margin: 0; padding-left: 20px; color: var(--muted); line-height: 1.6; }
.followups li { margin-bottom: 6px; }
.table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; }
table { width: 100%; min-width: 900px; border-collapse: collapse; font-size: 14px; }
th, td { padding: 11px 12px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { background: #f1f4f7; color: #33404d; }
tr:last-child td { border-bottom: 0; }
@media (max-width: 820px) {
  header { display: block; min-height: 300px; }
  .status { margin-top: 24px; }
  .grid, .upload-row, .two-col { grid-template-columns: 1fr; }
  h1 { font-size: 34px; }
  main { margin-top: -24px; }
}
#loading-overlay {
  position: fixed; top: 0; left: 0; width: 100%; height: 100%;
  background: rgba(255, 255, 255, 0.85); backdrop-filter: blur(4px);
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  z-index: 9999;
}
#loading-overlay.hidden { display: none; }
.spinner {
  width: 48px; height: 48px; border: 4px solid var(--line);
  border-top-color: var(--brand); border-radius: 50%;
  animation: spin 1s linear infinite; margin-bottom: 20px;
}
@keyframes spin { 100% { transform: rotate(360deg); } }
.progress-container {
  width: 320px; height: 8px; background: var(--line);
  border-radius: 4px; overflow: hidden; margin-top: 15px;
}
.progress-bar { width: 0%; height: 100%; background: var(--brand); transition: width 0.5s ease; }
.loading-text { font-size: 16px; font-weight: bold; color: var(--ink); margin-bottom: 8px; }
.loading-subtext { font-size: 13px; color: var(--muted); }
"""


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), RecruitingHandler)
    print(f"{APP_TITLE} running at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
