package lab.application;

import lab.domain.*;
import lab.application.Rules.Input;
import static lab.domain.Types.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.springframework.ai.chat.model.ChatModel;

public final class Engine {
    public interface Models { ChatModel forRequest(Input input, ChangeRequest authorized); }
    public record Trace(String traceId, Strategy strategy, int modelCalls, List<String> tools, int previews,
                        long elapsedMs, String fallbackReason, Integer tokens, Outcome outcome) {}
    public record Result(Proposal proposal, ChangeRequest change, Trace trace) {}
    public record Pick(String taskId,List<LocalDate> days) {}
    public record Choice(Intent intent,List<Pick> moves,String questionCode) {}
    public static final class Stop extends RuntimeException {
        final String code;
        public Stop(String code) { super(code); this.code=code; }
    }
    static void check(boolean b,String code) { if (!b) throw new Stop(code); }
    static final class Turn {
        volatile int calls, previews;
        volatile Integer tokens;
        final List<String> tools=new CopyOnWriteArrayList<>();
        final long start=System.nanoTime();
        final long end;
        Turn(long ms) { end=start+TimeUnit.MILLISECONDS.toNanos(Math.min(ms,15000)); }
        long left() { return Math.max(0,end-System.nanoTime()); }
        void time() { check(left()>0 && !Thread.currentThread().isInterrupted(),"TIMEOUT"); }
    }
    private final Rules rules=new Rules();
    private final Scheduler scheduler=new Scheduler();
    private final Models models;
    private final int timeout;
    public Engine(Models models,int timeout) { this.models=models; this.timeout=timeout; }

    public Result preview(Input in) {
        Turn turn=new Turn(timeout);
        ChangeRequest base=rules.parse(in), change=base;
        String fallback=null;
        boolean live="yes".equals(System.getenv("LAB_LIVE_INPUT")) && in.strategy()==Strategy.A && in.fields()==null;
        boolean free=live && "AMBIGUOUS".equals(base.issue());
        ChangeRequest scope=free?rules.exploratory(in):base;
        boolean send=live ? (scope.issue()==null || "EXPLORE".equals(scope.issue()) ||
                "CHOOSE_ONE".equals(scope.issue())) : !Rules.simple(in,base);
        if (in.strategy()!=Strategy.R && send) {
            FutureTask<ChangeRequest> work=new FutureTask<>(() -> {
                ChatModel model=models.forRequest(in,scope);
                check(model!=null,"MODEL_OFF");
                return new ModelTurn(in,scope,model,turn).run();
            });
            Thread.startVirtualThread(work);
            try { change=work.get(turn.left(),TimeUnit.NANOSECONDS); }
            catch (TimeoutException ex) { fallback="TIMEOUT"; }
            catch (InterruptedException ex) { Thread.currentThread().interrupt(); fallback="INTERRUPTED"; }
            catch (ExecutionException ex) { fallback=ex.getCause() instanceof Stop s ? s.code : "INVALID_RESPONSE"; }
            finally { work.cancel(true); }
        }
        Proposal p=scheduler.solve(in.snapshot(),change,in.snapshotHash());
        if (p.outcome()==Outcome.READY) Verifier.verify(in.snapshot(),change,p.diff());
        return new Result(p,change,new Trace(UUID.randomUUID().toString(),in.strategy(),turn.calls,List.copyOf(turn.tools),
                turn.previews,(System.nanoTime()-turn.start)/1_000_000,fallback,turn.tokens,p.outcome()));
    }

    // A model may resolve references or narrow the preferred day during a trial. It cannot
    // change authorization, add days, fabricate resources or drop the other half of a request.
    static ChangeRequest authorize(Choice c,ChangeRequest base,boolean trial,boolean conflict) {
        boolean explore="EXPLORE".equals(base.issue());
        check(c.intent()!=null && (explore || c.intent()==base.intent() || c.intent()==Intent.PREVIEW),"INTENT_SCOPE");
        check(c.moves()!=null && c.moves().size()<=8,"SCOPE");
        if ("CLARIFY".equals(c.questionCode()) && c.moves().isEmpty())
            return new ChangeRequest(base.intent(),List.of(),base.keep(),base.windows(),List.of(),"AMBIGUOUS","请核实要改的任务和时段。");
        if (explore) {
            check("NONE".equals(c.questionCode()) && !c.moves().isEmpty(),"SCOPE");
            List<Move> picks=new ArrayList<>();
            Set<String> seen=new HashSet<>();
            for (Pick p:c.moves()) {
                var allowed=base.moves().stream().filter(m -> m.taskId().equals(p.taskId()))
                        .findFirst().orElseThrow(()->new Stop("BAD_ID"));
                check(seen.add(p.taskId()) && !p.days().isEmpty() && p.days().size()<=14
                        && allowed.days().containsAll(p.days()),"DATE_SCOPE");
                picks.add(new Move(p.taskId(),p.days(),0));
            }
            return new ChangeRequest(Intent.PREVIEW,picks,base.keep(),base.windows(),List.of(),null,null);
        }
        boolean chooseOne="CHOOSE_ONE".equals(base.issue());
        check("NONE".equals(c.questionCode()) && !c.moves().isEmpty() &&
                c.moves().size()==(chooseOne?1:base.moves().size()),"TASK_SCOPE");
        List<Move> result=new ArrayList<>();
        for (Move allowed:base.moves()) {
            if (chooseOne && !allowed.taskId().equals(c.moves().getFirst().taskId())) continue;
            Pick pick=c.moves().stream().filter(m -> allowed.taskId().equals(m.taskId())).findFirst().orElseThrow(()->new Stop("BAD_ID"));
            List<LocalDate> days=pick.days();
            check(days!=null && !days.isEmpty() && days.size()<=14 && (days.equals(allowed.days()) ||
                    trial && days.size()==1 && allowed.days().contains(days.getFirst()) &&
                    (days.getFirst().equals(allowed.days().getFirst()) || conflict)),"DATE_SCOPE");
            result.add(new Move(allowed.taskId(),days,allowed.firstGroups()));
        }
        check(!result.isEmpty(),"BAD_ID");
        return new ChangeRequest(c.intent(),result,base.keep(),base.windows(),base.evidenceRefs(),null,null);
    }
}
