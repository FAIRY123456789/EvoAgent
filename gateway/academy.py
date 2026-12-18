"""Deterministic demo athletes and a local retrieval index for training suggestions.

The axis names follow the November pitch. Scores, levels, observations and drills
are synthetic fixtures. No video is processed here and feedback never mints points.
"""
from collections import Counter
from dataclasses import dataclass
from math import log
from random import Random
import re


AXES = ("握拍", "发球", "步伐", "网前", "后场", "击球发力", "战术", "体能")
RANKS = tuple(f"L{i}" for i in range(9)) + tuple(f"P{i}" for i in range(1, 5))
NAMES = (
    "小屿 阿澈 柚子 北北 文森 千帆 小乔 洛洛 晨熙 小渡 思远 阿谷 "
    "沐风 初夏 星野 宁宁 秦川 乔木 海盐 苏打 小白 青禾 泡芙 清舟 "
    "阿越 落羽 小满 佳音 一然 子墨 南星 宁可 山竹 贝贝 阿欣 飞鱼 "
    "小七 一禾 安然 小石 舟舟 阿卓 羽桐 松子 云帆 晴天 朝雨 朵朵"
).split()
JOBS = (
    "产品设计师 软件工程师 研究生 运营策划 摄影师 律师 大学教师 咖啡师 "
    "建筑师 数据分析师 电商运营 中学教师 财务顾问 在校大学生 美术编辑 项目经理 "
    "产品经理 自由插画师 机械工程师 研究员 音乐教师 采购经理 创业者 文案策划"
).split()
GOALS = (
    "正反手切换时稳住拍面", "把短发球送到前发球线附近", "接杀后及时回位",
    "让网前球更贴网", "高远球稳定到底线", "让挥拍更连贯", "看准空当再变线", "多拍之后保持节奏",
)
OBSERVATIONS = (
    ("反手切换后拍面容易偏斜", "正手较稳，换握偶尔慢一拍", "正反手切换时拍面稳定"),
    ("短发球过网偏高", "发球弧线稳定，落点偶有偏移", "短发球落点集中"),
    ("出球后常停在原地，下一拍启动偏晚", "启动及时，连续移动时回位稍慢", "启动与回位衔接顺畅"),
    ("网前触球点偏低", "搓球较稳，变线偶尔冒高", "网前连续变线仍能压低弧线"),
    ("后场击球点容易落到身后", "高远球到位，吊球深浅有波动", "高远和吊球准备动作一致"),
    ("挥拍时手臂先动，转体偏晚", "转体顺畅，连续挥拍时节奏略散", "转体和挥拍衔接稳定"),
    ("回球路线比较单一", "能利用空当，连续变线偏少", "能随站位变化调整线路"),
    ("多拍末段步幅明显变小", "后半段回合的移动速度有波动", "前后几组的移动节奏接近"),
)


def customize(profile, self_scores, video_scores, goal):
    """Return a new profile. Production grade and assessment scales are not inferred."""
    for scores in (self_scores, video_scores):
        if (not isinstance(scores, (list, tuple)) or len(scores) != len(AXES)
                or any(type(v) is not int or not 0 <= v <= 100 for v in scores)):
            raise ValueError("八项能力都需要填写 0 到 100 的整数分。")
    if not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 40:
        raise ValueError("训练目标请填写 1 到 40 个字。")
    axes = []
    for name, own, video, remarks in zip(AXES, self_scores, video_scores, OBSERVATIONS):
        axes.append(dict(name=name, self=own, video=video, score=(2*own + 3*video + 2)//5,
                         observation=remarks[(video >= 55) + (video >= 75)]))
    ordered = sorted(axes, key=lambda a: (a["score"], a["video"]))
    return {**profile, "axes": axes, "goal": goal.strip(),
            "focus": ordered[0]["name"], "strength": ordered[-1]["name"]}


def people(locations):
    """Return 48 independent fictional profiles. No request or GPS data is stored."""
    if not locations:
        raise ValueError("至少需要一个模拟地标。")
    rng = Random(20261218)
    roster = []
    levels = [3, 4, 2, 5, 3, 1, 6, 2, 4, 5, 0, 3, 4, 7, 2, 3, 4, 5, 1, 6, 8, 4]
    for i, name in enumerate(NAMES):
        level = levels[i % len(levels)] if i < 44 else i - 35
        area = locations[i % len(locations)]
        style = ("双打", "单打", "混双", "双打", "单打")[i % 5]
        weak = (i * 5 + 2 + i // 8) % 8
        center = min(94, 40 + 5 * level)
        video = [min(99, center + rng.randint(-6, 11)) for _ in AXES]
        video[weak] = center - rng.randint(10, 18)
        own = [min(100, max(0, v + rng.randint(-10, 12))) for v in video]
        free = ((18, 19, 20), (8, 9, 18, 19), (10, 12, 19, 20), (14, 15, 16, 17),
                (12, 18, 19, 20), (8, 17, 18, 19), (9, 10, 19, 20))[i % 7]
        if not i:
            own = [76, 72, 53, 80, 65, 71, 63, 70]
            video = [73, 67, 41, 84, 62, 68, 60, 64]
        job = JOBS[i % len(JOBS)] if level < 9 else "模拟专业球员"
        p = dict(id=f"u{i+1:02}", name=name, level=level, rank=RANKS[level], job=job, style=style,
                 area=area["name"], free=list(free), budget=(100, 70, 50, 180, 120, 80, 60)[i % 7],
                 bio=f"{job}，常在{area['name']}附近打{style}。")
        for key in ("lat", "lon"):
            p[key] = round(area[key] + rng.uniform(-0.006, 0.006), 6) if i else area[key]
        roster.append(customize(p, own, video, style + GOALS[weak]))
    return roster


@dataclass(frozen=True)
class Drill:
    title: str
    keywords: str
    solo: str
    pair: str
    metric: str


# Each document supports both solo practice and a partner-fed variation.
LIBRARY = {
    "握拍": (
        Drill("正反手换握", "换握 转拍 握法 正反手", "在胸前轮换正反手握拍，停下看拍面朝向", "搭子交替送左右两侧，换握后轻挡回中路", "换握后拍面朝向正确"),
        Drill("平抽拍面控制", "平抽 平抽挡 拍面 抽球", "对着固定目标慢做平抽，挥至身前定格", "两人站中场直线平抽，先求回球在搭子的舒适范围", "拍面稳定且方向一致"),
        Drill("反手拇指支撑", "反手 拇指 握拍 松紧", "慢做反手挡球，挥拍后放松手指再复位", "搭子送反手位慢球，用短动作推向固定落点", "出拍后及时放松还原"),
    ),
    "发球": (
        Drill("短发球落点", "短发球 发小球 发球不过网 贴网", "在对角前发球线后放目标，发短球并回看落点", "搭子站接发位观察过网高度，每组交换发球", "短球落在对角目标区"),
        Drill("后场发球深度", "发高远 发长球 高远发球 发后场", "在对角有效发球区后沿设标志，比较发球弧线和落点", "搭子观察后沿落点，用手势反馈长短", "发球落在有效区后沿"),
        Drill("长短发球变化", "偷后场 发球变化 长短球 发球节奏", "用相同准备动作交替发前后两个目标区", "搭子先猜长短，再检查实际落点是否与预定一致", "发球落入预定区域"),
    ),
    "步伐": (
        Drill("接杀回位", "回位 接杀 接杀球 防守 启动 步法", "从中线分别向左右移动，模拟挡球，回到准备位再出发", "搭子向两侧轻送低球，每次挡回后先还原，再示意发下一球", "出球后赶在下一拍前回到准备位"),
        Drill("前后场衔接", "前后场 前后移动 上网步法 后退 后撤 网前步法 网前步伐 上网步伐 后场步伐 后场步法", "标出前场和后场两点，模拟上网、回中、转身后撤", "搭子交替送前后场球，每次移动经过中间准备位", "前后移动没有多余停顿"),
        Drill("四角启动", "四角 六点 步伐跑 米字 覆盖 分腿", "设四个方向标记，按顺序小步启动，每次回中停稳", "搭子随机指向四角，见手势再移动并还原", "启动方向正确且能停稳"),
    ),
    "网前": (
        Drill("搓球触点", "搓球 放网 小球 网前球 贴网球", "在网前自抛轻接，观察触点与网带的相对高度", "搭子送近网球，轻搓直线并观察过网高度", "触球位置稳定"),
        Drill("勾对角变线", "勾球 勾对角 网前变线", "对着斜线目标自抛练习，触球前保持相同准备动作", "搭子定点抛球，轮换放直线与勾对角", "出球方向与目标一致"),
        Drill("挑球解围", "挑球 挑后场 扑球 推扑", "自抛至网前低点，向后场标志轻挑后还原", "搭子一高一低送球，高点推扑、低点挑球", "根据触球高度选对出球方式"),
    ),
    "后场": (
        Drill("高远球深度", "高远球 正手高远 反手高远 底线 后场球", "在后场侧身移动后慢挥，定格检查击球点是否在身前上方", "搭子送高球，先回直线高远，再看击球点和落点", "击球点在身前上方"),
        Drill("吊球落点", "吊球 劈吊 滑板吊 头顶吊", "在后场模拟高远球准备，轻挥吊向网前两个目标", "搭子送固定高球，交替轻吊直线和对角", "出球方向与预定目标一致"),
        Drill("杀球与跟进", "扣杀 杀球 点杀 杀上网 下压", "做不跳起的下压挥拍，观察落地站位并准备上网", "搭子送高球，控制力度下压，准备处理下一拍网前球", "下压后及时还原"),
    ),
    "击球发力": (
        Drill("转体与挥拍衔接", "发力 发力链 转体 挥拍 动作脱节", "侧身做慢动作，先转体再带动挥拍，全程保持放松", "搭子慢送高球，轮换观察转体和挥拍的先后", "转体与出拍连贯"),
        Drill("短距离发力", "手指 手腕 弹击 平推 爆发力", "小幅度挥拍，在模拟触球时短暂收指再放松", "搭子近距离轻送球，用短动作将球推回指定位置", "短动作完成后顺畅还原"),
        Drill("头顶挥拍节奏", "力量 杀球没力 打不远 头顶球 引拍", "用慢动作串起引拍、转体和随挥，观察节奏是否连贯", "搭子送高球，轻松击向直线区域，比较连续两拍的节奏", "引拍和随挥没有停顿"),
    ),
    "战术": (
        Drill("双打轮转", "轮转 补位 双打站位 封网 抢网", "画出两人站位，模拟攻转守时从前后站位换到左右站位", "搭子喊进攻或防守，两人同时切换站位并互报覆盖区域", "轮转后各自覆盖不同区域"),
        Drill("空当选择", "线路 球路 变线 拉吊 空当 对抗", "在纸上画出对手站位，依次指出两个空当", "搭子在半场移动，先说出空当再把球送向那里", "根据站位选到空当"),
        Drill("接发前三拍", "接发球 接发 前三拍 发接发 抢攻", "在接发位分别模拟放网与推腰，推演下一拍应覆盖的区域", "搭子发短球，接发后再跟一拍，每组交换发接发", "第三拍前已做好准备"),
    ),
    "体能": (
        Drill("多拍节奏", "耐力 多拍 续航 体力 体能", "用舒适速度做两点移动，记录开头和结尾的回位次数", "与搭子做轻松半场连续球，记录各轮稳定回球次数", "在舒适节奏下保持动作稳定"),
        Drill("反应与启动", "反应 速度 脚下 变速", "借助随机提示音做原地启动，走回起点再等下一次提示", "搭子举拍示意方向，小步移动后回到中线", "听到或看到提示才启动"),
        Drill("节奏恢复", "恢复 疲劳 后半程 掉速 跑不动", "交替慢走和小幅挥拍，比较两轮结束时的节奏", "慢速半场对拉，组间散步交流上一组的节奏", "末段仍能从容还原"),
    ),
}

_WARM = dict(id="EV-W", title="热身与试拍", text="慢走一圈，活动手腕和肩膀，再用小步移动配合轻挥拍。感觉不适就暂停。")
_REVIEW = dict(id="EV-R", title="放松与记录", text="放下球拍慢走，记下本次完成情况和主观感受。下次尽量用相同角度、球路和节奏复测。")
_INDEX = {f"EV-{i+1}{j+1}": (axis, drill) for i, axis in enumerate(AXES)
          for j, drill in enumerate(LIBRARY[axis])}


def _document(key):
    axis, drill = _INDEX[key]
    return dict(id=key, title=drill.title, text=(
        f"{axis}专项。单练时，{drill.solo}。有搭子时，{drill.pair}。复测时记录{drill.metric}的次数。"))


def knowledge():
    """Public synthetic corpus. Its ids are stable across profiles and sessions."""
    return [dict(_WARM), *(_document(k) for k in _INDEX), dict(_REVIEW)]


def _grams(s):
    return {word[i:i+2] for word in re.findall(r"[\u3400-\u9fff]+", s) for i in range(len(word)-1)}


_VOCAB = {k: _grams(f"{axis} {d.title} {d.keywords} {d.solo} {d.pair} {d.metric}")
          for k, (axis, d) in _INDEX.items()}
_FREQUENCY = Counter(word for terms in _VOCAB.values() for word in terms)
_IDF = {w: log((1+len(_INDEX))/(1+n)) for w, n in _FREQUENCY.items()}
_LEXICON = {term: key for key, (_, d) in _INDEX.items() for term in [d.title, *d.keywords.split()]}
_TOPIC = re.compile("|".join(sorted(set(_LEXICON) | set(AXES) | {"步法"}, key=lambda s: (-len(s), s))))
_NEGATION = re.compile(r"(?:不想|不练|不打|不需要|不要|不用|跳过|避开|别练|先不|取消|除去|不考虑)(?:再|多|加|练习?|训练|安排|强化|我的){0,3}$")


def _topics(text):
    """Use longest matches so 接发球 and 发球, for example, do not collide."""
    requested, excluded, drills = [], set(), set()
    for m in _TOPIC.finditer(text):
        term = m.group()
        key = _LEXICON.get(term)
        axis = _INDEX[key][0] if key else ("步伐" if term == "步法" else term)
        if (_NEGATION.search(text[:m.start()]) or
                re.match(r"(?:就)?(?:不练|先跳过|不想练|暂时不练)", text[m.end():])):
            excluded.add(axis)
        else:
            requested.append(axis)
            if key:
                drills.add(key)
    return requested, excluded, drills


def _retrieve(text, p, count):
    """Deterministic content ranking. Direct requests outrank goals and deficits."""
    requested, exclude, chosen = _topics(text)
    goals, _, preference = _topics(p["goal"])
    scores = {a["name"]: a["score"] for a in p["axes"]}
    query = _grams(text)
    target = _grams(p["goal"])

    singles = "单打" in text or (p["style"] == "单打" and not re.search("双打|混双|轮转|补位", text))

    def relevance(key):
        axis, _ = _INDEX[key]
        terms = _VOCAB[key]
        lexical = sum(_IDF[t] for t in sorted(terms & query))
        prior = sum(_IDF[t] for t in sorted(terms & target))
        return (180*(key in chosen) + 150*(axis in requested) + min(16, lexical)
                + 24*(axis in goals) + 5*(key in preference) + min(5, prior)
                + (100-scores[axis]) * .85 + (axis == p["focus"])*12)

    keys = sorted((k for k, (axis, d) in _INDEX.items()
                   if axis not in exclude and not (singles and d.title == "双打轮转")),
                  key=relevance, reverse=True)
    if not keys:
        raise ValueError("没有可用的训练方向，请指定一项想练的能力。")
    selected = [keys[0]]
    # When the user names more than one axis, cover each before adding variations.
    for axis in dict.fromkeys(requested):
        if len(selected) >= count:
            break
        if axis in exclude or any(_INDEX[k][0] == axis for k in selected):
            continue
        selected.append(next(k for k in keys if _INDEX[k][0] == axis))
    selected.extend([k for k in keys if k not in selected][:count-len(selected)])
    return selected, requested, goals


def _rounds(level, feedback, gentle):
    if gentle:
        return "慢做 20 秒，余下 40 秒用来休息或观察"
    if feedback == "轻松" and level < 3:
        return "每分钟慢练 30 秒，休息 30 秒，一次只改一个细节"
    if feedback == "轻松":
        return "每分钟练 35 秒，休息 25 秒，下一轮再换一个落点"
    if level < 3:
        return "每分钟慢练 25 秒，休息 35 秒，只盯一个动作"
    if level < 6:
        return "每分钟练 30 秒，留 30 秒休息并看落点"
    return "每分钟练 35 秒，休息 25 秒，交替处理不同方向"


def recommend(text, profile, minutes=60, solo=False, feedback=""):
    """Retrieve a traceable session skeleton. Injury screening belongs to the caller."""
    if type(minutes) is not int or not 10 <= minutes <= 120:
        raise ValueError("练习时长需要是 10 至 120 分钟的整数。")
    if feedback not in ("轻松", "合适", "吃力", ""):
        raise ValueError("未知的训练感受。")
    solo = solo or bool(re.search(r"单练|独练|自己练|一个人练|没(?:有)?(?:人|搭子|搭档|球友)",
                                  re.sub(r"(?:不想|不要|不|别)单练", "", text)))
    mood = bool(re.search(r"低落|没信心|失落|没动力|沮丧|连输|输球|心情不好|挫败|不开心|焦虑|压力大", text))
    tired = bool(re.search(r"累|疲劳|轻松点|轻一点|轻量|放松|没精神|状态不好|没力气|休闲", text))
    gentle = tired or mood or feedback == "吃力"
    count = 1 if minutes < 20 else (2 if minutes < 70 else 3)
    selected, requested, goals = _retrieve(text, profile, count)
    focus = _INDEX[selected[0]][0]
    primary = next(a for a in profile["axes"] if a["name"] == focus)
    if focus in requested:
        why = f"这次按你的要求，先练{focus}。"
    elif focus == profile["focus"]:
        why = f"{focus}是目前得分较低的一项，先从这里入手。"
    elif focus in goals:
        why = f"结合你的训练目标，今天先练{focus}。"
    else:
        why = f"根据这次的要求和能力分布，先练{focus}。"
    why += (f"你的{focus}自评 {primary['self']}，模拟视频 {primary['video']}，"
            f"综合 {primary['score']} 分。模拟观察显示，{primary['observation']}。")
    if mood:
        tip = "这次先放下比分。找回一拍顺手的感觉，就值得记下来。"
    elif gentle:
        tip = "今天可以少做几轮，多留时间休息。动作变形就停下来。"
    elif feedback == "轻松":
        tip = "上次感觉轻松，今天可以加一点落点变化，先保持动作稳定。"
    elif feedback == "合适":
        tip = "沿用上次舒服的节奏，看看最后一组还能不能保持动作质量。"
    else:
        tip = f"{profile['strength']}是你的相对强项。今天留意一个细节就好，每组只改这一处。"
    if profile["strength"] == focus and not gentle and not feedback:
        tip = "把同一个动作做得更稳定也很有价值。每轮只改一处细节。"
    warm = max(2, min(12, round(minutes * .15)))
    end = max(2, min(10, round(minutes * .1)))
    main = minutes - warm - end
    # The first skill gets the longest block. All shown minutes include rest.
    weights = {1:[1], 2:[.58, .42], 3:[.42, .32, .26]}[len(selected)]
    durations = [round(main*w) for w in weights]
    durations[0] += main - sum(durations)
    steps, sources = [], []

    def add(doc, duration, detail):
        steps.append(dict(title=doc["title"], minutes=duration, detail=detail, source=doc["id"]))
        sources.append(dict(doc))

    add(_WARM, warm, _WARM["text"])
    pace = _rounds(profile["level"], feedback, gentle)
    for k, duration in zip(selected, durations):
        drill = _INDEX[k][1]
        action = drill.solo if solo else drill.pair
        detail = f"{action}。{pace}。"
        if duration >= 10:
            detail += "每 5 分钟留出最后 1 分钟喝水、回看。"
        add(_document(k), duration, detail)
    metric = _INDEX[selected[0]][1].metric
    review = f"在「{_INDEX[selected[0]][1].title}」的第一组和最后一组各选 5 次，分别记录{metric}的次数。"
    add(_REVIEW, end, "慢走放松，记下今天的感受。" + review)
    return dict(focus=focus, why=why, tip=tip, review=review, steps=steps, sources=sources)
