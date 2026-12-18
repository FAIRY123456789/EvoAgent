"""Synthetic Nanshan catalogue. Coordinates are used for ranking only, never copied into replies.

On each date a document is reproducible from the resource id, day and slot. These
are availability snapshots, not bookings, real venue listings or user check-ins.
"""
from datetime import date
from math import asin, atan2, ceil, cos, isfinite, pi, radians, sin, sqrt
import re
from typing import NamedTuple


_AREAS = (
    ("kexing", "科兴科学园", 22.5506, 113.9435),
    ("bay", "深圳湾体育中心", 22.5186, 113.9450),
    ("szu", "深圳大学", 22.5331, 113.9337),
    ("coast", "海岸城", 22.5169, 113.9357),
    ("xili", "西丽大学城", 22.5924, 113.9746),
)


def locations():
    return [dict(id=k, name=n, lat=a, lon=b) for k, n, a, b in _AREAS]


class _Venue(NamedTuple):
    name: str
    area: int
    lat: float
    lon: float
    opens: int
    closes: int
    rate: int
    courts: int
    feature: str


_VENUES = (
    _Venue("星羽球馆", 0, 22.5519, 113.9462, 7, 23, 64, 8, "后场留有步伐练习区"),
    _Venue("青屿球馆", 0, 22.5445, 113.9382, 8, 22, 42, 5, "提供自助发球机"),
    _Venue("湾畔球馆", 1, 22.5198, 113.9479, 7, 23, 76, 9, "可做双打轮转练习"),
    _Venue("云线球馆", 2, 22.5354, 113.9328, 8, 22, 36, 6, "有定点落区标记"),
    _Venue("拾光球馆", 3, 22.5156, 113.9385, 8, 23, 54, 5, "提供球拍试用"),
    _Venue("松岭球馆", 4, 22.5917, 113.9721, 7, 22, 32, 6, "有独立步伐区"),
    _Venue("飞梭球馆", 4, 22.5833, 113.9794, 9, 23, 48, 8, "可练多球"),
    _Venue("晴空球馆", 1, 22.5262, 113.9539, 6, 24, 86, 7, "全天候室内场"),
)

# In each venue the two teachers cover different levels. Fees exclude the court.
_COACHES = (
    ("林禾", "握拍 发球 步伐 网前", 78), ("周远", "后场 击球发力 战术 体能", 128),
    ("陈琪", "后场 击球发力 体能 发球", 66), ("许辰", "网前 步伐 战术 发球", 106),
    ("宋川", "战术 后场 步伐 握拍", 88), ("陶言", "网前 发球 战术 击球发力", 148),
    ("杜云", "握拍 发球 网前 步伐", 58), ("纪一", "击球发力 体能 步伐 后场", 94),
    ("黎星", "发球 击球发力 后场 步伐", 82), ("孙扬", "网前 体能 战术 发球", 115),
    ("齐苗", "网前 体能 发球 握拍", 56), ("魏宁", "击球发力 步伐 后场 战术", 99),
    ("唐瑜", "击球发力 后场 步伐 战术", 70), ("郑恺文", "网前 发球 体能 握拍", 112),
    ("何恬", "握拍 发球 步伐 体能", 85), ("温乔", "战术 后场 击球发力 网前", 146),
)

# Two-hour sessions on dedicated courts. A shorter visit still incurs the full entry fee.
_EVENTS = (
    ("下班搭子局", "双打", 0, 12, 32), ("零基础发球课", "单打", 0, 4, 25),
    ("混双轮转夜", "混双", 3, 12, 48), ("校园单打交流", "单打", 0, 12, 22),
    ("新手双打交流", "双打", 0, 6, 29), ("多球步伐练习", "单打", 0, 12, 19),
    ("双打进阶局", "双打", 5, 12, 39), ("单打挑战赛", "单打", 6, 12, 55),
)


def named_venue(text):
    return next((v.name for v in _VENUES if v.name[:2] in text),"")


def _km(a, b, x, y):
    h = sin(radians(x-a)/2)**2 + cos(radians(a))*cos(radians(x))*sin(radians(y-b)/2)**2
    return 12742*asin(sqrt(min(1, h)))


def _clock(h, m):
    return f"{h:02d}:00–{h+m//60:02d}:{m%60:02d}"


def _rank(level):
    return f"L{level}" if level <= 8 else f"P{level-8}"


def _unknown_venue(text):
    if re.search(r"[「“《][^」”》]*球馆[」”》]", text):
        return True
    # Discard common location, date and intent prefixes before looking for an
    # explicit missing venue name. Generic queries must still enumerate venues.
    if "球馆" not in text:
        return False
    prefix = text.split("球馆", 1)[0].removesuffix("羽毛")
    for _, area, _, _ in _AREAS:
        prefix = prefix.replace(area, "")
    prefix = re.split(r"[，。？！？\s]|查一下|请问|前往|搜搜|查询|查查|想去|附近|今日|今天|明天|后天|今晚|明晚|周末|在|去|看|找|问问", prefix)[-1]
    if re.search(r"周边|哪|有|什么|推荐|便宜|最近|周围|可以|开放|几个|怎么|如何|一下|多少|我|场地|营业|匹配|[这那一][个家]|的|其他|单练|打球|适合|距离|空闲|体育|本地|挑|周[一二三四五六日]|[0-9]", prefix):
        return False
    return bool(re.fullmatch(r"[\u4e00-\u9fff]{2,7}", prefix))


def _row(doc_id, kind, title, subtitle, detail, why, price, distance, venue, day, hour, minutes):
    return dict(id=f"{doc_id}-{day}-{hour:02d}-{minutes}", kind=kind, title=title,
                subtitle=subtitle, detail=detail, why=why, price=price,
                distance=round(distance, 2), venue=venue.name, day=day, hour=hour, minutes=minutes,
                source=f"模拟知识库 · {doc_id} · {day} {hour:02d}:00")


def _empty(note):
    return {"items": [], "note": note}


def search(text, profile, people, *, day, hour, minutes, lat, lon, budget, kind="all", radius=None):
    """Return a small diversified retrieval set. A missing hour permits any open slot.

    Budget is per person for the entire session. Each free hour in a player card
    represents a possible two-hour start. A new explicit time overrides the
    querying player's usual schedule, never a candidate's availability.
    """
    radius = 8 if radius is None else radius
    if not (isinstance(lat, (float, int)) and -90 <= lat <= 90 and
            isinstance(lon, (float, int)) and -180 <= lon <= 180):
        return _empty("没有可用位置，请选择一个模拟片区。")
    if not (isfinite(radius) and radius > 0 and type(minutes) is int and 0 < minutes <= 120
            and (hour is None or (type(hour) is int and 0 <= hour <= 23))):
        return _empty("请选择有效距离及不超过两小时的时段。")
    when = date.fromisoformat(day)
    weekend = when.weekday() >= 5
    n = when.toordinal()
    free = profile["free"]
    level, focus, style = profile["level"], profile["focus"], profile["style"]
    requested = next((s for s in ("混双", "双打", "单打") if s in text), "")
    solo = bool(re.search(r"单练|自己练|一个人练|独自练|不要搭子|不找搭子", text))
    options = ["venue", "coach", "partner", "event"] if kind == "all" else [kind]
    if solo:
        options = [k for k in options if k == "venue"]
        if not options:
            return _empty("本次选择单练，不安排搭子、教练或活动。")
    named = [v.name for v in _VENUES if v.name[:2] in text]
    if not named and _unknown_venue(text):
        return _empty("这家球馆未收录在模拟目录里。可以试试星羽球馆或青屿球馆。")
    picked = [(i, v, _km(lat, lon, v.lat, v.lon)) for i, v in enumerate(_VENUES)
              if not named or v.name in named]
    picked = [(i, v, km) for i, v, km in picked if km <= radius]
    if not picked:
        return _empty(f"直线 {radius:g} 公里内没有匹配的模拟球馆。当前仅覆盖深圳南山部分片区。")
    specified = {word for word in ("握拍", "发球", "步伐", "网前", "后场", "击球发力", "战术", "体能")
                 if word in text}
    if "步法" in text:
        specified.add("步伐")
    by_price = bool(re.search(r"低价|便宜|最低|最省|实惠|省钱", text))
    by_distance = bool(re.search(r"最近的|离我近|按距离|离我最近|近一点", text))
    same_level = bool(re.search("同水平|同级|水平一样", text))
    higher = bool(re.search("比我强|比我高|带带我", text))
    names = {p["id"] for p in people if p["name"] in text and p["id"] != profile["id"]
             and not (p["name"] == "小白" and re.search("我是小白|新手小白", text))}
    coaches = {j for j, (name, _, _) in enumerate(_COACHES) if name in text}
    events = {j for j, (name, *_) in enumerate(_EVENTS) if name in text}
    if not solo:
        if coaches:
            options = ["coach"]
        elif names:
            options = ["partner"]
        elif events:
            options = ["event"]
        elif named and kind == "all" and re.search("开门|关门|营业|开放|闭馆", text):
            options = ["venue"]
    candidates, notes = [], []
    # Keep the lowest *otherwise valid* coach offer separate from eligible cards.
    coach_min = None
    def affordable(fee):
        return budget is None or fee <= budget

    def add(score, row):
        if affordable(row["price"]):
            candidates.append((score, row))

    for i, v, km in picked:
        vid = f"V{i+1:02d}"
        start, end = v.opens-int(weekend), v.closes
        area = _AREAS[v.area][1]
        hours = f"{start:02d}:00–{end:02d}:00"
        slots = {}
        # Inventory must cover every hour touched, including a fractional last hour.
        stock = {t: (n*3 + i*7 + t*5) % (v.courts+1) for t in range(start, end)}
        if i == 0:
            stock[19] = 2
        for h in range(start, end-ceil(minutes/60)+1):
            left = min(stock[t] for t in range(h, h+ceil(minutes/60)))
            if left:
                slots[h] = left
        if named:
            info = f"{v.name}（{vid}）{day} 营业 {hours}。"
            if hour is not None and hour not in slots:
                info += "指定时段无连续空场。" if start <= hour and hour+minutes/60 <= end else "指定时段超出营业时间。"
            alternatives = sorted(slots, key=lambda t: abs(t-hour) if hour is not None else t not in free)
            alternatives = [t for t in alternatives if affordable(ceil(v.rate*minutes/60))]
            if alternatives:
                info += "整场可约 " + "、".join(f"{t:02d}:00" for t in sorted(alternatives[:3])) + " 开始。"
            notes.append(info)
        for h in ([hour] if hour is not None else range(start, end-ceil(minutes/60)+1)):
            slot = _clock(h, minutes)
            price = ceil(v.rate*minutes/60)
            rank = km*3 + (0 if h in free else 40) + (0 if hour is not None else abs(h-19)*.2)
            if "event" in options and (not events or i in events):
                title, category, low, high, fee = _EVENTS[i]
                allowed = requested == category or (requested == "双打" and category == "混双")
                if (h in (9 if weekend else 14, 19 if i % 2 == 0 else 18)
                        and (not events or h >= 17)
                        and h+2 <= end and low <= level <= high and (not requested or allowed)):
                    seats = 1+(n+i+h) % 6
                    event_name = (("周末" if weekend else "午后")+category+"交流") if h < 17 else title
                    reason = "符合你的打法偏好" if style == category else f"接受 {_rank(low)}–{_rank(high)} 球友"
                    add(rank + fee*.04 - (6 if style == category else 0), _row(
                        f"{vid}-E{i+1:02d}", "event", event_name, f"{v.name} · {_clock(h, 120)}",
                        f"{category} · 余 {seats} 位 · 含场地，可提前离场，按整场活动收费。",
                        reason+"。", fee, km, v, day, h, 120))
            if h not in slots:
                continue
            if "venue" in options:
                add(rank + price*.035, _row(
                    vid, "venue", v.name, f"{area} · {slot} · 余 {slots[h]} 片",
                    f"营业 {hours} · 每小时 {v.rate} 元。本次按一人包场计算。",
                    v.feature+"。", price, km, v, day, h, minutes))
            if "coach" in options:
                for j in (2*i, 2*i+1):
                    teacher, topics, rate = _COACHES[j]
                    low, high = (0, 6) if j % 2 == 0 else (4, 12)
                    if (not low <= level <= high or h < 8 or h+minutes/60 > 22
                            or (coaches and j not in coaches) or (n+j+h) % 7 == 0
                            or not specified.issubset(topics.split())):
                        continue
                    fee = ceil(rate*minutes/60)
                    if coach_min is None or fee + price < coach_min[0]:
                        coach_min = fee + price, rate, v.rate, f"{vid}-C{j+1:02d}", h
                    fits = focus in topics.split()
                    why = f"可以针对你的{focus}做专项练习。" if fits else f"适合 {_rank(low)}–{_rank(high)} 球友。"
                    add(rank + (fee+price)*.025 - (13 if fits else 0), _row(
                        f"{vid}-C{j+1:02d}", "coach", teacher+"教练", f"{v.name} · {slot}",
                        f"擅长{'、'.join(topics.split())}。课费 {fee} 元，场地 {price} 元。",
                        why, price+fee, km, v, day, h, minutes))
            if "partner" not in options or not affordable(ceil(price/2)):
                continue
            for p in people:
                if (p["id"] == profile["id"] or h not in p["free"] or
                        (p.get("budget") is not None and ceil(price/2) > p["budget"]) or
                        (names and p["id"] not in names)):
                    continue
                gap = p["level"]-level
                if abs(gap) > 2 or (same_level and gap) or (higher and gap <= 0):
                    continue
                if requested and requested != p["style"] and not (requested == "双打" and p["style"] == "混双"):
                    continue
                travel = _km(p["lat"], p["lon"], v.lat, v.lon)
                if travel > 5:
                    continue
                match, similar = p["style"] == style, p["focus"] == focus
                why = ["水平相近" if gap else "同级", "都想练"+focus if similar else "可一起练球"]
                if match:
                    why.append("都喜欢"+style)
                add(rank + travel*1.8 + abs(gap)*5 - 6*match - 4*similar, _row(
                    f"{vid}-P{p['id']}", "partner", p["name"],
                    f"{_rank(p['level'])} · {p['style']} · {v.name} · {slot}",
                    f"{p['job']}，想练{p['focus']}。场地按两人平摊，费用向上取整。",
                    "，".join(why)+"。", ceil(price/2), km, v, day, h, minutes))

    def order(pair):
        score, row = pair
        first = row["price"] if by_price else row["distance"] if by_distance else 0
        return first, score, row["id"]

    groups = {k: [] for k in options}
    seen = set()
    for _, row in sorted(candidates, key=order):
        key = row["kind"], row["title"]
        if key not in seen:
            seen.add(key)
            groups[row["kind"]].append(row)
    # Keep at least one result of every matching kind for a mixed request.
    items = [group[j] for j in range(4) for group in groups.values() if j < len(group)]
    items = items[:6 if len(options) > 1 else 4]
    if options == ["coach"] and not items and coach_min:
        minimum, lesson, court, doc, h = coach_min
        notes.append(f"符合其余条件的 {minutes} 分钟私教含场地最低约 {minimum} 元（{doc}，{h:02d}:00）。")
        for m in range(((minutes-1)//5)*5, 9, -5):
            cost = ceil(lesson*m/60)+ceil(court*m/60)
            if affordable(cost):
                notes.append(f"可以改练 {m} 分钟，预计 {cost} 元，或把预算提高到 {minimum} 元。")
                break
        else:
            notes.append(f"可以把预算提高到 {minimum} 元，或改成单练。")
    elif not items:
        notes.append("没有同时符合条件的模拟推荐，可以调整时间、范围或预算。")
    if any(row["kind"] == "partner" for row in items):
        notes.append("搭子来自模拟约球意向，未核实到场。")
    if hour is None and any(row["hour"] not in free for row in items):
        notes.append("部分时段在惯常空闲时间以外，需另行确认。")
    notes.append("场馆、余位与报价均为模拟数据，距离按直线估算。")
    # Only describe a direction and area. Don't put either coordinate in the response.
    for item in items:
        venue=next(v for v in _VENUES if v.name==item["venue"])
        dy,dx=venue.lat-lat,(venue.lon-lon)*cos(radians(lat))
        direction=("北","东北","东","东南","南","西南","西","西北")[round(atan2(dx,dy)*4/pi)%8]
        item["direction"]=direction
        item["district"]=_AREAS[venue.area][1]
    return {"items": items, "note": "".join(notes)}
