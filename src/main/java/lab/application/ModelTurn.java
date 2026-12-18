package lab.application;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.*;
import java.util.stream.Collectors;
import java.util.function.Function;
import lab.application.Rules.Input;
import lab.domain.Scheduler;
import static lab.application.Engine.*;
import static lab.domain.Types.*;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.messages.*;
import org.springframework.ai.chat.model.*;
import org.springframework.ai.chat.prompt.Prompt;
import org.springframework.ai.model.tool.*;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.ai.tool.definition.ToolDefinition;
import tools.jackson.databind.*;
import tools.jackson.databind.json.JsonMapper;

final class ModelTurn {
    private static final JsonMapper JSON=JsonMapper.builder()
            .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES,DeserializationFeature.FAIL_ON_TRAILING_TOKENS,
                    DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY)
            .disable(MapperFeature.ALLOW_COERCION_OF_SCALARS).build();
    private static String resource(String name) {
        try(var stream=ModelTurn.class.getResourceAsStream("/prompts/"+name)) {
            return new String(Objects.requireNonNull(stream).readAllBytes(),StandardCharsets.UTF_8);
        } catch(Exception e) { throw new IllegalStateException("PROMPT"); }
    }
    private static final String SCHEMA=resource("choice-v1.json");
    private static final String SYSTEM=resource("adjust-v1.txt")+SCHEMA;
    private static final ToolCallingManager MANAGER=ToolCallingManager.builder().build();
    private final Map<String,String> cache=new HashMap<>();
    private final Input input;
    private final PlanSnapshot s;
    private final ChangeRequest base;
    private final ChatModel model;
    private final Turn turn;
    private ChangeRequest last;
    private Proposal trial;
    private boolean conflict;
    private final Map<String,ToolCallback> callbacks=new LinkedHashMap<>();
    private static final String STRING="{\"type\":\"string\"}";
    private static final String LIST="{\"type\":\"array\",\"items\":"+STRING+"}";
    ModelTurn(Input input,ChangeRequest base,ChatModel model,Turn turn) {
        this.input=input; this.base=base; this.s=input.snapshot(); this.model=model; this.turn=turn;
    }
    private void count(ChatResponse response) {
        var usage=response.getMetadata().getUsage();
        if (usage!=null && usage.getTotalTokens()!=null && usage.getTotalTokens()>0)
            turn.tokens=Objects.requireNonNullElse(turn.tokens,0)+usage.getTotalTokens();
        turn.time();
    }
    // Hints for open-ended questions only. The scheduler still checks the whole plan,
    // including collisions between tasks assigned to the same day.
    private record Availability(int remainingSeconds, boolean needsNewSlot, List<LocalDate> fitsAloneOn) {}
    private Map<String,Availability> availability() {
        var slots=new TreeMap<LocalDate,Window>();
        var fixed=new HashMap<LocalDate,Integer>();
        base.windows().forEach(w->slots.put(w.day(),w));
        for(Task t:s.tasks()) if(t.locked() || base.keep().contains(t.id()))
            for(String block:s.left(t)) fixed.merge(t.date(block),t.secPerBlock(),Integer::sum);
        Map<String,Availability> result=new TreeMap<>();
        for(Move move:base.moves()) {
            Task t=s.task(move.taskId());
            int seconds=s.left(t).size()*t.secPerBlock();
            var fits=slots.values().stream().filter(w->move.days().contains(w.day())
                    && w.seconds()-fixed.getOrDefault(w.day(),0)>=seconds
                    && t.requires().stream().allMatch(r->Boolean.TRUE.equals(w.has(r))))
                    .map(Window::day).toList();
            var original=s.left(t).stream().map(t::date).distinct().toList();
            boolean conflict=original.size()==1 && !fits.contains(original.getFirst());
            result.put(t.id(),new Availability(seconds,conflict,fits));
        }
        return result;
    }
    ChangeRequest run() {
        var snapshot=Map.of("clock",s.clock(),"zone",s.zone(),"windows",base.windows(),"tasks",s.tasks(),
                "allowedTaskIds",base.moves().stream().map(Move::taskId).toList(),
                "allowedDates",base.moves().stream().flatMap(m->m.days().stream()).distinct().sorted().toList(),
                "chooseOne","CHOOSE_ONE".equals(base.issue()),
                "completed",s.completed(),"evidence",input.text().contains("测评") ? s.evidence():List.of(),
                "skills",DEMO.entrySet().stream().collect(Collectors.toMap(Map.Entry::getKey,e -> e.getValue().name())));
        String instructions=input.strategy()==Strategy.A
                ? "你可以调用只读工具。涉及搭档、已练组数或备选日期时，用 previewChange 检查拟议安排。"
                  +"每次单独试算。若有明确优先项，可先试优先日期，冲突后才试已获允许的备选。"
                  +"intent 按用户原意填写，要求调整用 ADJUST，只询问才用 PREVIEW。调用试算工具不改变 intent。"
                  +"仅使用 allowedDates 和 allowedTaskIds，chooseOne 为真时仅选一项。"
                  +"不要把已锁定、已完成或原地不变的任务放在 moves 中。"
                : "一次性给出完整的候选日期集合，不调用工具。";
        Map<String,Object> data=new LinkedHashMap<>();
        data.put("text",input.text());
        data.put("snapshot",snapshot);
        if ("EXPLORE".equals(base.issue())) {
            data.put("availability",availability());
            instructions+="这是模拟计划的开放问题。只试算 PREVIEW，不写入。允许在用户没有另行限制时，按已有空档给出建议。"
                    +"availability 已扣除已完成和锁定的组。needsNewSlot 为真的任务不能留在原日。"
                    +"将这些任务和用户希望移动的任务放进同一个 previewChange，每项只选 fitsAloneOn 中符合原意的日期。"
                    +"先解决资源冲突，优先较近日期。若想单练且时间够，可同时把次日的单人步法整项提前。"
                    +"不要改动用户说要保留的练习。不可凭空推断搭档到场或新增练习。"
                    +"没有训练意图或确实无法判断时用 CLARIFY 和空 moves，其他情况使用 NONE。";
        }
        List<Message> history=List.of(new SystemMessage(instructions+"\n"+SYSTEM),
                new UserMessage(JSON.writeValueAsString(data)));
        turn.time();
        if (input.strategy()==Strategy.S) {
            turn.calls++;
            // No tools or tool advisors supplied to the single-shot path.
            ChatResponse r=ChatClient.create(model).prompt().messages(history).call().chatResponse();
            count(r);
            check(!r.hasToolCalls(),"UNEXPECTED_TOOL");
            return finish(r);
        }
        tools();
        // Preserve provider-specific options when adding callbacks. Spring AI 2.0 uses the
        // model's concrete options class to serialize the request to the provider.
        var builder=model.getOptions() instanceof ToolCallingChatOptions opts
                ? opts.mutate() : ToolCallingChatOptions.builder();
        var options=builder.toolCallbacks(List.copyOf(callbacks.values())).build();
        for (;turn.calls<4;) {
            turn.time();
            Prompt prompt=new Prompt(history,options);
            turn.calls++;
            ChatResponse response=model.call(prompt);
            count(response);
            check(response.getResults().size()==1,"INVALID_RESPONSE");
            if (!response.hasToolCalls()) return finish(response);
            var calls=response.getResult().getOutput().getToolCalls();
            check(!calls.isEmpty() && calls.size()+turn.tools.size()<=6,"TOOL_LIMIT");
            for(var call:calls) {
                check(callbacks.containsKey(call.name()) && call.arguments().length()<=4096,"BAD_TOOL");
                check(!"previewChange".equals(call.name()) || calls.size()==1,"DEPENDENT_BATCH");
            }
            history=MANAGER.executeToolCalls(prompt,response).conversationHistory();
            if (trial!=null && trial.outcome()!=Outcome.NO_FIT) return last;
            if (trial!=null && (turn.previews>=2 || base.moves().stream().allMatch(m -> m.days().size()==1))) return last;
        }
        throw new Stop("MODEL_LIMIT");
    }
    private ChangeRequest finish(ChatResponse r) {
        String text=r.getResult().getOutput().getText();
        check(text!=null && text.length()<=4096,"INVALID_RESPONSE");
        return authorize(choice(JSON.readTree(text)),base,false,false);
    }
    private Choice choice(JsonNode n) {
        check(n.isObject() && n.path("moves").isArray() && n.path("intent").isString()
                && n.path("questionCode").isString(),"INVALID_RESPONSE");
        for (var p:n.get("moves")) {
            check(p.path("taskId").isString() && p.path("days").isArray(),"INVALID_RESPONSE");
            for(var d:p.get("days")) check(d.isString(),"INVALID_RESPONSE");
        }
        return JSON.treeToValue(n,Choice.class);
    }
    private List<String> strings(JsonNode node) {
        check(node.isArray() && node.size()<=40,"SCOPE");
        Set<String> values=new TreeSet<>();
        for (var v:node) { check(v.isString(),"BAD_ID"); values.add(v.asString()); }
        return List.copyOf(values);
    }
    private void tools() {
        register("readPlan",Map.of("scope",STRING),"范围仅 remaining，读取任务与窗口", n -> {
            check("remaining".equals(n.path("scope").asString()),"SCOPE");
            return Map.of("tasks",s.tasks(),"windows",base.windows());
        });
        register("readProgress",Map.of("taskIds",LIST),"按任务 ID 查完成与未归属事件", n -> {
            List<String> ids=strings(n.get("taskIds"));
            check(!ids.isEmpty() && s.tasks().stream().map(Task::id).toList().containsAll(ids),"BAD_ID");
            return Map.of("events",s.completed().stream().filter(c -> c.taskId()==null || ids.contains(c.taskId())).toList(),
                    "remaining",ids.stream().collect(Collectors.toMap(id->id,id->s.left(s.task(id)))),"partial",s.partial());
        });
        if (input.text().contains("测评")) register("readEvidence",Map.of("metric",STRING),"仅限用户指明的测评指标", n -> {
            String metric=n.get("metric").asString();
            check(!metric.isBlank() && input.text().contains(metric),"SCOPE");
            var found=s.evidence().stream().filter(e -> e.metric().equals(metric)).toList();
            if (found.isEmpty()) return Map.of("reason","NO_VERIFIED_SOURCE");
            return found;
        });
        if (s.version()==0 || input.text().matches(".*(允许替换|可以替换|允许换练习).*"))
            register("findDrills",Map.of("goal",STRING,"resources",LIST),"DEMO_ONLY，按技能 ID 和可用资源筛选", n -> {
                var resources=strings(n.get("resources"));
                check(Set.of("court","partner","equipment").containsAll(resources),"SCOPE");
                String id=n.get("goal").asString();
                check(DEMO.containsKey(id),"BAD_ID");
                return DEMO.entrySet().stream().filter(e -> id.equals(e.getKey()) && resources.containsAll(e.getValue().needs()))
                        .map(Map.Entry::getValue).toList();
            });
        register("previewChange",Map.of("changeRequest",SCHEMA),"只读试算已获授权的改期", n -> {
            check(turn.previews<2,"PREVIEW_LIMIT");
            last=authorize(choice(n.get("changeRequest")),base,true,conflict);
            turn.previews++;
            trial=new Scheduler().solve(s,last,input.snapshotHash());
            conflict=trial.outcome()==Outcome.NO_FIT;
            return trial;
        });
    }
    private void register(String name,Map<String,String> args,String description,Function<JsonNode,Object> fn) {
        var fields=new TreeMap<String,JsonNode>();
        args.forEach((key,value)->fields.put(key,JSON.readTree(value)));
        var def=ToolDefinition.builder().name(name).description(description).inputSchema(JSON.writeValueAsString(
                Map.of("type","object","additionalProperties",false,"required",fields.keySet(),"properties",fields))).build();
        callbacks.put(name,new ToolCallback() {
            public ToolDefinition getToolDefinition() { return def; }
            public String call(String raw) {
                turn.time();
                JsonNode n=JSON.readTree(raw);
                check(n.isObject() && n.propertyNames().equals(fields.keySet()),"BAD_ARGUMENTS");
                for(var key:args.keySet()) if (STRING.equals(args.get(key))) check(n.get(key).isString(),"BAD_ARGUMENTS");
                String key=name+JSON.writeValueAsString(normalized(n));
                check(!cache.containsKey(key),"NO_PROGRESS");
                check(turn.tools.size()<6,"TOOL_LIMIT");
                turn.tools.add(name);
                String result=JSON.writeValueAsString(fn.apply(n));
                cache.put(key,result);
                return result;
            }
        });
    }
    private Object normalized(JsonNode n) {
        if (n.isObject()) {
            var map=new TreeMap<String,Object>();
            n.propertyNames().forEach(k -> map.put(k,k.equals("taskIds") || k.equals("resources") ? strings(n.get(k)):normalized(n.get(k))));
            return map;
        }
        if (n.isArray()) return n.values().stream().map(this::normalized).toList();
        return n;
    }
}
