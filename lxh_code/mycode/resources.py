"""校验视频 JSON、构造严格限定字段的嵌入文本。"""
import json
from pathlib import Path

EMBED_FIELDS = ("title", "knowledge_points", "summary", "teaching_roles", "presentation_modes")
LIST_FIELDS = ("knowledge_points", "teaching_roles", "presentation_modes")
OUTPUT_FIELDS = ("knowledge_points", "start_ms", "end_ms", "duration_ms", "title", "summary",
                 "teaching_roles", "presentation_modes", "video_id", "segment_id")


def embedding_text(resource):
    return "\n".join(f"{key}: " + ("；".join(resource[key]) if isinstance(resource[key], list)
                                  else resource[key]) for key in EMBED_FIELDS)


def load_resources(path: Path):
    """兼容发布视频对象、发布视频对象数组和独立分段数组。"""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    roots = data if isinstance(data, list) else [data]
    resources, seen = [], set()
    for root in roots:
        if not isinstance(root, dict):
            raise ValueError("JSON 顶层必须是视频对象或对象数组")
        segments = root.get("segments", [root])
        if not isinstance(segments, list):
            raise ValueError("segments 必须是数组")
        for original in segments:
            if not isinstance(original, dict):
                raise ValueError("每个视频分段必须是对象")
            item = dict(original)
            item.setdefault("video_id", item.get("vedio_id") or root.get("video_id") or root.get("vedio_id"))
            for key in ("segment_id", "video_id", "title", "summary"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError(f"分段缺少有效字符串字段 {key}")
            for key in LIST_FIELDS:
                value = item.get(key)
                if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
                    raise ValueError(f"{item['segment_id']}: {key} 必须是字符串数组")
            for key in ("start_ms", "end_ms", "duration_ms"):
                if type(item.get(key)) is not int or item[key] < 0:
                    raise ValueError(f"{item['segment_id']}: {key} 必须是非负整数毫秒")
            if item["end_ms"] <= item["start_ms"] or item["duration_ms"] != item["end_ms"] - item["start_ms"]:
                raise ValueError(f"{item['segment_id']}: 时间范围或 duration_ms 不一致")
            # segment_id 是交付格式中的全局唯一标识，拒绝冲突而非覆盖。
            if item["segment_id"] in seen:
                raise ValueError(f"重复的 segment_id: {item['segment_id']}")
            seen.add(item["segment_id"])
            resources.append({key: item[key] for key in OUTPUT_FIELDS})
    if not resources:
        raise ValueError("资源文件中没有可用分段")
    return resources


def public_resource(resource):
    result = {key: resource[key] for key in OUTPUT_FIELDS}
    result["vedio_id"] = result["video_id"]  # 兼容需求中的拼写
    return result
