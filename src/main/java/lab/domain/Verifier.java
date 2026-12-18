package lab.domain;

import java.time.LocalDate;
import java.util.*;
import static lab.domain.Types.*;

/** Rebuild a candidate from the immutable base, without using search accumulators. */
public final class Verifier {
    private Verifier() {}
    private static void require(boolean ok) {
        if (!ok) throw new IllegalArgumentException("INVALID_PROPOSAL");
    }
    public static List<Usage> verify(PlanSnapshot s, ChangeRequest r, List<Diff> diff) {
        require(r.issue()==null && !s.partial() && r.intent()!=null);
        Map<String,Diff> changes = new HashMap<>();
        Map<LocalDate,Window> windows = new TreeMap<>();
        Map<LocalDate,Integer> seconds = new HashMap<>();
        for (Window w : r.windows()) {
            require(windows.put(w.day(),w)==null && s.windows().stream().anyMatch(o -> o.day().equals(w.day()))
                    && w.seconds()>=0 && w.seconds()<=86400 && s.inRange(w.day()));
        }
        require(windows.size()==s.windows().size());
        for (Diff d : diff) require(changes.put(d.blockId(),d)==null && !d.from().equals(d.to()));
        Map<String,Move> scope = new HashMap<>();
        for (Move m : r.moves()) {
            Task t = s.task(m.taskId());
            require(scope.put(t.id(),m)==null && !t.locked() && !r.keep().contains(t.id())
                    && !m.days().isEmpty() && m.firstGroups()>=0 && m.firstGroups()<=s.left(t).size());
        }
        for (String k : r.keep()) s.task(k);
        for (String ref : r.evidenceRefs()) require(s.evidence().stream().anyMatch(e -> e.ref().equals(ref)));
        Set<String> seen = new HashSet<>();
        for (Task t : s.tasks()) {
            require(t.allowed());
            Move m = scope.get(t.id());
            int i=0;
            LocalDate target=null;
            for (String b : t.blocks()) {
                require(seen.add(b));
                Diff d = changes.remove(b);
                if (s.done(t,b)) { require(d==null); continue; }
                LocalDate old = t.date(b);
                LocalDate day = d==null ? old : d.to();
                if (d!=null) require(d.taskId().equals(t.id()) && d.from().equals(old) && !t.locked());
                if (m!=null && (m.firstGroups()==0 || i<m.firstGroups())) {
                    require(m.days().contains(day) && (target==null || target.equals(day)));
                    target=day;
                } else require(d==null);
                i++;
                Window w = windows.get(day);
                require(w!=null && s.inRange(day));
                for (String key : t.requires()) require(Boolean.TRUE.equals(w.has(key)));
                require(seconds.merge(day,t.secPerBlock(),Integer::sum)<=w.seconds());
            }
        }
        require(changes.isEmpty());
        return windows.values().stream().map(w -> new Usage(w.day(),seconds.getOrDefault(w.day(),0),w.seconds())).toList();
    }
}
