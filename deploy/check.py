"""Deployment smoke test. Never output credentials, draft ids, user text or plans."""
import sys
import time
import uuid
import httpx


def run(base,invite,live=False,guide=False,solo=False):
    with httpx.Client(base_url=base,trust_env=False,timeout=10) as c:
        for path,content in [("","<title>羽球宝"),("studio.js","demo/live"),("studio.css","backdrop-filter"),
                             ("portrait.js","openPortrait"),("portrait.css","#evo-portrait"),
                             ("shuttle.svg","<svg")]:
            r=c.get(path).raise_for_status()
            assert content in r.text
            if path in ("","studio.js"):
                assert not any(t in r.text for t in ("团队模拟体验","选择仅更新模拟计划","再调整","模拟体验","<footer"))
            if path:
                assert "html" not in r.headers["content-type"]
        assert c.get("mode").json()=={"company":True}
        prefix="api/training/v2/"
        for path,status in [("demo/session",404),("demo/stop",404),("demo/live",403)]:
            assert c.post(prefix+path,json={},headers={"X-EvoSmash":"live"}).status_code==status
        assert c.get(prefix+"plans/current").status_code==401
        assert c.get(prefix+"companion").status_code==401
        def login():
            auth=c.post(prefix+"demo/live",json={},headers={"X-EvoSmash":"live","X-EvoSmash-Invite":invite})
            auth.raise_for_status()
            c.headers["Authorization"]="Bearer "+auth.json()["token"]
            return c.get(prefix+"plans/current").raise_for_status().json()["plan"]
        first=login()
        p=login()
        assert first["planId"]!=p["planId"] and p["version"]==3
        home=c.get(prefix+"companion").raise_for_status().json()
        assert len(home["people"])==48 and len(home["profile"]["axes"])==8
        def action(mode,**data):
            return c.post(prefix+"companion",json=dict(action=mode,**data),timeout=21).raise_for_status().json()
        plan=action("select",id="u03")
        assert plan["profile"]["focus"]!=home["profile"]["focus"]
        action("select",id="u01")
        offer=action("browse",kind="partner",text="周末找个水平相近的球搭子，离我近一点，人均不超过50元")
        assert offer["items"] and all(i['price']<=50 for i in offer["items"])
        assert not offer["trace"] and offer["origin"]=="附近知识库"
        saved=action("choose",ticket=offer["ticket"],id=offer["items"][0]["id"])
        assert saved["saved"] and any(x["choice"] for x in saved["plan"])
        print("Companion profiles, nearby partners, cost and synthetic confirmation OK")
        if solo:
            p=login()
            start=time.perf_counter()
            response=action("ask",text="今天想单练，结合我的视频测评帮我安排 45 分钟。")
            elapsed=round((time.perf_counter()-start)*1000)
            s=response["sessions"][0]
            stages=[step["minutes"] for step in s["steps"]]
            trace=response.get("trace")
            print("Solo public roundtrip ms",elapsed,"origin",response["origin"],"trace",trace,"stages",stages)
            print("Solo QA",response["message"][:250])
            assert response["origin"]=="DeepSeek Flash" and trace["status"]==200 and trace["inputTokens"]>0 and trace["outputTokens"]>0
            assert s["solo"] and s["minutes"]==sum(stages)==45
        if guide:
            proposal=action("ask",text="今天有事，明晚七点去星羽球馆练60分钟步伐，预算200元，帮我找位教练，结合我的弱项安排训练。")
            print("Grounded reply",proposal["origin"],proposal["message"][:220],
                  proposal["day"],proposal["sessions"][0]["focus"],len(proposal["items"]))
            assert proposal["origin"]=="DeepSeek Flash" and proposal["training"]
            assert proposal["sessions"][0]["hour"]==19 and proposal["sessions"][0]["focus"]=="步伐"
        text="今天只剩10分钟，明天能自己练的先挪过来，没打完的高远球下周一补。" if live else "取消调整"
        did=c.post(prefix+"adjustments",json=dict(text=text,planId=p["planId"],baseVersion=3),
                   headers={"Idempotency-Key":uuid.uuid4().hex}).raise_for_status().json()["draftId"]
        for _ in range(45):
            time.sleep(.45)
            d=c.get(prefix+"adjustments/"+did).raise_for_status().json()
            if d["status"]!="PENDING":
                break
        assert d["status"]=="DONE"
        r=d["proposal"]
        print("assets OK, invitation and isolation OK",r["outcome"],"calls",d["trace"]["modelCalls"],
              "fallback",d["trace"]["fallbackReason"],"tokens",d["trace"]["tokens"])
        assert c.get(prefix+"plans/current").json()["plan"]["version"]==3
        if live:
            assert d["trace"]["modelCalls"] and not d["trace"]["fallbackReason"]
            assert r["confirmable"] and [v["used"] for v in r["daily"]]==[540,0,600,480]
            url=prefix+"adjustments/"+did+"/confirm"
            headers={"Idempotency-Key":uuid.uuid4().hex}
            for _ in range(2):
                assert c.post(url,json={"baseVersion":3},headers=headers).raise_for_status().json()["version"]==4
            print("v3 > confirmed synthetic v4 > idempotent v4")
        else:
            assert not r["confirmable"] and d["trace"]["modelCalls"]==0


if __name__=="__main__":
    from pathlib import Path
    run(sys.argv[1],Path(sys.argv[2]).read_text("ascii").strip(),"--real" in sys.argv,"--guide" in sys.argv,"--solo" in sys.argv)
