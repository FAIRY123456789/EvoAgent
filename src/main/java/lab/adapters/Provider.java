package lab.adapters;

import lab.application.Engine;
import lab.eval.ReplayModel;
import java.net.URI;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.ai.chat.model.ChatModel;
import org.springframework.ai.openai.*;

public final class Provider {
    private Provider() {}
    public static Engine.Models configured() {
        return configured(System.getenv());
    }
    static Engine.Models configured(java.util.Map<String,String> env) {
        if ("replay".equals(env.get("LAB_MODEL_MODE")))
            return (in,r) -> new ReplayModel(r,in.strategy(),"");
        boolean bridge="deepseek-demo".equals(env.get("LAB_MODEL_MODE"));
        if (!bridge && !"local".equals(env.get("LAB_MODEL_MODE"))) return (in,r) -> null;
        String model=env.getOrDefault("LAB_MODEL_NAME","");
        String key=env.getOrDefault("LAB_MODEL_KEY","");
        URI url=URI.create(env.getOrDefault("LAB_MODEL_URL",""));
        int calls=Integer.parseInt(env.getOrDefault("LAB_APPROVED_MAX_CALLS","0"));
        // Only an ephemeral loopback credential enters Java. The metered adapter
        // owns the external API key and the exact set of allowed synthetic prompts.
        if (calls<=0 || key.isBlank() || model.isBlank() ||
                (bridge ? !"deepseek-flash".equals(model) : model.toLowerCase().contains("deepseek")) ||
                !"127.0.0.1".equals(url.getHost()) || url.getUserInfo()!=null || url.getQuery()!=null ||
                !"http".equals(url.getScheme()) || !"/v1".equals(url.getPath())) return (in,r) -> null;
        int ms=Math.max(100,Math.min(15000,Integer.parseInt(env.getOrDefault("LAB_MODEL_TIMEOUT_MS","8000"))));
        var options=OpenAiChatOptions.builder().baseUrl(url.toString()).apiKey(key).model(model)
                .timeout(Duration.ofMillis(ms)).maxRetries(0).temperature(0.0).store(false).build();
        var modelClient=OpenAiChatModel.builder().options(options).build();
        var left=new AtomicInteger(calls);
        ChatModel guarded=new ChatModel() {
            public org.springframework.ai.chat.prompt.ChatOptions getOptions() {return modelClient.getOptions();}
            public org.springframework.ai.chat.model.ChatResponse call(org.springframework.ai.chat.prompt.Prompt prompt) {
                if (left.getAndDecrement()<=0) throw new Engine.Stop("BUDGET");
                return modelClient.call(prompt);
            }
        };
        return (in,r)->guarded;
    }
}
