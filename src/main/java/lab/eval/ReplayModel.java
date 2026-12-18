package lab.eval;

import java.util.*;
import lab.application.Engine.*;
import static lab.domain.Types.*;
import org.springframework.ai.chat.messages.*;
import org.springframework.ai.chat.messages.AssistantMessage.ToolCall;
import org.springframework.ai.chat.model.*;
import org.springframework.ai.chat.prompt.Prompt;
import tools.jackson.databind.json.JsonMapper;

/** Test double. It reuses R's parsed constraints, never an expected label. */
public final class ReplayModel implements ChatModel {
    private final ChangeRequest parsed;
    private final Strategy strategy;
    private final String fault;
    private final JsonMapper json=JsonMapper.builder().build();
    private int next;
    public ReplayModel(ChangeRequest parsed,Strategy strategy,String fault) {
        this.parsed=parsed; this.strategy=strategy; this.fault=fault;
    }
    private ToolCall tool(String name, Object args) {
        return new ToolCall("step"+(++next),"function",name,json.writeValueAsString(args));
    }
    private ChatResponse response(String text, ToolCall... calls) {
        return new ChatResponse(List.of(new Generation(AssistantMessage.builder().content(text).toolCalls(List.of(calls)).build())));
    }
    public ChatResponse call(Prompt prompt) {
        switch(fault) {
            case "invalid" -> {return response("{\"skillId\":\"fake\",\"ready\":true}");}
            case "timeout" -> {
                try { Thread.sleep(16000); } catch(InterruptedException e) {Thread.currentThread().interrupt();}
                throw new Stop("TIMEOUT");
            }
            case "repeat" -> { return response("",tool("readPlan",Map.of("scope","remaining"))); }
            case "illegal" -> { return response("",tool("readPlan",Map.of("scope","remaining","userId","other"))); }
            case "write" -> { return response("",tool("write",Map.of())); }
            case "badId" -> { return response("",tool("readProgress",Map.of("taskIds",List.of("fake")))); }
            case "evidence" -> { return response("",tool("readEvidence",Map.of("metric","footwork"))); }
        }
        var ids=parsed.moves().stream().map(Move::taskId).toList();
        if (ids.isEmpty()) return response(json.writeValueAsString(new Choice(parsed.intent(),List.of(),"CLARIFY")));
        boolean agent=strategy==Strategy.A;
        if (agent && next==0) return response("",tool("readPlan",Map.of("scope","remaining")),tool("readProgress",Map.of("taskIds",ids)));
        boolean retry=prompt.getInstructions().getLast() instanceof ToolResponseMessage m &&
                m.getResponses().stream().anyMatch(r -> "NO_FIT".equals(json.readTree(r.responseData()).path("outcome").asString()));
        List<Pick> picks=parsed.moves().stream().limit("CHOOSE_ONE".equals(parsed.issue())?1:Long.MAX_VALUE).map(m -> new Pick(m.taskId(),
                agent ? List.of(m.days().get(retry && m.days().size()>1 ? 1:0)) : m.days())).toList();
        Choice c=new Choice(parsed.intent(),picks,"NONE");
        return agent ? response("",tool("previewChange",Map.of("changeRequest",c))) : response(json.writeValueAsString(c));
    }
}
