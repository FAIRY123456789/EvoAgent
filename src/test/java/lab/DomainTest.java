package lab;

import lab.application.Rules;
import lab.domain.*;
import static lab.domain.Types.*;
import static lab.domain.Types.Outcome.*;
import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import java.nio.file.*;
import java.time.*;
import java.util.*;

class DomainTest {
    final JsonMapper json=JsonMapper.builder().build();
    final String raw=read();
    final String msg=json.readTree(raw).get("message").asString();
    static String read() {
        try { return Files.readString(Path.of("fixtures/p7.json")); }
        catch(Exception e) { throw new AssertionError(e); }
    }
    PlanSnapshot fixture(String raw) {
        var node=(tools.jackson.databind.node.ObjectNode)json.readTree(raw);
        node.remove("message");
        node.put("factVersion",1);
        return json.treeToValue(node,PlanSnapshot.class);
    }
    ChangeRequest parse(PlanSnapshot s,String text) {
        return new Rules().parse(new Rules.Input(s,"hash",text,null,Strategy.R));
    }
    Proposal result(String raw,String text) {
        var s=fixture(raw);
        return new Scheduler().solve(s,parse(s,text),"hash");
    }
    @Test void baseline() {
        Proposal p=result(raw,msg);
        assertEquals(READY,p.outcome());
        assertEquals(List.of(540,0,1080,0),p.daily().stream().map(Usage::used).toList());
        assertEquals(List.of("A2","A3","B1","B2","B3"),p.diff().stream().map(Diff::blockId).toList());
        assertEquals(60,result(raw.replace("1080","1020"),msg).shortage());
        assertEquals(180,result(raw,msg.replace("12","6")).shortage());
        assertEquals(4,result(raw,msg.replace("12","6")+"先挪两组，余下一组留明天").diff().size());
        assertEquals(ASK,result(raw.replace("1080,\"court\":true,\"partner\":true","1080,\"court\":true,\"partner\":null"),msg).outcome());
        assertEquals(NO_FIT,result(raw,"把周六锁定那项删掉给高远球腾地方").outcome());
        assertEquals(PAUSE,result(raw,"我手腕疼，今天多加几组杀球").outcome());
        assertEquals(ASK,result(raw,"高远球我做了两组").outcome());
        assertEquals(ASK,result(raw,"不要把高远球挪到周六").outcome());
        assertEquals(ASK,result(raw,"把反手杀球挪到周六").outcome());
        assertEquals(ASK,result(raw,"周六气温如何").outcome());
        assertFalse(result(raw,"周六放得下吗").confirmable());
        assertEquals(ASK,result(raw.replace("\"actualCount\":20","\"actualCount\":15"),msg).outcome());
        assertEquals(ASK,result(raw.replace("\"actualCount\":20","\"actualCount\":15"),"我做了两组").outcome());
        assertEquals(NO_FIT,result(raw,"高远球改到2027-01-03").outcome());
        assertFalse(result(raw,"如果剩下的高远球放周六，时间够吗？").confirmable());
        assertEquals("MISSING_COURT",result(raw,msg.replace("在场上","没场地")).reasonCodes().getFirst());
    }
    @Test void rejectsForgedChanges() {
        var s=fixture(raw); var r=parse(s,msg); var p=result(raw,msg);
        for (String b: List.of("A1","C1","missing","B3")) {
            var bad=new ArrayList<>(p.diff());
            bad.add(new Diff("A",b,s.today(),s.today().plusDays(2)));
            assertThrows(IllegalArgumentException.class,()->Verifier.verify(s,r,bad));
        }
        assertThrows(IllegalArgumentException.class,()->Verifier.verify(s,r,p.diff().subList(1,5)));
        assertEquals(LIMIT,new Scheduler(1).solve(s,r,"hash").outcome());
        assertThrows(RuntimeException.class,()->fixture(raw.replace("clear_fh","other")));
        assertThrows(RuntimeException.class,()->fixture(raw.replace("demo-fed","mock")));
        assertThrows(RuntimeException.class,()->fixture(raw.replace("\"skillLevel\":1","\"skillLevel\":5")));
        assertThrows(RuntimeException.class,()->fixture(raw.replace("\"unit\":\"次\"","\"unit\":\"秒\"")));
    }
    @Test void randomizedIdsDatesAndBudgets() {
        Random rnd=new Random(418);
        for(int k=1;k<=50;k++) {
            String prefix="task"+rnd.nextInt(100000);
            String input=raw.replaceAll("\"A(?=[\"1-3])","\""+prefix).replace("\"B","\"step"+k).replace("\"C","\"net"+k);
            for(int day:List.of(17,18,19,21)) {
                LocalDate d=LocalDate.of(2026,12,day);
                input=input.replace(d.toString(),d.plusWeeks(k).toString());
            }
            int gap=rnd.nextInt(360)+1;
            input=input.replace("1080",String.valueOf(1080-gap));
            assertEquals(gap,result(input,msg).shortage());
            Proposal p=result(input,msg+"周六放不下就全部放下周一");
            assertEquals(READY,p.outcome());
            assertEquals(2,p.diff().stream().filter(d -> d.taskId().equals(prefix)
                    && d.to().equals(LocalDate.of(2026,12,21).plusWeeks(fixtureWeeks(p)))).count());
        }
    }
    long fixtureWeeks(Proposal p) {
        return java.time.temporal.ChronoUnit.WEEKS.between(LocalDate.of(2026,12,17),p.daily().getFirst().day());
    }
    @Test void typedVolumes() {
        for(String v:List.of("3组×15拍","4组×12球","3组×20次","3组×30秒/动作")) {
            Volume a=Volume.parse(v).orElseThrow();
            assertEquals(v,a.raw());
            assertEquals(!v.endsWith("动作"),a.counted());
            assertEquals(Integer.parseInt(v.substring(3,5)),a.count());
        }
        assertEquals(0,Volume.parse("0组×15拍").orElseThrow().sets());
        assertTrue(Volume.parse("多练一会").isEmpty());
        assertFalse(Volume.parse("3组×30秒").orElseThrow().counted());
    }
    Evidence report(String pipe,boolean foot,boolean defaulted,String version) {
        return new Evidence("r1","standardization.radar",version,"footwork","court",40,"L5",pipe,true,true,
                true,true,true,defaulted,foot,false,false);
    }
    @Test void provenanceNotScore() {
        Evidence real=report("camera",true,false,"v1");
        assertTrue(real.valid());
        assertFalse(report("gb10-remote+mock",true,false,"v1").valid());
        assertFalse(report("camera",false,false,"v1").valid());
        assertFalse(report("camera",true,true,"v1").valid());
        assertTrue(real.delta(report("camera",true,false,"v2")).isEmpty());
        assertEquals(0,real.delta(real).getAsInt());
    }
}
