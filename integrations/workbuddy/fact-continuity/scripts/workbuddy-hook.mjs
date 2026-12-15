import { spawnSync } from "node:child_process";

const emit = (value) => process.stdout.write(JSON.stringify(value) + "\n");
const pass = () => emit({ continue: true });
const fail = (message) => {
  process.stderr.write("WBO WorkBuddy Hook: " + String(message).slice(0, 1600) + "\n");
  pass();
};

const chunks = [];
for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
const input = Buffer.concat(chunks).toString("utf8");
const executable = process.env.WBO_EXECUTABLE || "wbo";

if (process.platform === "win32" && /\.(?:cmd|bat)$/i.test(executable)) {
  fail("WBO_EXECUTABLE must point to the native wbo.exe executable, not a .cmd or .bat wrapper.");
} else {
  try {
    const result = spawnSync(executable, ["continuity", "hook", "workbuddy"], {
      input,
      encoding: "utf8",
      timeout: 7000,
      maxBuffer: 1024 * 1024,
      windowsHide: true,
      env: { ...process.env, PYTHONUTF8: "1" },
    });

    if (result.stderr) process.stderr.write(result.stderr.slice(0, 1000));
    if (result.error || result.status !== 0 || typeof result.stdout !== "string") {
      const details = [result.error && result.error.message, result.stdout].filter(Boolean).join("\n");
      fail("WBO command failed or returned a non-zero exit status. " + details);
    } else {
      try {
        const output = JSON.parse(result.stdout);
        if (!output || typeof output !== "object" || Array.isArray(output)) throw new Error("Hook output must be a JSON object");
        emit(output);
      } catch (error) {
        fail("WBO hook returned invalid JSON: " + error.message);
      }
    }
  } catch (error) {
    fail("WBO hook wrapper failed: " + error.message);
  }
}
