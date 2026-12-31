const fs = require("node:fs");
const { spawnSync } = require("node:child_process");
const { dirname, join, relative, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { pathToFileURL } = require("node:url");

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const root = fs.mkdtempSync(join(tmpdir(), "eduagent-"));
for (const [name, text] of Object.entries(input.files)) {
  const file = resolve(root, name);
  fs.mkdirSync(dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}

function execute(binary, args, timeout = 3500) {
  const result = spawnSync(binary, args, { cwd: root, encoding: "utf8", timeout, maxBuffer: 12000 });
  return {
    exit: result.status ?? 124,
    stdout: result.stdout?.slice(0, 12000) ?? "",
    stderr: result.error?.code === "ETIMEDOUT" ? "Command timed out" : result.stderr?.slice(0, 12000) ?? "",
  };
}

function snapshot(directory, files, budget) {
  for (const item of fs.readdirSync(directory, { withFileTypes: true })) {
    const file = resolve(directory, item.name);
    if (item.isDirectory()) snapshot(file, files, budget);
    if (!item.isFile()) continue;
    const size = fs.statSync(file).size;
    if (++budget.files > 24 || (budget.bytes += size) > 250000) throw new Error("Workspace capacity exceeded");
    files[relative(root, file)] = fs.readFileSync(file, "utf8");
  }
}

if (input.command !== undefined) {
  const result = execute("/bin/sh", ["-lc", input.command]);
  const files = Object.create(null);
  try {
    snapshot(root, files, { files: 0, bytes: 0 });
    result.files = files;
  } catch (error) {
    result.stderr += "\n" + error.message;
  }
  console.log(JSON.stringify(result));
} else {
  const entry = pathToFileURL(resolve(root, input.entry)).href;
  const program = [
    "const fn = (await import(process.argv[1])).default;",
    "const answer = await fn(JSON.parse(process.argv[2]));",
    "process.stdout.write('\u001e' + JSON.stringify(answer));",
  ].join(" ");
  const checks = input.tests.map(({ name, input: sample }) => {
    const result = execute(process.execPath, ["--input-type=module", "-e", program, entry, JSON.stringify(sample)], 1250);
    const reportStart = result.stdout.lastIndexOf("\u001e");
    return { name, exit: result.exit, actual: reportStart >= 0 ? result.stdout.slice(reportStart + 1) : null,
      stdout: reportStart >= 0 ? result.stdout.slice(0, reportStart) : result.stdout, stderr: result.stderr };
  });
  console.log(JSON.stringify({ checks }));
}
