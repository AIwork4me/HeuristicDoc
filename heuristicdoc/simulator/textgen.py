"""Self-authored text plans, reversible serialization and visual-line generation."""
from __future__ import annotations

from collections import Counter
import random

from .fonts import font_for, resolve_font

BOUNDARY_TYPES = (
    "CONCAT", "SPACE", "SOFT_WRAP", "HARD_BREAK", "PARAGRAPH_BREAK",
    "HYPHEN_CONTINUATION", "LITERAL_HYPHEN",
)
MODES = ("paragraph", "wrap", "hyphen", "literal", "concat")

EN_SENTENCES = [
    ("numeric_units", "Net weight is 3.0 kg and tolerance is 0.05 mm."),
    ("percent", "Revenue increased by 12.5% in the second quarter."),
    ("decimal", "The measured value is 45.60 units on this scale."),
    ("money", "The total amount is $1,280.00 including tax."),
    ("negative", "The offset is -45.60 mm from the reference line."),
    ("datetime", "The report was issued on 2027-01-02 at 09:30."),
    ("product_spec", "Model A-17 uses a 3.0 V supply and weighs 2.4 kg."),
    ("technical", "The firmware keeps the configuration stable after restart."),
    ("scientific", "Three trials gave a mean error below 0.05 mm at 25 C."),
    ("complex_sentence", "Before release, check the label, unit, and sign; then save the result."),
    ("short_paragraph", "The system passed the check."),
    ("long_paragraph", "The validation record states that the device remained stable during three repeated trials."),
]
ZH_SENTENCES = [
    ("numeric_units", "净重为 3.0 kg，误差不超过 0.05 mm。"),
    ("percent", "第三季度收入同比增长 12.5%，总额为 1280 万元。"),
    ("decimal", "测量结果为 45.60，保留两位小数。"),
    ("money", "订单金额为 1280 元，含税单价为 ¥1,280.00。"),
    ("negative", "参考线偏移量为 -45.60 mm，请复核符号。"),
    ("datetime", "报告日期为 2027-01-02，时间为 09:30。"),
    ("product_spec", "型号 A-17 使用 3.0 V 电源，整机净重 2.4 kg。"),
    ("technical", "固件在重启后保持配置稳定，并记录每次校验结果。"),
    ("scientific", "三批样本的平均误差低于 0.05 mm，温度为 25 ± 2 ℃。"),
    ("complex_sentence", "发布前请检查标签、单位与符号，再保存结果；不要省略括号。"),
    ("short_paragraph", "系统已通过本次检查。"),
    ("long_paragraph", "校验记录表明，设备在三轮重复实验中保持稳定，并完整写入了结果文件。"),
]
MIX_SENTENCES = [
    ("numeric_units", "设备型号 A-17 的误差不超过 0.05 mm。"),
    ("percent", "本轮测试通过率为 92.5%，重复次数为 3。"),
    ("decimal", "测得平均值为 45.60，保留两位小数。"),
    ("money", "订单金额为 $1,280.00，交付日期为 2027-01-02。"),
    ("negative", "相对参考线的偏移量为 -45.60 mm。"),
    ("datetime", "报告时间为 2027-01-02 09:30，版本为 R010。"),
    ("product_spec", "设备 X-9 净重 3.0 kg，额定电压为 220 V。"),
    ("technical", "系统使用 AMD ROCm 做离线复核，结果写入 CSV 文件。"),
    ("scientific", "实验组对三批样本进行复核，平均误差低于 0.05 mm。"),
    ("complex_sentence", "发布前检查 label、单位、符号与括号；全部正确后再保存。"),
    ("short_paragraph", "设备已通过本次检查。"),
    ("long_paragraph", "校验记录表明设备在多轮测试中保持稳定，所有结果均写入同一个报告文件。"),
]
SENTENCE_POOLS = {"en": EN_SENTENCES, "zh": ZH_SENTENCES, "mixed": MIX_SENTENCES}
LONG_POOLS = {k: [a + " " + b for (_, a), (_, b) in zip(v, v[1:])] for k, v in SENTENCE_POOLS.items()}
HYPHEN_PAIRS = {
    "en": [("The informa-", "tion is complete after validation."),
           ("The configura-", "tion was frozen before the run."),
           ("The documen-", "tation lists every input and output."),
           ("The computa-", "tion uses a fixed random seed."),
           ("The recogni-", "tion result is stored separately.")],
    "zh": [("该设备的 configura-", "tion 已在一轮运行前冻结。"),
           ("本次 documen-", "tation 记录了全部输入与输出。"),
           ("实验的 computa-", "tion 使用固定随机种子。"),
           ("系统的 recogni-", "tion 输出单独保存。")],
    "mixed": [("该设备的 configura-", "tion 已在运行前冻结。"),
              ("本次 documen-", "tation 包含全部字段。"),
              ("离线 computa-", "tion 使用固定种子。")],
}
LITERAL_PAIRS = {
    "en": [("The real-", "time result is stable."),
           ("A well-", "known format is used here."),
           ("The state-", "of-the-art pipeline is documented."),
           ("A read-", "only copy is kept for review.")],
    "zh": [("该 real-", "time 结果保持稳定。"),
           ("这是一份 read-", "only 的复核副本。"),
           ("系统采用 well-", "known 的格式。")],
    "mixed": [("该 real-", "time 结果保持稳定。"),
              ("系统采用 well-", "known 的格式。")],
}


def serialize(visual_lines: list[str], boundary_types: list[str]) -> str:
    if not visual_lines or len(visual_lines) != len(boundary_types) + 1:
        raise ValueError("visual_lines and boundary_types have incompatible lengths")
    out = visual_lines[0]
    for i, boundary in enumerate(boundary_types):
        right = visual_lines[i + 1]
        if boundary in ("CONCAT", "SOFT_WRAP"):
            out += right
        elif boundary == "SPACE":
            out += " " + right
        elif boundary == "HARD_BREAK":
            out += "\n" + right
        elif boundary == "PARAGRAPH_BREAK":
            out += "\n\n" + right
        elif boundary == "HYPHEN_CONTINUATION":
            if not out.endswith("-"):
                raise ValueError("continuation boundary requires a visible trailing hyphen")
            out = out[:-1] + right
        elif boundary == "LITERAL_HYPHEN":
            if not out.endswith("-"):
                raise ValueError("literal hyphen boundary requires a trailing hyphen")
            out += right
        else:
            raise ValueError("unknown boundary type: " + repr(boundary))
    return out


def validate_boundaries(visual_lines, boundaries):
    try:
        return serialize(visual_lines, boundaries)
    except Exception:
        return None


def wrap_text(text: str, font, max_width: float, letter_spacing: float = 0.0):
    """Greedy auto-wrap that returns the boundary semantics for reconstruction.

    Width breaks at ASCII spaces use SPACE boundaries (the separator is
    consumed); CJK or long-word breaks use SOFT_WRAP. Explicit line breaks are
    HARD_BREAK and blank-line breaks are PARAGRAPH_BREAK.
    """
    text = text.replace("\r\n", "\n")
    lines, boundaries, current = [], [], ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\n":
            if current:
                lines.append(current)
                current = ""
                if text.startswith("\n\n", i):
                    boundaries.append("PARAGRAPH_BREAK")
                    i += 2
                else:
                    boundaries.append("HARD_BREAK")
                    i += 1
            else:
                if lines and text.startswith("\n\n", i):
                    boundaries[-1] = "PARAGRAPH_BREAK"
                    i += 2
                else:
                    i += 1
            continue
        candidate = current + ch
        width = font.getlength(candidate) + letter_spacing * max(0, len(candidate) - 1)
        if width > max_width and current:
            if ch == " ":
                lines.append(current)
                boundaries.append("SPACE")
                current = ""
                i += 1
                continue
            pos = current.rfind(" ")
            if pos > 0:
                lines.append(current[:pos])
                boundaries.append("SPACE")
                current = current[pos + 1:] + ch
            else:
                lines.append(current)
                boundaries.append("SOFT_WRAP")
                current = ch
        else:
            current = candidate
        i += 1
    if current:
        lines.append(current)
    if len(lines) != len(boundaries) + 1:
        raise ValueError("wrap produced inconsistent line/boundary counts")
    if serialize(lines, boundaries) != text:
        raise ValueError("wrap is not reversible for this text")
    return lines, boundaries


def _sentence(lines, language, which, n_lines):
    pool = SENTENCE_POOLS[language]
    choice = [(which + k) % len(pool) for k in range(n_lines)]
    visual = [pool[i][1] for i in choice]
    tags = [pool[i][0] for i in choice]
    if n_lines == 2:
        boundaries = ["PARAGRAPH_BREAK" if which % 2 else "HARD_BREAK"]
    elif n_lines == 3:
        boundaries = ["HARD_BREAK", "PARAGRAPH_BREAK"] if which % 2 else [
            "PARAGRAPH_BREAK", "HARD_BREAK"]
    else:
        boundaries = ["HARD_BREAK", "PARAGRAPH_BREAK", "HARD_BREAK"] if which % 2 else [
            "HARD_BREAK", "HARD_BREAK", "PARAGRAPH_BREAK"]
    return visual, boundaries, "paragraph", tags


def _wrap(lines, language, n_lines, font):
    pool = LONG_POOLS[language]
    for offset in range(len(pool)):
        candidate = pool[(n_lines + offset) % len(pool)]
        for width in range(160, 1601, 20):
            try:
                visual, boundaries = wrap_text(candidate, font, width)
            except Exception:
                continue
            if len(visual) == n_lines and all(x.strip() for x in visual):
                return visual, boundaries, "auto_wrap", ["auto_wrap_en" if language == "en"
                                                           else "auto_wrap_zh"]
    # Deterministic fallback still exercises automatic wrapping for smaller widths.
    for offset in range(len(pool)):
        candidate = pool[(n_lines + offset) % len(pool)]
        for width in range(120, 1601, 10):
            try:
                visual, boundaries = wrap_text(candidate, font, width)
            except Exception:
                continue
            if len(visual) == n_lines and all(x.strip() for x in visual):
                return visual, boundaries, "auto_wrap", ["auto_wrap_en" if language == "en"
                                                           else "auto_wrap_zh"]
    # Final fallback: split at a space/character point and use serializer semantics.
    pool2 = SENTENCE_POOLS[language]
    long_sentence = (pool2[5][1] + " " + pool2[6][1])
    chunks = []
    remaining = long_sentence
    for k in range(n_lines - 1):
        target = max(1, len(remaining) // (n_lines - k))
        cut = target
        if language == "en":
            space = remaining.rfind(" ", 0, target + 20)
            if space > target // 2:
                cut = space
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].lstrip()
    chunks.append(remaining.strip())
    boundaries = ["SPACE" if language == "en" else "SOFT_WRAP"] * (n_lines - 1)
    return chunks, boundaries, "auto_wrap_fallback", ["auto_wrap_en" if language == "en"
                                                       else "auto_wrap_zh"]


def _pairs_with_context(pair, n_lines, language, which, kind):
    left, right = pair
    pool = SENTENCE_POOLS[language]
    extra1 = pool[which % len(pool)][1]
    extra2 = pool[(which + 3) % len(pool)][1]
    if n_lines == 2:
        return [left, right], [kind], ["line_pair"]
    if n_lines == 3:
        if which % 2:
            return [left, right, extra1], [kind, "HARD_BREAK"], ["line_pair", "context"]
        return [extra1, left, right], ["HARD_BREAK", kind], ["context", "line_pair"]
    if which % 2:
        return [left, right, extra1, extra2], [kind, "HARD_BREAK", "PARAGRAPH_BREAK"], ["line_pair", "context"]
    return [extra1, left, right, extra2], ["HARD_BREAK", kind, "HARD_BREAK"], ["context", "line_pair"]


def _concat(language, n_lines, which):
    if language == "en":
        fragments = ["Data", "Set", "Label", "Value"][:n_lines]
        if n_lines == 2 and which % 2:
            fragments = ["Read", "Only"]
    elif language == "zh":
        fragments = ["工业", "设备", "运行", "稳定"][:n_lines]
        if n_lines == 2 and which % 2:
            fragments = ["数据", "校验"]
    else:
        fragments = ["设备", "Data", "校验", "Result"][:n_lines]
    boundaries = [("CONCAT" if (which + i) % 2 == 0 else "SOFT_WRAP")
                  for i in range(n_lines - 1)]
    return fragments, boundaries, "concat_fragments", ["product_spec"]


def make_sample_plan(index: int, language: str, n_lines: int, split: str,
                     family: str | None = None, font_size: int = 26,
                     mode: str | None = None) -> dict:
    family = font_for(language, split, family)
    asset = resolve_font(family)
    from .fonts import _pil_font
    font = _pil_font(asset.path, font_size)
    mode = mode or MODES[index % len(MODES)]
    if mode == "paragraph":
        visual, boundaries, content_type, tags = _sentence(None, language, index, n_lines)
    elif mode == "wrap":
        visual, boundaries, content_type, tags = _wrap(None, language, n_lines, font)
    elif mode in ("hyphen", "literal"):
        pairs = HYPHEN_PAIRS[language] if mode == "hyphen" else LITERAL_PAIRS[language]
        left, right = pairs[index % len(pairs)]
        kind = "HYPHEN_CONTINUATION" if mode == "hyphen" else "LITERAL_HYPHEN"
        visual, boundaries, tags = _pairs_with_context((left, right), n_lines, language, index, kind)
        content_type = "hyphen_continuation" if mode == "hyphen" else "literal_hyphen"
    elif mode == "concat":
        visual, boundaries, content_type, tags = _concat(language, n_lines, index)
    else:
        raise ValueError("unknown text mode: " + mode)
    logical = serialize(visual, boundaries)
    return {
        "language": language, "split": split, "line_count": n_lines,
        "template_family": f"{split}-{language}-{n_lines}-{mode}-v1",
        "mode": mode, "content_type": content_type, "content_tags": tags,
        "visual_lines": visual, "boundary_types": boundaries, "logical_text": logical,
        "font_family": family, "font_size": font_size,
    }


def content_coverage(records):
    tags, languages, line_counts, boundaries = Counter(), Counter(), Counter(), Counter()
    for r in records:
        languages[r.get("language")] += 1
        line_counts[str(r.get("line_count"))] += 1
        for tag in r.get("content_tags", []):
            tags[tag] += 1
        for b in r.get("boundary_types", []):
            boundaries[b] += 1
    return {
        "count": len(records), "languages": dict(languages),
        "line_counts": dict(line_counts), "content_tags": dict(tags),
        "boundary_types": dict(boundaries),
    }
