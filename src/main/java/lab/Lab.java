package lab;

import java.nio.charset.StandardCharsets;
import java.security.*;
import lab.adapters.Provider;
import lab.application.*;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@SpringBootApplication
@RestController
public class Lab {
    private final String serviceKey=System.getenv().getOrDefault("LAB_SERVICE_KEY","");
    private final Engine engine=new Engine(Provider.configured(),
            "deepseek-demo".equals(System.getenv("LAB_MODEL_MODE")) ? 12500 : 15000);
    public static void main(String[] args) { SpringApplication.run(Lab.class,args); }

    @PostMapping("/internal/v1/plan-preview")
    ResponseEntity<?> preview(@RequestHeader(value="X-Lab-Service", defaultValue="") String key,
                              @RequestHeader(value="X-Lab-Replay-Fault", defaultValue="") String fault,
                              @RequestBody Rules.Input input) {
        if (serviceKey.length()<32 || !MessageDigest.isEqual(serviceKey.getBytes(StandardCharsets.UTF_8),
                key.getBytes(StandardCharsets.UTF_8))) return ResponseEntity.status(401).build();
        if (input.snapshot()==null || input.strategy()==null || input.snapshotHash()==null ||
                !input.snapshotHash().matches("[0-9a-f]{64}") || (input.fields()==null)==(input.text()==null) ||
                input.text()!=null && input.text().length()>500) return ResponseEntity.badRequest().build();
        try {
            if (!fault.isEmpty() && "replay".equals(System.getenv("LAB_MODEL_MODE"))) {
                Engine replay = new Engine((i,r) -> new lab.eval.ReplayModel(r,i.strategy(),fault),
                        fault.equals("timeout") ? 100 : 15000);
                return ResponseEntity.ok(replay.preview(input));
            }
            return ResponseEntity.ok(engine.preview(input));
        }
        catch(RuntimeException e) { return ResponseEntity.unprocessableContent().build(); }
    }
}
