import { spawnSync } from "node:child_process";

const emit = (value) => process.stdout.write(JSON.stringify(value) + "\n");
const pass = () => emit({ continue: true });

const chunks = [];
for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
const input = Buffer.concat(chunks).toString("utf8");
const executable = process.env.WBO_EXECUTABLE || "wbo";

try {
  const result = spawnSync(executable, ["continuity", "hook", "workbuddy"], {
    input,
    encoding: "utf8",
    timeout: 7000,
    maxBuffer: 1024 * 1024,
    windowsHide: true,
  });

  if (result.error || result.status !== 0 || typeof result.stdout !== "string") {
    if (result.error) process.stderr.write("WBO hook unavailable: " + result.error.message + "\n");
    else if (result.stderr) process.stderr.write(result.stderr.slice(0, 1000));
    pass();
  } else {
    try {
      const output = JSON.parse(result.stdout);
      if (!output || typeof output !== "object" || Array.isArray(output)) throw new Error("Hook output must be a JSON object");
      emit(output);
    } catch (error) {
      process.stderr.write("WBO hook returned invalid JSON: " + error.message + "\n");
      pass();
    }
  }
} catch (error) {
  process.stderr.write("WBO hook wrapper failed: " + error.message + "\n");
  pass();
}
