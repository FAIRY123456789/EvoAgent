"""A private, session-scoped playground. All registries and actions are synthetic."""
from datetime import date, datetime, timedelta
import re
import secrets
from threading import Lock
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from . import academy, nearby, guide
from .contracts import need
from .deepseek_demo import valid_sentence
from .meter import SHANGHAI

PLACES=nearby.locations()
PEOPLE=academy.people(PLACES)
ROSTER={p['id']:p for p in PEOPLE}
PAUSE=re.compile('疼|扭伤|拉伤|受伤|受了伤|不舒服|头晕|胸闷|肌肉痛|膝.*痛|手腕.*痛|肩.*痛|脚.*痛|伤病|崴了|有伤|腰痛|肘痛')
WEEK='一二三四五六日'


class Request(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    action:Literal['select','edit','ask','choose','finish','reset','place','undo','browse','unplan']
    id:str=Field('',max_length=90)
    text:str=Field('',max_length=500)
    goal:str=Field('',max_length=40)
    selfScores:list[int]=Field(default_factory=list,max_length=8)
    videoScores:list[int]=Field(default_factory=list,max_length=8)
    lat:float|None=Field(None,ge=-90,le=90)
    lon:float|None=Field(None,ge=-180,le=180)
    kind:Literal['venue','partner','event','coach','all']='all'
    ticket:str=Field('',max_length=60)


def today():
    return datetime.now(SHANGHAI).date()


def when(text, base):
    # Consider the requested destination after "today something came up".
    target=re.split('改到|改成|挪到|推到|换到|放到|还是|调整到',text)[-1]
    match=re.search(r'(?:(\d{4})[-年])?(\d{1,2})[-月/](\d{1,2})[日号]?',target)
    if match:
        try:
            d=date(int(match[1] or base.year),int(match[2]),int(match[3]))
        except ValueError:
            need(False,422,'日期好像不对，可以说“明晚”或“周六”。')
        need(base<=d<=base+timedelta(days=30),422,'模拟日历支持今天起 30 天，请换个日期。')
        return d
    m=re.search(r'(下|本|这)?(?:个)?(?:星期|周|礼拜)([一二三四五六日天末])(?!次|场|节|天)',target)
    if m:
        ix=6 if m[2]=='天' else 5 if m[2]=='末' else WEEK.index(m[2])
        delta=ix-base.weekday()
        return base+timedelta(days=delta+7 if m[1]=='下' else delta%7)
    if '下周' in target:
        return base+timedelta(days=7-base.weekday())
    for word,n in [('大后天',3),('后天',2),('后晚',2),('明',1),('今',0)]:
        if word in target and (word!='明' or re.search('明[早天日晚上]',target)):
            return base+timedelta(days=n)
    return None


def parse(text,p,prev,base):
    t=re.sub(r'\s+','',text).replace('：',':')
    day=when(t,base)
    follow=prev and (not day or re.search('改|挪|还是|换|推|刚才|这次|那个|照旧|那就|呢',t))
    old=prev if follow else {}
    day=day or date.fromisoformat(old.get('day',base.isoformat()))
    nt=re.sub(r'(?:近|松|慢|少|早|晚|远|小|轻|便宜|难|快|多|久|高|低)一点|一点[儿都也]|有一点','',t)
    nt=nt.replace('十二点','12点').replace('十一点','11点').replace('十点','10点').replace('两点','2点')
    for i,c in enumerate('一二三四五六七八九',1):
        nt=nt.replace(c+'点',str(i)+'点')
    h=re.search(r'(?<!\d)(\d{1,2})(?:点|时(?!间)|:)(半|\d{1,2})?',nt)
    hour=old.get('hour')
    if h:
        hour=int(h[1])
        need(0<=hour<24 and h[2] in (None,'00','0'),422,'模拟球馆按整点排期，请选一个整点，例如明晚七点。')
        if hour<12 and re.search('晚|下午|夜',nt): hour+=12
    elif '早' in t or '上午' in t: hour=9
    elif '下午' in t: hour=15
    elif '晚' in t: hour=19
    elif '几点' in t or '开放时间' in t: hour=None
    dur=re.search(r'(\d+(?:\.\d+)?)个?(分钟|小时|钟头|分(?!钱|摊|享|配|析|数|级))',t)
    minutes=old.get('minutes',60)
    if dur and len(dur[1])>6:need(False,422,'请填写 10 至 120 分钟的训练时长。')
    if dur:
        minutes=int(float(dur[1])*(60 if dur[2] in ('小时','钟头') else 1))
    elif '一个半小时' in t:minutes=90
    elif '半小时' in t: minutes=30
    elif '一小时' in t or '一个小时' in t: minutes=60
    elif '两小时' in t or '两个小时' in t:minutes=120
    need(10<=minutes<=120,422,'一次计划支持 10 到 120 分钟，想留多久给这次练习？')
    money=re.search(r'(\d+)(?:元|块)',t) or re.search(r'(?:预算|人均|[￥¥])(?:是|为|在|有|不超(?:过)?)?(\d+)(?![\d分时公])',t)
    budget=old.get('budget',p['budget'])
    if money:budget=min(100000,int(money[1]))
    if re.search('不花钱|免费|零预算',t): budget=0
    if re.search('不限预算|预算不限|不考虑价格',t): budget=None
    radius=re.search(r'(\d+(?:\.\d+)?)(?:公里|千米|km)',t,re.I)
    solo=bool(re.search('在家|家里|单练|独练|自己练|独自|一个人|单人|没(?:有)?搭档|搭档.*(走|不来)|不找(人|搭子)',t))
    if re.search('找.{0,3}(搭子|人|球友)|约个|约人',t) and not re.search('不找|不约',t):solo=False
    kind='all'
    if re.search('教练|私教|陪练',t) and not re.search('不要教练|不找教练',t):kind='coach'
    elif re.search('活动|球局|组局|拼场|比赛报名|俱乐部',t):kind='event'
    elif not solo and re.search('球友|搭子|搭档|谁|约人|伙伴|找人|一起打|有.{0,3}人|匹配人',t):kind='partner'
    elif re.search('场[地馆]|球馆|球场|营业|开门|关门|闭馆|开放|订场|几点开|哪里打',t):kind='venue'
    elif follow and re.search('便宜|近点|那就|预算|换一|附近|呢|改为|只要|人均|以内|分钟|第[一二三四]',t):kind=old['kind']
    if solo:kind='venue'
    if kind=='all' and follow:
        solo=old.get('solo',False)
        if solo:kind='venue'
    place=next((x for x in PLACES if x['name'] in t),None)
    return dict(day=day.isoformat(),hour=hour,minutes=minutes,budget=budget,solo=solo,
                kind=kind,radius=float(radius[1]) if radius else old.get('radius'),place=place)


def entry(p,text,d,h,minutes,solo,feedback):
    try:
        r=academy.recommend(text,p,minutes=minutes,solo=solo,feedback=feedback)
    except ValueError as exc:
        need(False,422,str(exc))
    assert sum(step['minutes'] for step in r['steps'])==minutes
    return dict(r,key=secrets.token_hex(12),day=d,hour=h,minutes=minutes,solo=solo,choice=None)


def week_plan(p,text,settings,feedback,count=3):
    start=date.fromisoformat(settings['day'])
    hour=settings['hour'] if settings['hour'] is not None else min(p['free'],key=lambda v:abs(v-19))
    weak=sorted(p['axes'],key=lambda a:a['score'])
    one=entry(p,text,settings['day'],hour,settings['minutes'],settings['solo'],feedback)
    plan=[one]
    if count>1:
        _,exclude,_=academy._topics(text)
        options=[a['name'] for a in weak if a['name']!=one['focus'] and a['name'] not in exclude]
        for i in range(1,count):
            offset=i if count==7 else round(6*i/count)
            topic=one['focus'] if i==count-1 or not options else options[(i-1)%len(options)]
            part=entry(p,'专项练习'+topic,(start+timedelta(days=offset)).isoformat(),hour,
                       settings['minutes'],settings['solo'],feedback)
            if i==count-1:
                part['tip']='今天复测。用第一课相同的动作、机位和次数，比较两次记录。'+part['tip']
                part['steps'][-1]['detail']='对比第一课。'+part['steps'][-1]['detail']
            plan.append(part)
    return plan


class Companion:
    def __init__(self):
        self.lock=Lock()
        self.records={}
        self.active=PEOPLE[0]['id']
        self.pending=None
        self.last=None
        self.paused=False

    @property
    def record(self):
        if self.active not in self.records:
            p=ROSTER[self.active]
            q=parse('',p,None,today())
            loc=next((x for x in PLACES if x['name']==p['area']),PLACES[0])
            self.records[self.active]=dict(profile=p,location=loc,feedback='',history=[],
                                           plan=week_plan(p,'',q,''),saved=False)
        return self.records[self.active]

    def state(self,full=False):
        r=self.record
        base=dict(r,today=today().isoformat(),location={k:r['location'][k] for k in ('name','id')})
        if full:base.update(people=PEOPLE,places=PLACES)
        return base

    def respond(self,b):
        need(self.lock.acquire(blocking=False),409,'上一条请求还在处理中。')
        try:
            r=self.record
            if b.action=='select':
                need(b.id in ROSTER,422,'请选择一位模拟球友。')
                self.active=b.id
            elif b.action=='edit':
                need(valid_sentence(b.goal) and not PAUSE.search(b.goal),422,'请填写不含个人信息的羽球练习目标。')
                need(len(b.selfScores)==len(b.videoScores)==8 and
                     all(0<=v<=100 for v in b.selfScores+b.videoScores),422,'请逐项填写 0 至 100 分。')
                try:
                    r['profile']=academy.customize(r['profile'],b.selfScores,b.videoScores,b.goal)
                except ValueError:
                    need(False,422,'请检查目标和八项模拟评分。')
                if not r['saved']:
                    p=r['profile']
                    r['plan']=week_plan(p,'',parse('',p,None,today()),r['feedback'])
            elif b.action=='place':
                if b.id=='device':
                    need(b.lat is not None and b.lon is not None,422,'未收到定位。')
                    r['location']=dict(id='device',name='我的附近',lat=round(b.lat,2),lon=round(b.lon,2))
                else:
                    place=next((x for x in PLACES if str(x['id'])==b.id),None)
                    need(place,422,'请选择一个模拟片区。')
                    r['location']=place
            elif b.action in ('ask','browse'):
                need(valid_sentence(b.text),422,'请输入一句羽球需求，请勿填写电话或密钥。')
                return self.ask(b)
            elif b.action=='choose':
                d=self.pending
                need(d and d['ticket']==b.ticket and not self.paused,409,'方案已更新，请重新查询。')
                item=next((i for i in d['items'] if i['id']==b.id),None)
                need(item or (not b.id and d['canSave']),422,'请选择本次查询中的可用方案。')
                sessions=d['sessions']
                first=sessions[0]
                if item:
                    first.update(choice=item,day=item['day'],hour=item['hour'])
                if len(sessions)==1:
                    sessions+= [x for x in r['plan'][1:] if x['day']!=first['day']]
                    sessions.sort(key=lambda x:x['day'])
                r.update(plan=sessions,saved=True)
            elif b.action=='finish':
                need(r['plan'] and not self.paused and b.id in ['轻松','合适','吃力'],422,'请先选择本次体验感受。')
                need(b.ticket==r['plan'][0]['key'],409,'本次训练已记录。')
                session=r['plan'].pop(0)
                r['history']=[dict(day=session['day'],focus=session['focus'],minutes=session['minutes'],
                                   cost=(session['choice'] or {}).get('price',0),feedback=b.id)]+r['history'][:11]
                r['feedback']=b.id
                if not r['saved']:
                    for i,x in enumerate(r['plan']):
                        r['plan'][i]=entry(r['profile'],x['focus'],x['day'],x['hour'],x['minutes'],x['solo'],b.id)
            elif b.action=='unplan':
                need(r['plan'] and r['plan'][0]['key']==b.ticket,409,'计划已变化。')
                r['plan'].pop(0)
            elif b.action=='undo':
                self.pending=None
            self.pending=None
            self.last=None
            if b.action in ('select','reset'):self.paused=False
            return self.state()
        finally:
            self.lock.release()

    def ask(self,b):
        r=self.record
        p=r['profile']
        text=b.text.strip()
        self.pending=None
        if PAUSE.search(text) or self.paused:
            self.paused=True
            return dict(message='先暂停这次练习，不安排球局。身体不适时请及时寻求专业帮助。',origin='已暂停安排',paused=True)
        if re.fullmatch('取消(本次|调整|计划|安排)?|算了|不改了',text):
            self.last=None
            return dict(message='已放下这次建议，训练计划保持原样。',origin='未调用模型')
        if re.search('我(现在)?在哪|当前位置|我的位置|所在位置|我的定位',text) and not re.search('附近|场馆|搭子|场地|球馆',text):
            return dict(message='当前匹配起点是'+r['location']['name']+'。点击左上角的位置可以切换片区或授权使用设备的大致位置。',origin='位置设置')
        text=re.sub('不(?:想|要|愿意)?(?:一个人练|单练|独练|自己练)','想与人配合',text)
        prev=self.last
        if not prev and r['plan'] and re.search('改|推迟|挪|提前|有事|临时|不去|没空|下次',text):
            prev=dict({k:r['plan'][0][k] for k in ('day','hour','minutes','solo')},kind='all')
        weekly=bool(re.search('一周|这周(?![末一二三四五六日天])|周计划|本周(?![末一二三四五六日天])|每周|下周计划|未来七天|7天|三次',text))
        count=3 if weekly else 1
        times=re.search(r'([1-7一二三四五六七两])(?:次|场|节)',text)
        if times and weekly:
            v=times[1].replace('两','二')
            count=int(v) if v.isdigit() else '一二三四五六七'.index(v)+1
        if weekly:prev=None
        q=parse(text,p,prev,today())
        if b.action=='browse':q['kind']=b.kind
        if re.search('今天.*(有事|没空|不练|不去|临时加班|去不了|来不了)',text) and when(text,today()) in (None,today()):
            q['day']=(today()+timedelta(days=1)).isoformat()
        if q['place'] is None and prev and not re.search('换位置|我的附近',text):
            q['place']=prev.get('place')
        loc=q['place'] or r['location']
        more=bool(re.search('改|有事|接着|换|再来|便宜|预算|呢|近点|继续|这家|那里|人均|那天|少一点|分钟',text))
        if prev and more and not academy._topics(text)[0]:
            topic=prev.get('focus','')+' '+text
        else:
            topic=text
        sessions=week_plan(p,topic,q,r['feedback'],count)
        first=sessions[0]
        kind=q['kind']
        home_mode=bool(re.search('家里|在家|不去球馆|无场地|没有场地',text))
        if home_mode:
            for session in sessions:
                session.update(solo=True,focus='握拍',why='没有可用球场时，改用原地手指换握练习。',tip='收起球拍，不在室内大幅挥拍。')
                for step in session['steps'][1:-1]:
                    step.update(title='原地换握模拟',detail='用折起的毛巾模拟拍柄，缓慢做正反手转换，每分钟练 20 秒，休息 40 秒。',source='EV-H')
                session['steps'][0]['detail']='原地慢走，轻轻活动手指。'
                session['review']='比较开始和结束时各 5 次换握的流畅程度。'
                session['steps'][-1]['detail']=session['review']
                session['sources']=[dict(id='EV-H',title='无场地练习',text=session['steps'][1]['detail'])]
                for step in session['steps']:step['source']='EV-H'
            found=dict(items=[],note='已跳过附近服务。请先确认有足够的安全活动空间。')
        else:
            q['venue']=nearby.named_venue(text)
            if prev and more and not q['venue'] and not re.search('别家|换.*馆|其他|附近',text):
                q['venue']=prev.get('venue','')
            query=text if not q['venue'] or q['venue'] in text else q['venue']+' '+text
            if prev and more and kind=='coach' and prev.get('specialty') and not academy._topics(text)[0]:
                query+=' '+prev['specialty']
            if kind=='coach' and academy._topics(query)[0]:q['specialty']=first['focus']
            found=nearby.search(query,p,PEOPLE,day=q['day'],hour=q['hour'],minutes=q['minutes'],
                lat=loc['lat'],lon=loc['lon'],budget=q['budget'],kind=kind,radius=q['radius'])
        items=found['items']
        if '便宜' in text or '最省' in text: items.sort(key=lambda x:x['price'])
        if '最近' in text or '近点' in text: items.sort(key=lambda x:x['distance'])
        training=kind=='all' or q['solo'] or weekly or home_mode or bool(re.search('练习|训练|训练计划|制定|安排|一起练|单练|想练|怎么练',text))
        if b.action=='browse': training=False
        if re.search('怎么打|怎么握|技巧|怎么发|为什么|如何打|怎么提高|怎么接|如何练|怎么练好',text):
            training=True
        q['focus']=first['focus']
        self.last=q
        note=found.get('note','')
        if not items and not note:note='没有匹配的模拟时段。可以换个时间或调整预算。'
        ctx=dict(需求=text,身份={k:p[k] for k in ('rank','goal','style','focus','strength')},
                 模拟测评=p['axes'] if training else [],本次重点=first['focus'],
                 上一轮={k:prev.get(k) for k in ('day','hour','focus','kind','venue','budget')} if prev else None,
                 模拟训练记录=r['history'][:3],当前安排=[{k:x[k] for k in ('day','hour','focus','minutes')} for x in r['plan']],
                 能力={a['name']:a['score'] for a in p['axes']},上次反馈=r['feedback'],
                 模拟时段={k:q[k] for k in ('day','minutes','hour','budget','solo')},筛选说明=note,
                 候选=[{k:v for k,v in i.items() if k in ('id','title','subtitle','detail','price','why','venue','hour','distance','district')} for i in items],
                 训练知识=first['sources'][:3] if training else [],
                 计划=[dict(focus=x['focus'],day=x['day'],hour=x['hour'],minutes=x['minutes'],tip=x['tip'],
                          steps=[dict(title=s['title'],minutes=s['minutes']) for s in x['steps']])
                     for x in sessions] if training else [])
        if b.action=='ask':
            result,origin=guide.explain(ctx)
        else:result,origin={},'附近知识库'
        if result.get('pick') and not re.search('最近|近点|便宜|最省',text):
            items.sort(key=lambda x:x['id']!=result['pick'])
        emotional=bool(re.search('难过|心情|沮丧|焦虑|好累|打不好|挫败|没信心|输了|压力|郁闷',text))
        fallback=('今天不用证明什么，先找回一次舒服的触球。' if emotional else '')
        if training:
            fallback+=first['why']
        elif items:fallback+=items[0]['why']
        else:fallback+=note
        message=result.get('reply') or fallback
        self.pending=dict(ticket=secrets.token_hex(12),sessions=sessions,items=items,canSave=training)
        return dict(self.pending,origin=origin,trace=result.get('trace'),message=message,kind=kind,area=loc['name'],day=q['day'],
                    budget=q['budget'],minutes=q['minutes'],note=note if note!=message else '',training=training)
