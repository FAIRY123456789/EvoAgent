package lab.domain;

import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.*;
import static lab.domain.Types.*;
import static lab.domain.Types.Outcome.*;

/** One request per search. Only explicitly targeted bundles have branching choices. */
public final class Scheduler {
    private final int limit;
    public Scheduler() { this(4096); }
    public Scheduler(int limit) { this.limit=limit; }
    public Proposal solve(PlanSnapshot s, ChangeRequest r, String hash) {
        return new Search(s,r,hash,limit).run();
    }
    private record Score(int preference,int moves,long distance,String stable) implements Comparable<Score> {
        public int compareTo(Score b) {
            return Comparator.comparingInt(Score::preference).thenComparingInt(Score::moves)
                    .thenComparingLong(Score::distance).thenComparing(Score::stable).compare(this,b);
        }
    }
    private static class Search {
        final PlanSnapshot s;
        final ChangeRequest r;
        final String hash;
        final Map<LocalDate,Window> slots = new TreeMap<>();
        final Map<String,LocalDate> chosen = new HashMap<>();
        final Set<String> targets = new HashSet<>();
        final List<String> remaining = new ArrayList<>();
        int budget;
        boolean exceeded;
        Score best;
        List<Diff> winning;
        String unknown, failure="OUTSIDE_WINDOW";
        int shortage=Integer.MAX_VALUE;
        List<Usage> conflict=List.of();
        Search(PlanSnapshot s,ChangeRequest r,String hash,int budget) {
            this.s=s; this.r=r; this.hash=hash; this.budget=budget;
            r.windows().forEach(w -> slots.put(w.day(),w));
        }
        Proposal result(Outcome o,String reason,String q) {
            List<Diff> diff = o==READY ? winning : List.of();
            List<Usage> daily = o==READY || (o==NO_CHANGE && best!=null) ? Verifier.verify(s,r,diff)
                    : (o==NO_FIT ? conflict : List.of());
            return new Proposal(o,r.intent(),s.version(),hash,diff,List.of(reason),r.evidenceRefs(),daily,
                    o==NO_FIT || o==ASK ? remaining : List.of(),q,
                    o==NO_FIT && shortage!=Integer.MAX_VALUE ? shortage : 0, o==READY && r.intent()==Intent.ADJUST);
        }
        Proposal run() {
            if (r.issue()!=null) return result(switch(r.issue()) {
                case "PAIN" -> PAUSE;
                case "CANCEL" -> NO_CHANGE;
                case "LOCKED","UNAUTHORIZED","NO_WINDOW" -> NO_FIT;
                case "LIMIT" -> LIMIT;
                default -> ASK;
            },r.issue(),r.question());
            if (s.partial()) return result(ASK,"PARTIAL","有一组尚未核实，先到练习页核对实际量好吗？");
            if (r.moves().size()>8) return result(LIMIT,"SCOPE","请缩小调整范围。");
            for (Move m : r.moves()) {
                Task t=s.task(m.taskId());
                if (t.locked() || r.keep().contains(t.id())) return result(NO_FIT,"LOCKED",null);
                if (!targets.add(t.id()) || m.days().isEmpty() || m.firstGroups()<0 || m.firstGroups()>s.left(t).size())
                    return result(ASK,"SCOPE","请在表单核实任务和组数。");
                remaining.addAll(s.left(t).stream().limit(m.firstGroups()==0 ? Long.MAX_VALUE : m.firstGroups()).toList());
            }
            if (s.version()>0 && remaining.isEmpty()) return result(NO_CHANGE,"NOTHING_LEFT",null);
            visit(0,0);
            if (exceeded) return result(LIMIT,"SEARCH_BUDGET","请减少候选日期或任务。");
            if (best!=null) return winning.isEmpty() && s.version()>0
                    ? result(NO_CHANGE,"SAME_DAY",null) : result(READY,s.version()==0 ? "CREATE" : "WHOLE_BLOCKS",null);
            if (unknown!=null) return result(ASK,"UNKNOWN_RESOURCE",unknown);
            return result(NO_FIT,failure,null);
        }
        void visit(int i,int pref) {
            if (--budget<0) { exceeded=true; return; }
            if (best!=null && pref>best.preference()) return;
            if (i==r.moves().size()) { check(pref); return; }
            Move m=r.moves().get(i);
            for (int j=0;j<m.days().size() && !exceeded;j++) {
                LocalDate day=m.days().get(j);
                if (!s.inRange(day) || !slots.containsKey(day)) continue;
                chosen.put(m.taskId(),day);
                visit(i+1,pref+j);
            }
        }
        void check(int pref) {
            List<Diff> diff = new ArrayList<>();
            Map<LocalDate,Integer> used = new HashMap<>();
            String ask=null;
            long distance=0;
            for (Task t : s.tasks()) for (String b : s.left(t)) {
                LocalDate old=t.date(b), day=remaining.contains(b) ? chosen.get(t.id()) : old;
                Window w=slots.get(day);
                if (w==null || !s.inRange(day)) return;
                for (String need : new TreeSet<>(t.requires())) {
                    Boolean ok=w.has(need);
                    if (Boolean.FALSE.equals(ok)) {
                        if (shortage==Integer.MAX_VALUE) failure="MISSING_"+need.toUpperCase(Locale.ROOT);
                        return;
                    }
                    if (ok==null && ask==null) ask=day+switch(need) {
                        case "partner" -> " 搭档能配合吗？";
                        case "court" -> " 有场地吗？";
                        default -> " 器材可用吗？";
                    };
                }
                used.merge(day,t.secPerBlock(),Integer::sum);
                if (!day.equals(old)) {
                    diff.add(new Diff(t.id(),b,old,day));
                    distance+=Math.abs(ChronoUnit.DAYS.between(old,day));
                }
            }
            int deficit=slots.values().stream().mapToInt(w -> Math.max(0,used.getOrDefault(w.day(),0)-w.seconds())).sum();
            if (deficit>0) {
                if (deficit<shortage) {
                    shortage=deficit; failure="SHORT_TIME";
                    conflict=slots.values().stream().map(w -> new Usage(w.day(),used.getOrDefault(w.day(),0),w.seconds())).toList();
                }
                return;
            }
            if (ask!=null) { if (unknown==null) unknown=ask; return; }
            diff.sort(Comparator.comparing(Diff::blockId));
            Score score=new Score(pref,diff.size(),distance,diff.toString());
            if (best==null || score.compareTo(best)<0) { best=score; winning=List.copyOf(diff); }
        }
    }
}
