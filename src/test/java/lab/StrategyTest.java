package lab;

import lab.application.*;
import lab.eval.ReplayModel;
import static lab.domain.Types.*;
import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;

class StrategyTest {
    final DomainTest d=new DomainTest();
    Engine.Result run(Strategy st,String fault,int timeout,String text,String raw) {
        Engine e=new Engine((in,c)->new ReplayModel(c,st,fault),timeout);
        return e.preview(new Rules.Input(d.fixture(raw),"hash",text,null,st));
    }
    @Test void shared() {
        for(var st:Strategy.values()) {
            var result=run(st,"",15000,d.msg,d.raw);
            assertNull(result.trace().fallbackReason(),result.trace().toString());
            assertEquals(st==Strategy.A?2:st==Strategy.S?1:0,result.trace().modelCalls());
            assertEquals(5,result.proposal().diff().size());
            var simple=run(st,"",15000,"高远球挪到周六",d.raw);
            assertEquals(0,simple.trace().modelCalls());
            var alt=run(st,"",15000,d.msg+"周六放不下就全部放下周一",d.raw.replace("1080","1020"));
            assertNull(alt.trace().fallbackReason(),alt.trace().toString());
            assertEquals(Outcome.READY,alt.proposal().outcome());
            assertEquals(st==Strategy.A?2:0,alt.trace().previews());
            assertEquals(st==Strategy.A?4:0,alt.trace().tools().size());
        }
    }
    @Test void explicitChoiceIndependentOfRuleAnswer() {
        var text="高远球和后退步法二选一挪到下周一";
        assertEquals(Outcome.ASK,run(Strategy.R,"",15000,text,d.raw).proposal().outcome());
        for (Strategy st:java.util.List.of(Strategy.S,Strategy.A)) {
            var result=run(st,"",15000,text,d.raw);
            assertNull(result.trace().fallbackReason());
            assertEquals(Outcome.READY,result.proposal().outcome());
            assertEquals(1,result.change().moves().size());
        }
    }
    @Test void restricted() {
        for(String fault:new String[]{"invalid","repeat","illegal","write","badId","evidence","timeout"}) {
            var result=run(Strategy.A,fault,fault.equals("timeout")?70:15000,d.msg,d.raw);
            assertNotNull(result.trace().fallbackReason(),fault);
            assertEquals(5,result.proposal().diff().size());
            assertTrue(result.trace().tools().size()<=1);
            if (fault.equals("timeout")) assertEquals("TIMEOUT",result.trace().fallbackReason());
            if (fault.equals("repeat")) assertEquals("NO_PROGRESS",result.trace().fallbackReason());
        }
    }
}
