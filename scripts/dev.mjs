import { spawn } from 'node:child_process';

const [mode, ...frontendArgs] = process.argv.slice(2);
const frontendPort = process.env.PORT || '7788';
const children = [];
let stopping = false;

function stop(exitCode) {
  if (stopping) return;
  stopping = true;
  process.exitCode = exitCode;

  for (const { pid } of children) {
    if (!pid) continue;
    try {
      // Stop the whole process group, including child servers and workers.
      process.kill(-pid, 'SIGTERM');
    } catch (error) {
      if (error.code !== 'ESRCH') throw error;
    }
  }
}

function start(name, command, args, options) {
  const child = spawn(command, args, {
    ...options,
    detached: true,
    stdio: 'inherit',
  });
  children.push(child);

  child.once('error', (error) => {
    console.error(`${name}启动失败：${error.message}`);
    stop(1);
  });
  child.once('exit', (code, signal) => {
    if (stopping) return;
    console.error(`${name}已退出（${signal ?? code}）`);
    stop(code || 1);
  });
}

process.on('SIGINT', () => stop(130));
process.on('SIGTERM', () => stop(143));

start('前端', 'max', ['dev', ...frontendArgs], {
  env: {
    ...process.env,
    HOST: process.env.HOST || 'localhost',
    PORT: frontendPort,
    STRICT_PORT: frontendPort,
  },
});

if (mode !== 'frontend') {
  start('后端', 'uv', [
    'run', '--locked', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000',
  ], {
    cwd: new URL('../backend/', import.meta.url),
    env: {
      ...process.env,
      DATABASE_URL: process.env.DATABASE_URL || 'postgresql+psycopg:///jumoon',
      APP_ORIGIN: process.env.APP_ORIGIN || `http://localhost:${frontendPort}`,
    },
  });
}
