// Compatibility launcher. The local server and scan logic run in Python.
const { spawn } = require("child_process");

const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const server = spawn(python, ["server.py"], { cwd: __dirname, stdio: "inherit" });

server.on("error", error => {
  console.error(`Could not start Python (${python}): ${error.message}`);
  process.exitCode = 1;
});
server.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exitCode = code ?? 0;
});
