package lab.application;

import lab.domain.Types.*;
import java.time.*;
import java.time.temporal.TemporalAdjusters;
import java.util.*;
import java.util.regex.*;
import static lab.domain.Types.*;

public final class Rules {
    public record Fields(List<Move> moves, List<String> keep, List<Window> windows, Intent intent) {}
    public record Input(PlanSnapshot snapshot, String snapshotHash, String text, Fields fields, Strategy strategy) {}
    private static final Pattern DATE=Pattern.compile("\\d{4}-\\d\\d-\\d\\d|(?:下|本|这)?(?:周|星期|礼拜)[一二三四五六日天]|今天|今日|今晚|明天|明早|明晚|后天");
    private static final Pattern MINUTES=Pattern.compile("([0-9一二两三四五六七八九十]+)\\s*(?:分钟|分[钟钟]?钟?)");
    private static final Pattern CLAIM=Pattern.compile("(?:已练|做了|练了|打了|完成了?)\\s*([0-9一二两三四五六七八九十]+)组");
    private static final Pattern SPLIT=Pattern.compile("(?:先挪|先移|只挪|只移|先练|先做)([0-9一二两三四五六七八九十]+)组");
    private static int number(String raw) {
        if (raw.matches("[0-9]{1,4}")) return Integer.parseInt(raw);
        String v=raw.replace("两","二");
        String cn="零一二三四五六七八九";
        if (v.matches("[一二三四五六七八九]?十[一二三四五六七八九]?"))
            return (v.startsWith("十") ? 1 : cn.indexOf(v.charAt(0)))*10 + (v.endsWith("十") ? 0 : cn.indexOf(v.charAt(v.length()-1)));
        if (v.length()==1 && cn.contains(v)) return cn.indexOf(v);
        throw new IllegalArgumentException("NUMBER");
    }
    static LocalDate day(LocalDate now, String raw) {
        if (raw.matches("\\d{4}-.*")) return LocalDate.parse(raw);
        if (raw.startsWith("今")) return now;
        if (raw.startsWith("明")) return now.plusDays(1);
        if (raw.equals("后天")) return now.plusDays(2);
        DayOfWeek d=DayOfWeek.of("一二三四五六日".indexOf(raw.replace('天','日').charAt(raw.length()-1))+1);
        if (raw.startsWith("下")) return now.with(DayOfWeek.MONDAY).plusWeeks(1).with(d);
        if (raw.startsWith("本") || raw.startsWith("这")) return now.with(d);
        return now.with(TemporalAdjusters.nextOrSame(d));
    }
    private static ChangeRequest issue(Intent i, PlanSnapshot s, String code, String question) {
        return new ChangeRequest(i,List.of(),List.of(),s.windows(),List.of(),code,question);
    }
    public static boolean simple(Input in, ChangeRequest r) {
        if (in.fields()!=null || r.issue()!=null && !r.issue().equals("CHOOSE_ONE")) return true;
        if (!r.moves().isEmpty() && r.moves().stream().allMatch(m ->
                in.snapshot().left(in.snapshot().task(m.taskId())).isEmpty())) return true;
        return r.moves().size()==1 && r.moves().getFirst().days().size()==1
                && !in.text().matches(".*(剩下|剩余|原来|如果|测评|没打完|不够|那个|之前|余下).*");
    }
    public ChangeRequest parse(Input in) {
        PlanSnapshot s=in.snapshot();
        String text=Objects.toString(in.text(),"").strip().replaceAll("\\s+","");
        Intent intent=text.matches(".*(能否|够吗|够不够|放得下|可以吗|行吗|能放下|试算|如果|能不能|只问|[?？]|吗$).*")
                ? Intent.PREVIEW : Intent.ADJUST;
        if (text.matches(".*(疼|痛|扭伤|拉伤|不适|受伤|伤了|负伤|崴|不舒服).*")) return issue(intent,s,"PAIN",null);
        if (text.matches(".*(取消|不改了|算了|不用调整|别改了).*")) return issue(intent,s,"CANCEL",null);
        if (in.fields()!=null) {
            Fields f=in.fields();
            return new ChangeRequest(f.intent(),f.moves(),f.keep(),f.windows().isEmpty()?s.windows():f.windows(),List.of(),null,null);
        }
        if (text.matches(".*(杀球|吊球|搓球|发球|平抽|反手|扣球|挥拍).*"))
            return issue(intent,s,"UNKNOWN_TASK","计划中没有这项练习，请选择已有任务。");
        if (text.matches(".*(删|取消锁定|解锁|去掉|移除|多加|加练|加量|换动作).*"))
            return issue(intent,s,text.contains("锁")?"LOCKED":"UNAUTHORIZED",null);
        if (text.matches(".*(不要|别|不许|不能|不用|不想)(把[^，。]*?)?(挪|改|移|放|调|排|提前|练|安排).*") ||
                text.matches(".*(不去|不行|没空|不方便|不要周|别放|不放|不挪|别动高远).*") )
            return issue(intent,s,"AMBIGUOUS","请在表单选择允许改动的日期和任务。");
        try { return extract(s,text,intent,false); }
        catch (DateTimeException | IllegalArgumentException ex) { return issue(intent,s,"AMBIGUOUS","请核实日期和数量。"); }
    }
    // A user can ask for ideas without specifying every task or date. Unresolved
    // choices are strictly read-only and scoped to existing simulated slots.
    ChangeRequest exploratory(Input in) {
        String text=in.text().strip().replaceAll("\\s+","").replace("今晚","今天").replace("明晚","明天");
        try { return extract(in.snapshot(),text,Intent.PREVIEW,true); }
        catch (DateTimeException | IllegalArgumentException ex) {
            return issue(Intent.PREVIEW,in.snapshot(),"AMBIGUOUS","请核实日期和数量。");
        }
    }
    private ChangeRequest extract(PlanSnapshot s, String text, Intent i, boolean exploratory) {
        LocalDate today=s.today();
        Map<LocalDate,Window> windows=new LinkedHashMap<>();
        s.windows().forEach(w -> windows.put(w.day(),w));
        List<LocalDate> targets=new ArrayList<>();
        boolean advance=text.matches(".*(挪过来|移过来|提前|先挪|先练|挪到今天|放到今天).*")
                && text.matches(".*(明天|明早|明晚).*");
        boolean solo=text.matches(".*(自己练|单人|独练|独自).*");
        boolean rest=text.matches(".*(没打完|没练完|剩下|剩余|余下|余量|补上|补练).*");
        boolean chooseOne=text.matches(".*(任选一项|二选一|只挑一项).*");
        Set<String> keep=new TreeSet<>();
        for (Task t:s.tasks()) if (t.locked()) keep.add(t.id());
        LocalDate last=today;
        for (String clause : text.split("[，。！,；;]")) {
            Matcher dates=DATE.matcher(clause);
            LocalDate on=today;
            boolean hasDate=false;
            while (dates.find()) {
                hasDate=true;
                on=day(today,dates.group());
                if (clause.matches(".*(别动|不动|保留|保持).*")) { last=on; continue; }
                if (advance && on.equals(today.plusDays(1)) && clause.matches(".*(提前|过来|自己练|单人|今天).*")) continue;
                if (clause.matches(".*(留明天|留在明天|留到明天).*") && on.equals(today.plusDays(1))) continue;
                if (!on.equals(today) || clause.matches(".*(挪|移|放|改|提前).*(今).*")) {
                    if (!targets.contains(on)) targets.add(on);
                    last=on;
                }
            }
            if (clause.matches(".*(那天原来|原来.*别动|保持不变|那天.*不动|锁定那项).*")) {
                LocalDate preserve=hasDate?on:last;
                for (Task t:s.tasks()) if (t.blocks().stream().anyMatch(b -> t.date(b).equals(preserve))) keep.add(t.id());
            }
            Window w=windows.get(on);
            if (w==null) continue;
            Matcher minutes=MINUTES.matcher(clause);
            int sec=minutes.find()? Math.multiplyExact(number(minutes.group(1)),60) : w.seconds();
            if (sec>86400) throw new IllegalArgumentException("MINUTES");
            Boolean partner=w.partner(),court=w.court();
            if (clause.matches(".*((搭档|球伴|队友|伙伴|球友).*(先走|离场|走了|不在|没来|走掉|不能|不来|有事|来不了|爽约)|没(有)?(搭档|球伴|人)|只能自己|一个人练|只能单练).*")) partner=false;
            else if (clause.matches(".*(有搭档|有球伴|搭档能来|搭档在场).*")) partner=true;
            if (clause.matches(".*(没(有)?场|场地.*(没了|关|不可|不能)|无场地|场馆关).*")) court=false;
            else if (clause.matches(".*(有场地|在场上).*")) court=true;
            if (clause.matches(".*(没空|无法训练|不能练|练不了|取消训练|没有时间|不打了|没时间|去不了).*")) sec=0;
            windows.put(on,new Window(on,sec,court,partner,w.equipment()));
        }
        if (exploratory) {
            List<LocalDate> available=List.copyOf(windows.keySet());
            List<Move> scope=s.tasks().stream().filter(t -> !keep.contains(t.id()) && !s.left(t).isEmpty())
                    .map(t -> new Move(t.id(),available,0)).toList();
            return new ChangeRequest(Intent.PREVIEW,scope,List.copyOf(keep),List.copyOf(windows.values()),List.of(),
                    "EXPLORE","你希望挪动哪项练习，或哪天有空？");
        }
        String skill=text.matches(".*(高远|高球|拉后场|喂球).*")?"clear_fh":
                text.matches(".*(后退|后场步|回退).*")?"fw_fh_back":text.matches(".*(上网|网前步).*")?"fw_fh_net":null;
        if (skill==null && !rest && !advance && !text.matches(".*(今天|今日|步法|那项|这项|够吗|放得下|试算).*"))
            return issue(i,s,"AMBIGUOUS","要改动哪一项练习？");
        if (!advance && !text.matches(".*(放|够|挪|移|调|改|补|试算|留|练了|做了|打了|完成|已练|延后|提前).*"))
            return issue(i,s,"AMBIGUOUS","请确认要改期的任务和日期。");
        List<Task> named=s.tasks().stream().filter(t -> skill!=null ? skill.equals(t.skillId()) :
                text.contains("步法") && !rest ? t.skillId().startsWith("fw_") :
                t.blocks().stream().anyMatch(b -> t.date(b).equals(today)) && !t.locked()).toList();
        Matcher claim=CLAIM.matcher(text);
        if (claim.find()) {
            if (named.size()!=1 || number(claim.group(1))!=named.getFirst().blocks().size()-s.left(named.getFirst()).size())
                return issue(i,s,"PROGRESS","自述组数与记录不一致，先在练习页核对已练组数好吗？");
            if (targets.isEmpty() && !advance) return issue(i,s,"CANCEL",null);
        }
        List<Move> moves=new ArrayList<>();
        Matcher split=SPLIT.matcher(text);
        boolean prefix=split.find();
        int groups=prefix?number(split.group(1)):0;
        if (prefix && groups==0) return issue(i,s,"AMBIGUOUS","要移动几组？");
        // A preference between explicitly named alternatives can be resolved by S or A.
        if (chooseOne && !advance && !prefix && targets.size()==1) {
            for (Task t:s.tasks()) {
                if (!keep.contains(t.id()) && !s.left(t).isEmpty() &&
                        text.contains(t.name().replace("正手","").replace("步法","")))
                    moves.add(new Move(t.id(),targets,0));
            }
            if (moves.size()<2) return issue(i,s,"AMBIGUOUS","请核对可选的两项练习。");
            return new ChangeRequest(i,moves,List.copyOf(keep),List.copyOf(windows.values()),List.of(),
                    "CHOOSE_ONE","想优先移动哪一项？");
        }
        if (advance) {
            List<Task> next=s.tasks().stream().filter(t -> !t.locked() && (!solo || !t.requires().contains("partner"))
                    && t.blocks().stream().anyMatch(b -> t.date(b).equals(today.plusDays(1)))
                    && (rest || skill==null || skill.equals(t.skillId()))).toList();
            if (next.size()!=1 || s.left(next.getFirst()).stream().anyMatch(b -> !next.getFirst().date(b).equals(today.plusDays(1))))
                return issue(i,s,"AMBIGUOUS","明天想提前哪一项？");
            moves.add(new Move(next.getFirst().id(),List.of(today),groups));
            targets.remove(today);
        }
        if (!targets.isEmpty() && (!advance || rest || skill!=null)) {
            if (named.size()!=1 || (targets.size()>1 && !text.matches(".*(放不下|不够|否则|备选|不成|或者|或是|再挪|就挪|就全部).*")))
                return issue(i,s,"AMBIGUOUS","要挪动哪一项、优先哪天？");
            Task t=named.getFirst();
            if (keep.contains(t.id())) return issue(i,s,"LOCKED",null);
            moves.add(new Move(t.id(),targets,advance?0:groups));
        }
        if (moves.isEmpty()) return issue(i,s,"AMBIGUOUS","想把哪项练习调整到哪一天？");
        List<String> refs=text.contains("测评") ? s.evidence().stream().filter(e -> text.contains(e.metric())).map(Evidence::ref).toList() : List.of();
        return new ChangeRequest(i,moves,List.copyOf(keep),List.copyOf(windows.values()),refs,null,null);
    }
}
