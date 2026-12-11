const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const yaml = require('yaml');

const read = path => fs.readFileSync(path, 'utf8');
const { services, volumes } = yaml.parse(read('compose.yaml'));
const workflow = yaml.parse(read('.github/workflows/release.yml'));

for (const [env, project, backend, db, concurrency, buffers, cache] of [
  ['uat', 'uat', '512m', '768m', '2', '192MB', '512MB'],
  ['prod', 'production', '768m', '1536m', '4', '512MB', '1536MB'],
]) {
  test(env + ' server budget and separate database identities', () => {
    const vars = Object.fromEntries(read('.env.' + env + '.example').split(/\r?\n/)
      .filter(line => /^[A-Z_]+=/.test(line) || /^ARGON2_/.test(line))
      .map(line => line.split(/=(.*)/s).slice(0, 2)));
    const expected = { COMPOSE_PROJECT_NAME: 'jumoon-' + project, FRONTEND_MEM_LIMIT: '128m',
      BACKEND_MEM_LIMIT: backend, DB_MEM_LIMIT: db, ARGON2_CONCURRENCY: concurrency,
      PG_SHARED_BUFFERS: buffers, PG_EFFECTIVE_CACHE_SIZE: cache, PG_MAX_CONNECTIONS: '35',
      PG_WORK_MEM: '4MB', PG_MAINTENANCE_WORK_MEM: '64MB' };
    for (const [key, value] of Object.entries(expected)) assert.equal(vars[key], value, key);
    assert.notEqual(new URL(vars.DATABASE_URL).username, new URL(vars.MIGRATE_DATABASE_URL).username);
  });
}

test('compose dependencies, storage, health and exposure', () => {
  assert.deepEqual(Object.keys(services).sort(), ['backend', 'db', 'frontend', 'migrate']);
  assert.deepEqual(Object.keys(volumes).sort(), ['pgdata', 'static']);
  assert.deepEqual(services.frontend.ports, ['80:80', '443:443']);
  for (const name of ['backend', 'migrate', 'db']) assert.equal(services[name].ports, undefined);
  assert.equal(services.db.image, 'postgres:18');
  assert.equal(services.db.oom_score_adj, -500);
  assert.match(services.db.healthcheck.test[1], /pg_isready/);
  assert.deepEqual(services.db.volumes, ['pgdata:/var/lib/postgresql']);
  assert.equal(services.migrate.mem_limit, '192m');
  assert.deepEqual(services.migrate.profiles, ['migrate']);
  assert.equal(services.migrate.image, services.backend.image);
  assert.match(services.backend.healthcheck.test.at(-1), /urllib.request.urlopen.*healthz/);
  for (const svc of [services.migrate, services.backend]) assert.equal(svc.depends_on.db.condition, 'service_healthy');
  assert.equal(services.frontend.depends_on.backend.condition, 'service_healthy');
  assert(services.frontend.volumes.includes('static:/usr/share/nginx/html:ro'));
});

test('nginx substitution allowlist matches compose and image template', () => {
  const nginx = read('nginx.conf'), image = read('Dockerfile');
  const expected = Object.keys(services.frontend.environment).sort();
  assert.deepEqual([...new Set([...nginx.matchAll(/\$\{(\w+)\}/g)].map(m => m[1]))].sort(), expected);
  assert.deepEqual(image.match(/NGINX_ENVSUBST_FILTER='\^\(([^)]+)\)\$'/)[1].split('|').sort(), expected);
  for (const path of ['/etc/nginx/templates/default.conf.template', '/opt/jumoon-dist', '/usr/share/nginx/html']) {
    assert(image.includes(path), path);
  }
  for (const rule of ['gzip_static on;', 'http2 on;', 'try_files $uri =404;', 'proxy_request_buffering off;',
    'client_max_body_size 28m;', 'proxy_read_timeout 120s;', 'immutable', 'no-cache', 'max-age=86400']) {
    assert(nginx.includes(rule), rule);
  }
});

test('release workflow checks, branch isolation and permission scope', () => {
  assert.deepEqual(workflow.on.push.branches, ['uat', 'main']);
  assert.deepEqual(workflow.on.pull_request.branches, ['uat', 'main']);
  assert.deepEqual(workflow.permissions, { contents: 'read' });
  const jobs = workflow.jobs, build = jobs['build-and-verify'];
  assert.deepEqual(build.needs, ['frontend-check', 'backend-check']);
  assert.match(workflow.concurrency.group, /deploy-production.*deploy-uat/);
  assert.match(workflow.concurrency['cancel-in-progress'], /== 'pull_request'/);
  assert.match(jobs.deploy.if, /push.*uat.*main/);
  assert.equal(jobs.deploy.permissions['id-token'], 'write');
  assert.equal(jobs.deploy.needs, 'build-and-verify');
  assert.equal(jobs['backend-check'].services.postgres.image, services.db.image);
  assert(build.steps.findIndex(step => step.name?.startsWith('Validate branch')) <
    build.steps.findIndex(step => step.id === 'publish'));
});

test('release files have LF line endings', () => {
  for (const path of ['deploy.sh', 'scripts/smoke-images.sh', 'scripts/invoke-release.sh', 'compose.yaml',
    '.env.uat.example', '.env.prod.example', 'nginx.conf', 'Dockerfile', 'backend/Dockerfile',
    '.github/workflows/release.yml', 'scripts/chart-files.mjs', 'scripts/check-login-prefetch.mjs']) {
    assert(!read(path).includes('\r'), path);
  }
});
