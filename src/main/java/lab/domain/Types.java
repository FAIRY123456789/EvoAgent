package lab.domain;

import java.time.*;
import java.util.*;
import java.util.regex.Pattern;

public final class Types {
    private Types() {}
    public enum Intent { PREVIEW, ADJUST }
    public enum Outcome { READY, ASK, NO_FIT, NO_CHANGE, PAUSE, LIMIT }
    public enum Strategy { R, S, A }
    public record Volume(int sets, int count, String unit, String raw) {
        private static final Pattern FORMAT = Pattern.compile("^(\\d+)组[×xX*](\\d+)(次|拍|球|秒|分钟)(/动作)?$");
        public static Optional<Volume> parse(String raw) {
            var m = FORMAT.matcher(raw.replaceAll("\\s",""));
            if (!m.matches()) return Optional.empty();
            return Optional.of(new Volume(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)),
                    m.group(3) + Objects.toString(m.group(4), ""), raw));
        }
        public boolean counted() { return Set.of("次","拍","球").contains(unit); }
    }
    public record Drill(String name, String variant, int level, Volume volume, int seconds, Set<String> needs) {}
    private static Drill drill(String name, String variant, int seconds, String... needs) {
        return new Drill(name, variant, 1, Volume.parse("3组×20次").orElseThrow(), seconds, Set.of(needs));
    }
    // No approved production rows. A variant's time includes rest and transition.
    public static final Map<String, Drill> DEMO = Map.of(
            "clear_fh", drill("正手高远球", "demo-fed", 240, "court","partner"),
            "fw_fh_back", drill("正手后退步法", "demo-solo-back", 180, "court"),
            "fw_fh_net", drill("正手上网步法", "demo-solo-net", 200, "court"));
    public record Window(LocalDate day, int seconds, Boolean court, Boolean partner, Boolean equipment) {
        public Boolean has(String name) {
            return switch (name) {
                case "court" -> court;
                case "partner" -> partner;
                case "equipment" -> equipment;
                default -> throw new IllegalArgumentException("RESOURCE");
            };
        }
    }
    public record Task(String id, LocalDate day, String skillId, int skillLevel, String variantId,
                       List<String> blocks, int count, String unit, int secPerBlock, Set<String> requires,
                       boolean locked, Map<String, LocalDate> dates) {
        public Task {
            blocks = List.copyOf(blocks);
            requires = Set.copyOf(requires);
            dates = dates == null ? Map.of() : Map.copyOf(dates);
        }
        public LocalDate date(String b) { return dates.getOrDefault(b,day); }
        public String name() { return DEMO.get(skillId).name(); }
        public boolean allowed() {
            Drill d = DEMO.get(skillId);
            return d != null && d.variant.equals(variantId) && skillLevel == d.level &&
                    d.volume.count == count && d.volume.unit.equals(unit) && d.seconds == secPerBlock &&
                    d.needs.equals(requires) && blocks.size() == d.volume.sets && blocks.containsAll(dates.keySet());
        }
    }
    public record Completion(String eventId, String taskId, String blockId, int actualCount, String unit,
                             boolean verified, OffsetDateTime at) {}
    public record Evidence(String ref, String source, String schemaVersion, String metric, String scenario,
                           int score, String assessmentLevel, String pipeline, boolean serverOriginal,
                           boolean owned, boolean qualityOk, boolean metricValid, boolean realStroke,
                           boolean defaulted, boolean footworkReport, boolean image, boolean random) {
        public boolean valid() {
            return serverOriginal && owned && qualityOk && metricValid && realStroke && !defaulted && !random &&
                    !image && pipeline != null && !pipeline.isBlank() && !pipeline.toLowerCase(Locale.ROOT).contains("mock")
                    && Set.of("standardization.radar","assessment.dimensions").contains(source)
                    && schemaVersion != null && !schemaVersion.isBlank() && scenario != null && !scenario.isBlank()
                    && ref != null && score >= 0 && score <= 100 && metric != null &&
                    (footworkReport || !Set.of("footwork","recovery","balance","步法","回中","重心").contains(metric));
        }
        public OptionalInt delta(Evidence before) {
            return valid() && before.valid() && source.equals(before.source) && schemaVersion.equals(before.schemaVersion)
                    && metric.equals(before.metric) && scenario.equals(before.scenario) && pipeline.equals(before.pipeline)
                    ? OptionalInt.of(score - before.score) : OptionalInt.empty();
        }
    }
    public record PlanSnapshot(String fixture, OffsetDateTime clock, String zone, String planId, int version,
                               long factVersion, String catalogVersion, List<Window> windows,
                               List<Task> tasks, List<Completion> completed, List<Evidence> evidence) {
        public PlanSnapshot {
            clock = clock.atZoneSameInstant(ZoneId.of("Asia/Shanghai")).toOffsetDateTime();
            windows = List.copyOf(windows);
            tasks = List.copyOf(tasks);
            completed = List.copyOf(completed);
            evidence = evidence == null ? List.of() : evidence.stream().filter(Evidence::valid).toList();
            if (!"DEMO_ONLY".equals(fixture) || !"demo-1".equals(catalogVersion) || !"Asia/Shanghai".equals(zone)
                    || clock.getOffset().getTotalSeconds()!=28800 || version < 0 || factVersion < 0 ||
                    tasks.isEmpty() || tasks.size()>40 || windows.size()>14) throw new IllegalArgumentException("SCOPE");
            Set<String> ids = new HashSet<>(), blocks = new HashSet<>(), events = new HashSet<>(), bound = new HashSet<>();
            Set<LocalDate> days = new HashSet<>();
            for (Window w : windows) {
                if (!days.add(w.day) || w.seconds<0 || w.seconds>86400 ||
                        w.day.isBefore(clock.toLocalDate()) || w.day.isAfter(clock.toLocalDate().plusDays(13)))
                    throw new IllegalArgumentException("WINDOW");
            }
            for (Task t : tasks) {
                if (!ids.add(t.id) || !t.allowed() || !t.id.matches("[\\w-]{1,64}")) throw new IllegalArgumentException("TASK");
                for (String b : t.blocks) if (!blocks.add(b) || !b.matches("[\\w-]{1,64}")) throw new IllegalArgumentException("BLOCK");
            }
            for (Completion c : completed) {
                if (!events.add(c.eventId) || c.actualCount<=0 || (c.at!=null && c.at.isAfter(clock)))
                    throw new IllegalArgumentException("EVENT");
                if (c.taskId == null || c.blockId == null || !c.verified) continue;
                if (!bound.add(c.blockId) || tasks.stream().noneMatch(t -> t.id.equals(c.taskId)
                        && t.blocks.contains(c.blockId) && t.unit.equals(c.unit) && c.actualCount <= t.count))
                    throw new IllegalArgumentException("BINDING");
            }
        }
        public LocalDate today() { return clock.toLocalDate(); }
        public boolean inRange(LocalDate day) { return !day.isBefore(today()) && !day.isAfter(today().plusDays(13)); }
        public Task task(String id) { return tasks.stream().filter(t -> t.id.equals(id)).findFirst().orElseThrow(); }
        public boolean done(Task t, String b) {
            return completed.stream().anyMatch(c -> c.verified && t.id.equals(c.taskId) && b.equals(c.blockId)
                    && c.actualCount==t.count && t.unit.equals(c.unit));
        }
        public List<String> left(Task t) { return t.blocks.stream().filter(b -> !done(t,b)).toList(); }
        public boolean partial() {
            return completed.stream().anyMatch(c -> c.verified && c.taskId!=null && c.blockId!=null
                    && c.actualCount != task(c.taskId).count);
        }
    }
    // firstGroups > 0 authorizes only this ordered prefix to move. Zero means the whole remainder.
    public record Move(String taskId, List<LocalDate> days, int firstGroups) {
        public Move { days = List.copyOf(days); }
    }
    public record ChangeRequest(Intent intent, List<Move> moves, List<String> keep, List<Window> windows,
                                List<String> evidenceRefs, String issue, String question) {
        public ChangeRequest {
            moves = List.copyOf(moves);
            keep = List.copyOf(keep);
            windows = List.copyOf(windows);
            evidenceRefs = List.copyOf(evidenceRefs);
        }
        public ChangeRequest withMoves(List<Move> m) {
            return new ChangeRequest(intent,m,keep,windows,evidenceRefs,issue,question);
        }
    }
    public record Diff(String taskId, String blockId, LocalDate from, LocalDate to) {}
    public record Usage(LocalDate day, int used, int limit) {}
    public record Proposal(Outcome outcome, Intent intent, int baseVersion, String snapshotHash, List<Diff> diff,
                           List<String> reasonCodes, List<String> evidenceRefs, List<Usage> daily,
                           List<String> unscheduled, String question, int shortage, boolean confirmable) {
        public Proposal {
            diff = List.copyOf(diff);
            reasonCodes = List.copyOf(reasonCodes);
            evidenceRefs = List.copyOf(evidenceRefs);
            daily = List.copyOf(daily);
            unscheduled = List.copyOf(unscheduled);
        }
    }
}
