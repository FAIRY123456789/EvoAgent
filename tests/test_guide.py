"""No network calls. Validate provider attribution, budget cutoff and display consistency."""
import json

from gateway import guide, meter


def test_request_boundaries(monkeypatch,tmp_path):
    path=tmp_path/"meter.sqlite"
    key=tmp_path/"fixture.txt"
    key.write_text("sk-"+"x"*35)
    monkeypatch.setenv("EVOSMASH_DS_FILE",str(key))
    monkeypatch.setenv("EVOSMASH_COMPANY","1")
    monkeypatch.setattr(meter,"LEDGER",path)
    monkeypatch.setattr(meter,"WEEK_LIMIT",meter.HOLD)
    calls=[]
    def post(url,content,**kwargs):
        calls.append(url)
        assert url==guide.ENDPOINT and json.loads(content)["model"]==guide.MODEL
        return guide.httpx.Response(200,json={
            "usage":{"prompt_tokens":720,"completion_tokens":45},
            "choices":[{"message":{"content":json.dumps({"reply":"先练接杀回位。热身5分钟，再练20分钟。"})}}]})
    monkeypatch.setattr(guide.httpx,"post",post)
    data={"计划":[{"minutes":45,"steps":[{"title":"热身","minutes":7}]}]}
    result,source=guide.explain(data)
    assert source=="DeepSeek Flash" and result["reply"]=="先练接杀回位。"
    assert result["trace"]["inputTokens"]==720 and result["trace"]["outputTokens"]==45
    limited,source=guide.explain(data)
    assert limited=={} and "本周" in source and len(calls)==1
