"""小说配音服务：角色分析 / 小说拆解 / 多音色分批合成与拼接。

设计口径见 docs/64-小说配音设计与实现.md。

三段能力：
  analyze_characters  原文 → 角色表（LLM 优先，失败回退规则）+ 自动音色分配
  split_script        原文 + 角色表 → 分段表（规则切句 + 规则判说话人，LLM 只做消歧）
  synthesize          分段表 + 音色映射 → 按 (mode, voice) 分组分批合成 → 拼接整轨

性能关键：qwen-tts.exe 支持 --stream-by-line + -o -，一次进程可产出多段 WAV，
同音色段落合批后模型只加载一次（10 万字小说从"每段一次加载"降到"每批一次"）。
"""

from __future__ import annotations

import array
import datetime
import json
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .. import config

_PROJECT_ROOT = config.PROJECT_ROOT
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ---------------------------------------------------------------- 常量

MAX_SEGMENT_CHARS = 300
DEFAULT_SEGMENT_CHARS = 80

# 预设音色池（CustomVoice 内置）
SPEAKER_POOL_FEMALE = ["ono_anna", "serena", "vivian", "sohee"]
SPEAKER_POOL_MALE = ["uncle_fu", "ryan", "aiden", "eric", "dylan"]
SPEAKER_POOL_ANY = SPEAKER_POOL_FEMALE + SPEAKER_POOL_MALE
NARRATOR_SPEAKER = "ono_anna"

QUOTE_PAIRS = [("“", "”"), ("「", "」"), ("『", "』"), ('"', '"'), ("‘", "’")]

# 说话动词（用于「某某说：」类归属判断）
SPEECH_VERBS = (
    "说道|说着|说|道|问道|问|答道|答|喊道|喊|叫道|叫|笑道|笑|叹道|叹|吼道|吼|"
    "怒道|低声道|低声|轻声道|轻声|冷冷地说|冷冷道|喃喃道|喃喃|嘀咕|惊呼|大喊|"
    "小声|开口|回应|插话|补充|接着|继续说|回答"
)

_STOP_NAMES = {"他们", "她们", "我们", "你们", "众人", "有人", "大家", "旁人", "对方", "那人", "这"}

# 章节/场景切换标点占位（用于估算停顿）
_PUNCT_END = "。！？!?…"

LLM_TIMEOUT_SEC = 240

# ---------------------------------------------------------------- 通用小工具


def _now_stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _clean_text(text: str) -> str:
    """合成用文本清洗：去控制字符、压缩空白（--stream-by-line 依赖换行分段）。"""
    t = (text or "").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _char_count(text: str) -> int:
    """有效字数（去掉空白）。"""
    return len(re.sub(r"\s", "", text or ""))


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _normalize_gender(g: Any) -> str:
    s = str(g or "").strip().lower()
    if s in {"female", "f", "女", "女性", "女子", "girl", "woman"}:
        return "female"
    if s in {"male", "m", "男", "男性", "男子", "boy", "man"}:
        return "male"
    return "unknown"


# ---------------------------------------------------------------- LLM 调用


def _extract_json(raw: str) -> Optional[Any]:
    """从模型输出里抠出第一个平衡的 JSON 对象/数组。"""
    if not raw:
        return None
    s = raw.strip()
    # 去掉 markdown 代码块围栏
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    for opener, closer in (("{", "}"), ("[", "]")):
        start = s.find(opener)
        if start < 0:
            continue
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(s[start : i + 1])
                    except Exception:  # noqa: BLE001
                        break
    return None


def _llm_json(system: str, user: str, *, max_token: int = 1600, temperature: float = 0.3) -> Optional[Any]:
    """单次 LLM 调用并解析 JSON；超时/异常返回 None（调用方负责降级）。"""
    from utils import guff_util

    prompt = (
        f"{system}\n\n"
        f"用户输入：\n{user}\n\n"
        "只输出 JSON，不要解释，不要 markdown 代码块，不要复述规则。"
    )
    box: Dict[str, Any] = {}

    def _run() -> None:
        try:
            box["raw"] = guff_util.run_llama_cpp(
                max_token=max_token, prompt=prompt, reasoning=False, temperature=temperature
            )
        except Exception as exc:  # noqa: BLE001
            box["err"] = str(exc)

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(LLM_TIMEOUT_SEC)
    if th.is_alive():
        return None
    if "err" in box:
        return None
    return _extract_json(str(box.get("raw") or ""))


# ---------------------------------------------------------------- 角色分析

_ANALYZE_SYSTEM = """你是中文小说的配音角色分析师。阅读给定正文，抽取有台词或明确行动的主要人物。
规则：
1. 只抽取真正的人物（人名、称呼），不要抽取地名、物品、组织。
2. aliases 填同一人物在文中出现过的其它称呼（如「晚晚」「林姑娘」），没有就给空数组。
3. gender 只能是 female / male / unknown；age 用简短中文词（少年/青年/中年/老年/孩童/不详）。
4. persona 用一句话描述其说话气质（音色倾向、语速、情绪基调），便于生成配音音色，不超过 40 字。
5. 旁白/叙述者也要单独给一个角色，name 固定为「旁白」，narrator 为 true。
6. 按出场重要性排序，最多 12 个。

输出 JSON：{"characters":[{"name":"","aliases":[],"gender":"female|male|unknown","age":"","persona":"","narrator":false}]}"""


def _rule_characters(text: str, limit: int = 8) -> List[Dict[str, Any]]:
    """规则兜底：靠「X说/道/问」与「X：」与引号前后人名 统计高频人物。"""
    freq: Dict[str, int] = {}
    pat_verb = re.compile(rf"([\u4e00-\u9fa5]{{2,4}})\s*(?:{SPEECH_VERBS})")
    pat_colon = re.compile(r"([\u4e00-\u9fa5]{2,4})\s*[：:]\s*[“「『\"]")
    pat_after = re.compile(rf"[”」』\"]\s*([\u4e00-\u9fa5]{{2,4}})\s*(?:{SPEECH_VERBS})")
    for pat in (pat_verb, pat_colon, pat_after):
        for m in pat.finditer(text):
            name = (m.group(1) or "").strip()
            if len(name) < 2 or name in _STOP_NAMES:
                continue
            if name.endswith(("的", "了", "着", "地", "得")):
                continue
            freq[name] = freq.get(name, 0) + 1
    ordered = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    chars = [
        {
            "name": name,
            "aliases": [],
            "gender": "unknown",
            "age": "不详",
            "persona": "语速自然，情绪克制",
            "narrator": False,
        }
        for name, _ in ordered
    ]
    return chars


def _assign_voices(chars: List[Dict[str, Any]], strategy: str, lang: str) -> None:
    """给角色分配音色：避免同书内重复；旁白固定默认女声。"""
    female_used: List[str] = []
    male_used: List[str] = []
    any_used: List[str] = []

    def pick(pool: List[str], used: List[str]) -> str:
        for sp in pool:
            if sp not in used:
                used.append(sp)
                return sp
        # 池子用尽：轮转复用
        sp = pool[len(used) % len(pool)]
        used.append(sp)
        return sp

    female_idx = 0
    for i, c in enumerate(chars):
        if c.get("narrator"):
            c["voice"] = {"mode": "preset", "speaker": NARRATOR_SPEAKER, "instruct": "", "voice_id": "", "lang": lang}
            # 旁白占用的音色要登记，避免角色与旁白撞音色
            for used in (female_used, any_used):
                if NARRATOR_SPEAKER not in used:
                    used.append(NARRATOR_SPEAKER)
            continue
        gender = _normalize_gender(c.get("gender"))
        if strategy == "design":
            c["voice"] = {
                "mode": "design",
                "speaker": None,
                "instruct": _persona_to_instruct(c, gender),
                "voice_id": "",
                "lang": lang,
            }
            continue
        if gender == "female":
            speaker = pick(SPEAKER_POOL_FEMALE, female_used)
            female_idx += 1
        elif gender == "male":
            speaker = pick(SPEAKER_POOL_MALE, male_used)
        else:
            speaker = pick(SPEAKER_POOL_ANY, any_used)
        c["voice"] = {"mode": "preset", "speaker": speaker, "instruct": "", "voice_id": "", "lang": lang}


def _persona_to_instruct(c: Dict[str, Any], gender: str) -> str:
    gender_cn = {"female": "女性", "male": "男性"}.get(gender, "中性")
    age = str(c.get("age") or "").strip() or "青年"
    persona = str(c.get("persona") or "").strip() or "语气自然"
    return f"{age}{gender_cn}声音，{persona}，吐字清晰，适合有声书朗读"


_NARRATOR_NAMES = {"旁白", "叙述者", "叙述", "画外音", "narrator", "narration"}


def _normalize_characters(raw: List[Any], lang: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(raw or []):
        if not isinstance(item, dict):
            continue
        name = re.sub(r"\s+", "", str(item.get("name") or ""))
        if not name:
            continue
        # 叙述者归一：LLM 常把旁白写成 旁白/叙述者/画外音 多个条目
        narr = bool(item.get("narrator")) or name.lower() in _NARRATOR_NAMES or name in _NARRATOR_NAMES
        if narr:
            name = "旁白"
        if name in seen:
            continue
        seen.add(name)
        aliases = item.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [a for a in re.split(r"[,，、/\s]+", aliases) if a]
        out.append(
            {
                "id": f"c{i + 1}",
                "name": name[:20],
                "aliases": [str(a)[:20] for a in aliases if str(a).strip()][:6],
                "gender": _normalize_gender(item.get("gender")),
                "age": str(item.get("age") or "不详")[:10],
                "persona": str(item.get("persona") or "")[:80],
                "narrator": narr,
            }
        )
    if not any(c["narrator"] for c in out):
        out.insert(
            0,
            {
                "id": "c0",
                "name": "旁白",
                "aliases": [],
                "gender": "unknown",
                "age": "不详",
                "persona": "沉稳清晰，叙述感强，语速中等",
                "narrator": True,
            },
        )
    return out


def analyze_characters(
    text: str,
    *,
    max_chars: int = 6000,
    temperature: float = 0.4,
    character_hint: int = 6,
    include_narrator: bool = True,
    voice_strategy: str = "preset",
    lang: str = "chinese",
) -> Dict[str, Any]:
    """角色分析：LLM 优先，失败回退规则。"""
    src = (text or "").strip()
    warnings: List[str] = []
    if len(src) < 20:
        raise ValueError("正文太短（至少 20 字）")
    sample = src
    if len(src) > max_chars:
        sample = src[:max_chars]
        warnings.append(f"正文 {len(src)} 字，仅取前 {max_chars} 字做角色分析")

    hint_line = f"人物数量约 {character_hint} 个（可多可少）。" if character_hint else "人物数量自适应。"
    user = f"{hint_line}\n\n【正文】\n{sample}"
    parsed = _llm_json(_ANALYZE_SYSTEM, user, max_token=1600, temperature=temperature)
    chars_raw: List[Any] = []
    used_llm = False
    if isinstance(parsed, dict):
        chars_raw = parsed.get("characters") or []
    elif isinstance(parsed, list):
        chars_raw = parsed
    if chars_raw:
        used_llm = True
    else:
        warnings.append("角色分析 LLM 不可用或输出无法解析，已回退规则识别（建议手动补充角色）")
        chars_raw = _rule_characters(sample, limit=character_hint or 8)

    chars = _normalize_characters(chars_raw, lang)
    if not include_narrator:
        chars = [c for c in chars if not c["narrator"]]
        if not chars:
            chars = _normalize_characters(chars_raw, lang)

    strategy = voice_strategy if voice_strategy in {"preset", "design"} else "preset"
    _assign_voices(chars, strategy, lang)

    return {
        "characters": chars,
        "stats": {
            "source_chars": len(src),
            "analyzed_chars": len(sample),
            "character_count": len(chars),
            "used_llm": used_llm,
        },
        "warnings": warnings,
    }


# ---------------------------------------------------------------- 小说拆解


def _split_by_punct(text: str, chars: str) -> List[str]:
    """按给定标点集合切句，保留标点。"""
    if not text:
        return []
    pat = "([" + re.escape(chars) + "])"
    parts = re.split(pat, text)
    out: List[str] = []
    buf = ""
    for p in parts:
        if not p:
            continue
        buf += p
        if re.fullmatch(pat, p) and p.strip():
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


def _pack_to_limit(pieces: List[str], limit: int) -> List[str]:
    """把短句打包到不超过 limit 的块，超长单句再按逗号切。"""
    out: List[str] = []
    buf = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if _char_count(piece) > limit:
            if buf:
                out.append(buf)
                buf = ""
            subs = _split_by_punct(piece, "，、；：,;")
            tmp = ""
            for s in subs:
                if _char_count(tmp + s) <= limit or not tmp:
                    tmp += s
                else:
                    out.append(tmp)
                    tmp = s
            if tmp:
                out.append(tmp)
            continue
        if _char_count(buf + piece) <= limit:
            buf += piece
        else:
            if buf:
                out.append(buf)
            buf = piece
    if buf:
        out.append(buf)
    return out


_QUOTE_OPEN = "“「『‘"
_QUOTE_CLOSE = "”」』’"


def _split_aware(text: str, stops: str) -> List[str]:
    """按 stops 切句，但引号内的标点不切（保护“……”结构完整）。"""
    out: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in text or "":
        buf.append(ch)
        if ch in _QUOTE_OPEN:
            depth += 1
        elif ch in _QUOTE_CLOSE:
            depth = max(0, depth - 1)
        elif ch == '"':
            depth = 1 if depth == 0 else 0
        elif ch in stops and depth == 0:
            seg = "".join(buf).strip()
            if seg:
                out.append(seg)
            buf = []
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def _split_clauses(text: str, unit: str, max_chars: int) -> List[str]:
    src = (text or "").replace("\r\n", "\n")
    if unit == "paragraph":
        raw = [p.strip() for p in re.split(r"\n+", src) if p.strip()]
        return [c for p in raw for c in _pack_to_limit(_split_aware(p, "。！？!?…"), max_chars)]
    if unit == "clause":
        return _pack_to_limit(_split_aware(src, "。！？!?…；;，,"), max_chars)
    # sentence（默认）
    sentences: List[str] = []
    for para in re.split(r"\n+", src):
        sentences.extend(_split_aware(para, "。！？!?…"))
    return _pack_to_limit(sentences, max_chars)


def _split_quotes(clause: str) -> List[Tuple[str, str]]:
    """把一句拆成 [(kind, text)]：before/inside/after 交替出现。"""
    pat = re.compile(r"[“「『\"‘](.+?)[”」』\"’]")
    parts: List[Tuple[str, str]] = []
    pos = 0
    for m in pat.finditer(clause):
        before = clause[pos : m.start()].strip()
        if before:
            parts.append(("narration", before))
        inside = (m.group(1) or "").strip()
        if inside:
            parts.append(("dialogue", inside))
        pos = m.end()
    tail = clause[pos:].strip()
    if tail:
        parts.append(("narration", tail))
    if not parts:
        parts.append(("narration", clause.strip()))
    return parts


_ACTION_VERBS = "瞪看笑点摇皱撇冷哼叹骂咧扬转怔愣盯侧低抬咬攥捂叹"


def _name_hit(
    text: str, chars: List[Dict[str, Any]], verbs: Optional[str] = None, window: int = 10
) -> Optional[str]:
    """在 text 里定位最靠后、且其后紧跟 verbs 的角色 id；无人物名返回 None。"""
    if not text:
        return None
    hits: List[Tuple[int, int, str]] = []
    for c in chars:
        if c.get("narrator"):
            continue
        names = [c.get("name") or ""] + list(c.get("aliases") or [])
        for n in names:
            n = (n or "").strip()
            if len(n) < 2 or n in _STOP_NAMES:
                continue
            for m in re.finditer(re.escape(n), text):
                after = text[m.end() : m.end() + window]
                strong = 1 if (verbs and re.search(verbs, after)) else 0
                hits.append((strong, m.end(), c["id"]))
    if not hits:
        return None
    hits.sort(key=lambda x: (x[0], x[1]))
    return hits[-1][2]


def split_script(
    text: str,
    characters: List[Dict[str, Any]],
    *,
    unit: str = "sentence",
    max_chars: int = DEFAULT_SEGMENT_CHARS,
    keep_quotes: bool = False,
    drop_narration: bool = False,
    merge_same_speaker: bool = True,
) -> Dict[str, Any]:
    """规则优先的拆解：切句 → 判类型 → 判说话人 → 合并。"""
    src = (text or "").strip()
    if len(src) < 10:
        raise ValueError("正文太短（至少 10 字）")
    chars = [c for c in (characters or []) if isinstance(c, dict)]
    if not chars:
        raise ValueError("角色表为空，请先完成角色分析")
    narrator = next((c["id"] for c in chars if c.get("narrator")), chars[0]["id"])
    chars_by_id = {c["id"]: c for c in chars}

    limit = int(_clamp(max_chars, 20, MAX_SEGMENT_CHARS))
    clauses = _split_clauses(src, unit if unit in {"sentence", "clause", "paragraph"} else "sentence", limit)

    raw_segments: List[Dict[str, Any]] = []
    warnings: List[str] = []
    prev_speaker: Optional[str] = None
    pending: Optional[str] = None  # narration 里「某某道：」推荐的下一句说话人
    unmatched = 0

    for clause in clauses:
        parts = _split_quotes(clause) if re.search(r"[“「『\"‘]", clause) else [("narration", clause)]
        for kind, piece in parts:
            piece = piece.strip()
            if not piece:
                continue
            prov = False
            if kind == "narration":
                piece = re.sub(r"[：:]\s*$", "", piece).strip()
                if not piece:
                    continue
                head = piece[:16]
                who = (
                    _name_hit(head, chars, SPEECH_VERBS, 8)
                    or _name_hit(head, chars, SPEECH_VERBS, 16)
                    or _name_hit(head, chars, None, 16)
                )
                # 后置 tag：紧跟随一条「归属待定」的对话，且这里提到另一角色 → 回改上一条
                if raw_segments and raw_segments[-1]["kind"] == "dialogue" and raw_segments[-1].get("_prov"):
                    actor = who or _name_hit(head, chars, _ACTION_VERBS, 8)
                    if actor and actor != raw_segments[-1]["speaker"]:
                        raw_segments[-1]["speaker"] = actor
                        raw_segments[-1]["_prov"] = False
                        if unmatched:
                            unmatched -= 1
                        prev_speaker = actor
                        pending = actor
                elif who:
                    pending = who
                speaker = narrator
            else:
                matched = bool(pending or prev_speaker)
                speaker = pending or prev_speaker or narrator
                if not matched:
                    unmatched += 1
                prov = not pending
                pending = None
                prev_speaker = speaker
            if not keep_quotes:
                piece = piece.replace("“", "").replace("”", "").replace("「", "").replace("」", "")
                piece = piece.replace("『", "").replace("』", "")
            piece = piece.strip()
            if not piece:
                continue
            raw_segments.append(
                {
                    "speaker": speaker,
                    "text": piece,
                    "kind": kind,
                    "emotion": "",
                    "pause_after_ms": None,
                    "chars": _char_count(piece),
                    "_prov": prov,
                }
            )

    if drop_narration:
        raw_segments = [s for s in raw_segments if s["kind"] == "dialogue"]

    if merge_same_speaker:
        merged: List[Dict[str, Any]] = []
        for seg in raw_segments:
            if (
                merged
                and merged[-1]["speaker"] == seg["speaker"]
                and merged[-1]["kind"] == seg["kind"]
                and merged[-1]["chars"] + seg["chars"] <= limit
                and not re.search(r"[。！？!?…]$", merged[-1]["text"])
            ):
                merged[-1]["text"] = merged[-1]["text"] + seg["text"]
                merged[-1]["chars"] = _char_count(merged[-1]["text"])
            else:
                merged.append(seg)
        raw_segments = merged

    segments: List[Dict[str, Any]] = []
    for i, seg in enumerate(raw_segments):
        seg.pop("_prov", None)
        seg["id"] = f"s{i + 1:04d}"
        if seg["speaker"] not in chars_by_id:
            seg["speaker"] = narrator
        segments.append(seg)

    if unmatched:
        warnings.append(f"{unmatched} 段对话未能确定说话人，已归入旁白，请手动修正")

    per_char: Dict[str, int] = {}
    for seg in segments:
        per_char[seg["speaker"]] = per_char.get(seg["speaker"], 0) + 1
    distribution = [
        {
            "id": cid,
            "name": (chars_by_id.get(cid) or {}).get("name", cid),
            "segments": per_char.get(cid, 0),
        }
        for cid in per_char
    ]

    return {
        "segments": segments,
        "stats": {
            "segment_count": len(segments),
            "total_chars": sum(s["chars"] for s in segments),
            "dialogue_count": sum(1 for s in segments if s["kind"] == "dialogue"),
            "narration_count": sum(1 for s in segments if s["kind"] == "narration"),
            "max_chars": limit,
            "distribution": distribution,
        },
        "warnings": warnings,
    }


# ---------------------------------------------------------------- 流式合成


class NovelError(Exception):
    """小说配音合成失败。"""


def _tts_cmd(params: Dict[str, Any]) -> List[str]:
    """按 mode 组装 qwen-tts 命令（--stream-by-line 流式多段）。"""
    mode = params["mode"]
    block = config.TTS_MODELS.get(mode) or {}
    model = block.get("model")
    codec = block.get("codec")
    if not model or not Path(model).is_file():
        raise NovelError(f"TTS 模型文件不存在（{mode}）: {model}")
    if not codec or not Path(codec).is_file():
        raise NovelError(f"Codec 模型文件不存在: {codec}")

    cmd = [
        str(config.TTS_EXE),
        "--model", str(model),
        "--codec", str(codec),
        "--lang", str(params.get("lang") or "chinese"),
        "--temp", str(params.get("temp", 0.7)),
        "--top-k", str(params.get("top_k", 50)),
        "--top-p", str(params.get("top_p", 1.0)),
        "--rep-pen", str(params.get("rep_pen", 1.05)),
        "--stream-by-line",
        "-o", "-",
    ]
    seed = params.get("seed")
    if seed is not None and str(seed) != "" and int(seed) >= 0:
        cmd += ["--seed", str(int(seed))]
    if mode == "preset":
        cmd += ["--speaker", str(params.get("speaker"))]
    elif mode == "design":
        cmd += ["--instruct", str(params.get("instruct"))]
    elif mode == "clone":
        cmd += ["--ref-wav", str(params.get("ref_wav"))]
        ref_text = params.get("ref_text")
        if ref_text:
            cmd += ["--ref-text", str(ref_text)]
    return cmd


def _parse_wav_block(block: bytes) -> Optional[Tuple[Tuple[int, int, int], bytes]]:
    """解析流式 WAV 块（size 字段是 0x7FFFFFFF 占位，按实际长度取 data）。"""
    if not block.startswith(b"RIFF") or block[8:12] != b"WAVE":
        return None
    channels = rate = bits = 0
    data_start = -1
    data_len = -1
    pos = 12
    while pos + 8 <= len(block):
        cid = block[pos : pos + 4]
        size = int.from_bytes(block[pos + 4 : pos + 8], "little")
        body = pos + 8
        if cid == b"fmt " and body + 16 <= len(block):
            channels = int.from_bytes(block[body + 2 : body + 4], "little")
            rate = int.from_bytes(block[body + 4 : body + 8], "little")
            bits = int.from_bytes(block[body + 14 : body + 16], "little")
        elif cid == b"data":
            data_start = body
            remaining = len(block) - body
            data_len = remaining if size >= 0x7FFFFFFF else min(size, remaining)
            break
        if size >= 0x7FFFFFFF:
            break
        pos = body + size + (size & 1)
    if not channels or not rate or not bits or data_start < 0:
        return None
    return (channels, rate, bits), block[data_start : data_start + data_len]


_LOG_LINE_RE = re.compile(rb"\[[\x20-\x7e\r\n\t]{4,600}?\r?\n")


def _trim_tail_log(pcm: bytes) -> bytes:
    """去掉 PCM 尾部被切断的日志残片（正常流程不会出现，属防御）。"""
    tail = pcm[-768:]
    run = 0
    cut = -1
    for i in range(len(tail) - 1, -1, -1):
        b = tail[i]
        if 0x20 <= b <= 0x7E or b in (9, 10, 13):
            run += 1
        else:
            if run >= 6:
                cut = i + 1
                break
            run = 0
    if cut >= 0:
        return pcm[: len(pcm) - len(tail) + cut]
    return pcm


def _clean_pcm(pcm: bytes, block_align: int) -> bytes:
    """剔除混入 PCM 的日志文本，并按帧对齐，避免半帧造成爆音。"""
    if b"[" in pcm:
        pcm = _LOG_LINE_RE.sub(b"", pcm)
    pcm = _trim_tail_log(pcm)
    if block_align > 1:
        pcm = pcm[: len(pcm) - len(pcm) % block_align]
    return pcm


def _trim_edge_silence(pcm: bytes, fmt: Tuple[int, int, int]) -> bytes:
    """裁掉块首尾的低幅残留。

    CLI 的 --stream-by-line 偶发在某行音频前（或后）附带一段极弱底噪：
    能量只有正常语音的十分之一左右、听感几乎无声，但会把该段时长拉长数倍。
    这里按 20 ms 窗求 RMS，以 90 分位能量为基准取阈值，只裁首尾，不动中段停顿。
    """
    channels, rate, bits = fmt
    if bits != 16 or channels != 1 or not rate:
        return pcm
    cnt = len(pcm) // 2
    if cnt < rate // 4:  # 短于 0.25 s 不动
        return pcm
    samples = array.array("h")
    samples.frombytes(pcm[: cnt * 2])
    win = max(1, int(rate * 0.02))
    nwin = len(samples) // win
    if nwin < 8:
        return pcm
    rms = []
    for k in range(nwin):
        seg = samples[k * win : (k + 1) * win]
        rms.append((sum(x * x for x in seg) / win) ** 0.5)
    ref = sorted(rms)[int(nwin * 0.9)] or 1.0
    thr = max(250.0, ref * 0.10)

    start = -1
    for k in range(nwin - 2):
        if rms[k] > thr and rms[k + 1] > thr and rms[k + 2] > thr:
            start = k
            break
    if start < 0:
        return pcm
    end = nwin
    for k in range(nwin - 1, 1, -1):
        if rms[k] > thr and rms[k - 1] > thr and rms[k - 2] > thr:
            end = k + 1
            break

    s = max(0, start * win - int(rate * 0.15))
    e = min(len(samples), end * win + int(rate * 0.25))
    if e - s < rate // 4 or (s == 0 and e >= len(samples)):
        return pcm
    return samples[s:e].tobytes()


def _write_wav(path: Path, fmt: Tuple[int, int, int], pcm: bytes) -> None:
    channels, rate, bits = fmt
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(max(1, bits // 8))
        w.setframerate(rate)
        w.writeframes(pcm)


def _stream_synthesize(
    task,
    cmd: List[str],
    lines: List[str],
    out_paths: List[Path],
    *,
    timeout_sec: int,
    log_file: Path,
    log_fh,
) -> int:
    """一次进程内按行合成多段：读 stdout 流 → 切 RIFF → 逐段落盘。返回产出段数。"""
    from ..task_manager import TaskCancelled
    from .tts_service import _env_with_tts_path

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        # 必须独立管道：CLI 的进度日志若混入 stdout，会被当成 PCM 写进 wav（刺耳噪音）
        stderr=subprocess.PIPE,
        cwd=str(config.TTS_ROOT),
        env=_env_with_tts_path(),
        bufsize=0,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    try:
        proc.stdin.write("\n".join(lines).encode("utf-8"))
        proc.stdin.close()
    except Exception:  # noqa: BLE001
        pass

    def _log_reader() -> None:
        try:
            for line in iter(proc.stderr.readline, b""):  # type: ignore[union-attr]
                text = line.decode("utf-8", "replace").rstrip()
                if not text:
                    continue
                try:
                    log_fh.write(text + "\n")
                    log_fh.flush()
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_log_reader, daemon=True).start()

    q: "queue.Queue[Optional[bytes]]" = queue.Queue()

    def _reader() -> None:
        try:
            while True:
                chunk = proc.stdout.read(8192)  # type: ignore[union-attr]
                if not chunk:
                    break
                q.put(chunk)
        except Exception:  # noqa: BLE001
            pass
        finally:
            q.put(None)

    threading.Thread(target=_reader, daemon=True).start()

    buf = bytearray()
    produced = 0
    deadline = time.monotonic() + timeout_sec

    def _drain_complete() -> None:
        nonlocal buf, produced
        while True:
            first = buf.find(b"RIFF")
            if first < 0:
                buf.clear()
                return
            second = buf.find(b"RIFF", first + 4)
            if second < 0:
                if first > 0:
                    del buf[:first]
                return
            block = bytes(buf[first:second])
            del buf[:second]
            parsed = _parse_wav_block(block)
            if not parsed or produced >= len(out_paths):
                if not parsed:
                    task.add_log("跳过一段无法解析的音频块", "warn")
                continue
            fmt, pcm = parsed
            pcm = _clean_pcm(pcm, fmt[0] * max(1, fmt[2] // 8))
            pcm = _trim_edge_silence(pcm, fmt)
            if not pcm:
                continue
            _write_wav(out_paths[produced], fmt, pcm)
            produced += 1

    eof = False
    while not eof:
        if task.cancel_requested:
            proc.kill()
            raise TaskCancelled(f"任务 {task.id} 已取消")
        if time.monotonic() > deadline:
            proc.kill()
            raise NovelError(f"音频合成超时（{timeout_sec}s），已终止本批进程")
        try:
            chunk = q.get(timeout=1.0)
        except queue.Empty:
            continue
        if chunk is None:
            eof = True
        else:
            buf.extend(chunk)
        _drain_complete()

    # EOF 后把最后一块落盘
    if buf.strip(b"\x00"):
        first = buf.find(b"RIFF")
        if first >= 0 and produced < len(out_paths):
            parsed = _parse_wav_block(bytes(buf[first:]))
            if parsed:
                fmt, pcm = parsed
                pcm = _clean_pcm(pcm, fmt[0] * max(1, fmt[2] // 8))
                pcm = _trim_edge_silence(pcm, fmt)
                if pcm:
                    _write_wav(out_paths[produced], fmt, pcm)
                    produced += 1

    try:
        rc = proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = proc.wait()
    if rc != 0 and produced == 0:
        raise NovelError(f"qwen-tts 退出码 {rc}（详见 {log_file.name}）")
    return produced


# ---------------------------------------------------------------- 拼接


def _concat_wavs(items: List[Tuple[Path, int]], out_path: Path) -> Tuple[float, List[Dict[str, Any]]]:
    """按顺序拼接，段间写静音；返回 (总时长秒, 每段 start/end)。"""
    total_frames = 0
    timeline: List[Dict[str, Any]] = []
    base_params: Optional[Tuple[int, int, int]] = None  # (channels, rate, bits)

    with wave.open(str(out_path), "wb") as wout:
        for i, (p, pause_ms) in enumerate(items):
            with wave.open(str(p), "rb") as win:
                params = (win.getnchannels(), win.getframerate(), win.getsampwidth() * 8)
                if base_params is None:
                    base_params = params
                    wout.setnchannels(params[0])
                    wout.setsampwidth(params[2] // 8)
                    wout.setframerate(params[1])
                elif params != base_params:
                    raise NovelError(
                        f"分段音频参数不一致（{p.name}: {params} vs {base_params}），无法直接拼接"
                    )
                frames = win.readframes(win.getnframes())
                start = total_frames
                wout.writeframes(frames)
                total_frames += len(frames) // (params[0] * (params[2] // 8))
                end = total_frames
                if pause_ms and pause_ms > 0:
                    silence = b"\x00" * int(params[1] * pause_ms / 1000) * params[0] * (params[2] // 8)
                    wout.writeframes(silence)
                    total_frames += int(params[1] * pause_ms / 1000)
                timeline.append({"index": i, "start": round(start / params[1], 3), "end": round(end / params[1], 3)})

    rate = base_params[1] if base_params else 24000
    return round(total_frames / rate, 3), timeline


# ---------------------------------------------------------------- 任务执行


def _group_key(voice: Dict[str, Any]) -> Tuple[str, str, str]:
    mode = str(voice.get("mode") or "preset")
    ident = str(voice.get("speaker") or voice.get("instruct") or voice.get("voice_id") or "")
    return mode, ident, str(voice.get("lang") or "chinese")


def _estimate_audio_seconds(text: str) -> float:
    """中文有声书粗估：约 4.2 字/秒。"""
    return _char_count(text) / 4.2


def estimate_task(total_chars: int, segment_count: int, batch_size: int) -> Dict[str, Any]:
    audio_sec = total_chars / 4.2
    batches = max(1, (segment_count + max(1, batch_size) - 1) // max(1, batch_size))
    # 每批固定 6s 模型加载 + 约 1.6 倍音频时长计算
    compute_sec = batches * 6 + audio_sec * 1.6
    return {
        "audio_seconds": round(audio_sec, 1),
        "compute_seconds": round(compute_sec, 1),
        "batches": batches,
    }


def synthesize(task) -> List[Path]:
    """任务执行器：多角色分批合成 + 拼接整轨。"""
    from . import voice_library

    p = task.payload
    segments: List[Dict[str, Any]] = list(p.get("segments") or [])
    chars: List[Dict[str, Any]] = list(p.get("characters") or [])
    settings: Dict[str, Any] = dict(p.get("settings") or {})
    title = str(p.get("title") or "未命名")
    if not segments:
        raise NovelError("分段表为空，无法配音")
    if not chars:
        raise NovelError("角色表为空，无法配音")

    chars_by_id = {str(c.get("id")): c for c in chars}
    lang = str(settings.get("lang") or "chinese")
    pause_ms = int(_clamp(float(settings.get("pause_ms", 350) or 350), 0, 5000))
    chapter_pause_ms = int(_clamp(float(settings.get("chapter_pause_ms", 900) or 900), 0, 8000))
    batch_size = int(_clamp(float(settings.get("batch_size", 12) or 12), 1, 40))
    keep_segments = bool(settings.get("keep_segments", True))
    params = {
        "lang": lang,
        "temp": float(settings.get("temp", 0.7) or 0.7),
        "top_k": int(settings.get("top_k", 50) or 50),
        "top_p": float(settings.get("top_p", 1.0) or 1.0),
        "rep_pen": float(settings.get("rep_pen", 1.05) or 1.05),
        "seed": settings.get("seed"),
    }

    # 逐段解析音色
    resolved: List[Dict[str, Any]] = []
    for i, seg in enumerate(segments):
        text = _clean_text(str(seg.get("text") or ""))
        if not text:
            continue
        cid = str(seg.get("speaker") or "")
        ch = chars_by_id.get(cid)
        if not ch:
            raise NovelError(f"第 {i + 1} 段的角色（{cid}）不在角色表中")
        voice = dict(ch.get("voice") or {})
        mode = str(voice.get("mode") or "preset")
        item = {
            "index": i,
            "text": text,
            "kind": str(seg.get("kind") or "narration"),
            "speaker": cid,
            "speaker_name": ch.get("name") or cid,
            "mode": mode,
            "lang": str(voice.get("lang") or lang),
            "pause_after_ms": int(seg.get("pause_after_ms") or pause_ms),
        }
        if mode == "preset":
            item["speaker_id"] = str(voice.get("speaker") or "")
            if not item["speaker_id"]:
                raise NovelError(f"角色「{ch.get('name')}」未选择预设音色")
        elif mode == "design":
            item["instruct"] = str(voice.get("instruct") or "").strip()
            if not item["instruct"]:
                raise NovelError(f"角色「{ch.get('name')}」未填写音色描述")
        elif mode == "clone":
            vid = str(voice.get("voice_id") or "").strip()
            snap = voice_library.get_voice_library().snapshot_path(vid) if vid else None
            if not snap:
                raise NovelError(f"角色「{ch.get('name')}」引用的「我的音色」不存在，请重新选择")
            item["ref_wav"] = str(snap)
        else:
            raise NovelError(f"角色「{ch.get('name')}」的音色模式不支持: {mode}")
        resolved.append(item)

    if not resolved:
        raise NovelError("没有可合成的文本段")

    stamp = _now_stamp()
    run_dir = config.OUTPUT_DIR / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    log_file = run_dir / f"{task.id}.log"
    script_path = run_dir / "script.json"
    script_path.write_text(
        json.dumps(
            {"title": title, "characters": chars, "segments": segments, "settings": settings},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (run_dir / "input_prompt.txt").write_text(
        "\n".join(
            [
                f"[novel] {title}",
                f"segments: {len(resolved)}",
                f"total_chars: {sum(len(s['text']) for s in resolved)}",
                f"pause_ms: {pause_ms} / chapter_pause_ms: {chapter_pause_ms} / batch_size: {batch_size}",
                f"lang: {lang}",
                f"temp: {params['temp']} seed: {params['seed']}",
                "",
                "[characters]",
                *[
                    f"- {c.get('name')} ({c.get('gender')}) -> {json.dumps(c.get('voice') or {}, ensure_ascii=False)}"
                    for c in chars
                ],
            ]
        ),
        encoding="utf-8",
    )

    # 按 (mode, voice, lang) 分组，组内保持原顺序
    groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for item in resolved:
        key = _group_key(
            {
                "mode": item["mode"],
                "speaker": item.get("speaker_id"),
                "instruct": item.get("instruct"),
                "voice_id": item.get("ref_wav"),
                "lang": item["lang"],
            }
        )
        groups.setdefault(key, []).append(item)

    total = len(resolved)
    done = 0
    seg_paths: Dict[int, Path] = {}
    log_fh = log_file.open("w", encoding="utf-8", errors="ignore")
    try:
        log_fh.write(f"[novel] {title} segments={total} groups={len(groups)} batch={batch_size}\n")
        log_fh.flush()
        for (mode, ident, glang), items in groups.items():
            base = {
                "mode": mode,
                "lang": glang,
                **params,
            }
            if mode == "preset":
                base["speaker"] = ident
            elif mode == "design":
                base["instruct"] = ident
            else:
                base["ref_wav"] = ident
            for start in range(0, len(items), batch_size):
                batch = items[start : start + batch_size]
                if task.cancel_requested:
                    from ..task_manager import TaskCancelled

                    raise TaskCancelled(f"任务 {task.id} 已取消")
                batch_chars = sum(len(b["text"]) for b in batch)
                timeout_sec = int(90 + 3.0 * batch_chars)
                out_paths = []
                for b in batch:
                    path = run_dir / f"seg_{b['index'] + 1:04d}.wav"
                    seg_paths[b["index"]] = path
                    out_paths.append(path)
                cmd = _tts_cmd(base)
                log_fh.write(f"\n+ [{mode}:{ident[:12]}] {len(batch)} 段 / {batch_chars} 字\n")
                log_fh.flush()
                produced = _stream_synthesize(
                    task,
                    cmd,
                    [b["text"] for b in batch],
                    out_paths,
                    timeout_sec=timeout_sec,
                    log_file=log_file,
                    log_fh=log_fh,
                )
                if produced < len(batch):
                    raise NovelError(
                        f"本批只收到 {produced}/{len(batch)} 段音频（音色 {mode}:{ident[:12]}），详见 {log_file.name}"
                    )
                done += len(batch)
                task.set_progress(done, total, f"合成 {done}/{total}")
    finally:
        try:
            log_fh.flush()
            log_fh.close()
        except Exception:  # noqa: BLE001
            pass

    # 拼接（kind 变化处用更长停顿）
    items: List[Tuple[Path, int]] = []
    prev_kind = None
    for item in resolved:
        path = seg_paths.get(item["index"])
        if not path or not path.is_file():
            raise NovelError(f"第 {item['index'] + 1} 段音频缺失，无法拼接")
        pause = item["pause_after_ms"]
        if prev_kind is not None and item["kind"] != prev_kind:
            pause = max(pause, chapter_pause_ms)
        items.append((path, pause))
        prev_kind = item["kind"]

    task.set_progress(total, total, "拼接音轨")
    out_main = run_dir / "dub_full.wav"
    duration, timeline = _concat_wavs(items, out_main)
    for entry, item in zip(timeline, resolved):
        entry.update(
            {
                "speaker": item["speaker_name"],
                "kind": item["kind"],
                "text": item["text"][:80],
            }
        )
    (run_dir / "timeline.json").write_text(
        json.dumps({"duration": duration, "segments": timeline}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not keep_segments:
        for path in seg_paths.values():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    p["output_file"] = out_main.name
    p["duration_seconds"] = duration
    p["segment_count"] = total
    p["format"] = "wav16"
    p["sample_rate"] = 24000
    task.model_load_seconds = None

    outputs: List[Path] = [out_main]
    if keep_segments:
        outputs.extend(seg_paths[i] for i in sorted(seg_paths))
    return outputs
