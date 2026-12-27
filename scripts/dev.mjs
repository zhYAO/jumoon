import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';

const [mode, ...frontendArgs] = process.argv.slice(2);
const frontendPort = process.env.PORT || '7788';
const isWindows = process.platform === 'win32';
const maxCli = createRequire(import.meta.url).resolve('@umijs/max/bin/max.js');
const children = [];
let stopping = false;

function stop(exitCode) {
  if (stopping) return;
  stopping = true;
  process.exitCode = exitCode;

  for (const child of children) {
    const { pid } = child;
    if (!pid) continue;

    if (isWindows) {
      if (child.exitCode !== null || child.signalCode !== null) continue;
      const { status } = spawnSync('taskkill.exe', ['/pid', String(pid), '/t', '/f'], {
        stdio: 'ignore',
        windowsHide: true,
      });
      if (status !== 0) child.kill();
      continue;
    }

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
    detached: !isWindows,
    windowsHide: true,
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

const backend = {
  cwd: new URL('../backend/', import.meta.url),
  env: {
    ...process.env,
    DATABASE_URL: process.env.DATABASE_URL || 'postgresql+psycopg:///jumoon',
    APP_ORIGIN: process.env.APP_ORIGIN || `http://localhost:${frontendPort}`,
  },
};

if (mode !== 'frontend') {
  // FastAPI connects lazily. Check the same database before Umi advertises a usable URL.
  const { status, error } = spawnSync('uv', ['run', '--locked', 'python', 'check_dev_db.py'], {
    ...backend,
    stdio: 'inherit',
    windowsHide: true,
  });
  if (error) console.error(`数据库检查启动失败：${error.message}`);
  if (status !== 0) process.exit(status ?? 1);
}

process.on('SIGINT', () => stop(130));
process.on('SIGTERM', () => stop(143));

start('前端', process.execPath, [maxCli, 'dev', ...frontendArgs], {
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
  ], backend);
}
