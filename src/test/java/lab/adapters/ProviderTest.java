package lab.adapters;

import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import com.sun.net.httpserver.HttpServer;
import lab.application.*;
import static lab.domain.Types.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

class ProviderTest {
    // Synthetic wire protocol; no real provider, user or environment key.
    @Test void compatibleHttpStub() throws Exception {
        var json=JsonMapper.builder().build();
        var node=(ObjectNode)json.readTree(Files.readString(Path.of("fixtures/p7.json")));
        String text=node.remove("message").asString();
        node.put("factVersion",1);
        var snapshot=json.treeToValue(node,PlanSnapshot.class);
        var calls=new AtomicInteger();
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        String choice="""
            {"intent":"ADJUST","questionCode":"NONE","moves":[{"taskId":"A","days":["2026-12-19"]},{"taskId":"B","days":["2026-12-17"]}]}
            """;
        server.createContext("/v1/chat/completions", exchange -> {
            var request=json.readTree(exchange.getRequestBody().readAllBytes());
            int n=calls.incrementAndGet();
            Map<String,Object> message = n==1
                ? Map.of("role","assistant","content",choice)
                : Map.of("role","assistant","content","","tool_calls",List.of(Map.of("id","probe","type","function",
                  "function",Map.of("name","previewChange","arguments","{\"changeRequest\":"+choice+"}"))));
            if (!request.path("model").asString().equals("offline-wire") || (request.path("tools").size()>0)!=(n==2)) {
                exchange.sendResponseHeaders(400,-1);
            } else {
                var body=Map.of("id","local","model","offline-wire","object","chat.completion","created",1,
                        "choices",List.of(Map.of("index",0,"message",message,"finish_reason",n==1?"stop":"tool_calls")),
                        "usage",Map.of("prompt_tokens",5,"completion_tokens",3,"total_tokens",8));
                byte[] raw=json.writeValueAsBytes(body);
                exchange.getResponseHeaders().set("Content-Type","application/json");
                exchange.sendResponseHeaders(200,raw.length);
                exchange.getResponseBody().write(raw);
            }
            exchange.close();
        });
        server.start();
        try {
            var models=Provider.configured(Map.of("LAB_MODEL_MODE","local","LAB_MODEL_NAME","offline-wire",
                    "LAB_MODEL_URL","http://127.0.0.1:"+server.getAddress().getPort()+"/v1",
                    "LAB_MODEL_KEY",UUID.randomUUID().toString(),"LAB_APPROVED_MAX_CALLS","2"));
            Engine engine=new Engine(models,10000);
            for(Strategy strategy:List.of(Strategy.S,Strategy.A)) {
                var result=engine.preview(new Rules.Input(snapshot,"hash",text,null,strategy));
                assertNull(result.trace().fallbackReason(),result.trace().toString());
                assertEquals(1,result.trace().modelCalls());
                assertEquals(8,result.trace().tokens());
                assertEquals(5,result.proposal().diff().size());
            }
            var stop=engine.preview(new Rules.Input(snapshot,"hash",text,null,Strategy.A));
            assertEquals("BUDGET",stop.trace().fallbackReason());
            assertEquals(2,calls.get());
        } finally { server.stop(0); }
    }
}
