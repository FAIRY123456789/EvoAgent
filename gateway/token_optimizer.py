"""Lossless JSON compaction at the external provider boundary, with fail-closed checks."""
import json
import re


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("DUPLICATE_PROPERTY")
    return result


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def optimize(payload):
    before = json.loads(json.dumps(payload, ensure_ascii=False), object_pairs_hook=unique)
    result = json.loads(canonical(before), object_pairs_hook=unique)
    for original, msg in zip(before["messages"], result["messages"], strict=True):
        if msg["role"] not in ("system", "user", "assistant", "tool"):
            raise ValueError("ROLE")
        if msg["role"] in ("tool", "user"):
            content = json.loads(msg["content"], object_pairs_hook=unique)
            msg["content"] = canonical(content)
            if json.loads(msg["content"]) != content:
                raise ValueError("STRUCTURE")
            original["content"] = canonical(content)
        if msg != original:
            raise ValueError("CONTENT")
    raw = canonical(result).encode("utf-8")
    if len(raw) > 48000 or json.loads(raw) != before:
        raise ValueError("PAYLOAD")
    return raw


def check_optimizer():
    nested = {"text": "明天不挪，2026-12-19 19:30 只练 2 组，不超过 12 分钟。", "limits": [0, 720, None, False]}
    data = {"messages": [{"role": "system", "content": "不可写入"},
                         {"role": "user", "content": json.dumps(nested, indent=2, ensure_ascii=False)},
                         {"role": "assistant", "content": "", "tool_calls": [{"id": "x"}]},
                         {"role": "tool", "tool_call_id": "x", "content": '{"seconds": 1080}'}]}
    after = json.loads(optimize(data))
    text = json.loads(after["messages"][1]["content"])
    assert text == nested and re.findall(r"\d+|不", text["text"]) == re.findall(r"\d+|不", nested["text"])
    assert [m["role"] for m in after["messages"]] == ["system", "user", "assistant", "tool"]
    assert json.loads(after["messages"][-1]["content"]) == {"seconds": 1080}
    assert after["messages"][2]["tool_calls"][0]["id"] == after["messages"][-1]["tool_call_id"]
