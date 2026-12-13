import { readFileSync, readdirSync } from 'node:fs';
import { join, posix, relative, sep } from 'node:path';
import ts from 'typescript';
import { expect, it } from 'vitest';
import { buildAccessMap } from '@/domains/iam/utils/accessFactory';
import { listPageTheme, systemListPageTheme } from '@/shared/theme';
import routes from '../config/routes';
import staffRoutes from '../config/staffRoutes.json';
import { pagePaths, staffMenus } from '@/domains/iam/utils/staffMenus';

it('业务路由、授权菜单和 Umi 访问标识保持一致', () => {
  const pages = routes.filter(r => r.component && r.layout !== false && r.path !== '/');
  expect(pages).toEqual(staffRoutes);
  const paths = pages.map(r => r.path);
  expect(new Set(paths).size).toBe(paths.length);
  const granted = [...pages].reverse().map(({ path, name }, id) => ({ id, path, name: name ?? '', parentId: 0 }));
  expect(pagePaths(staffMenus(granted))).toEqual([...paths].reverse());
  for (const page of staffRoutes) {
    if (page.access) expect(Object.hasOwn(buildAccessMap(), page.access)).toBe(true);
  }
});

it('通用列表主题保持表单尺寸和品牌色', () => {
  for (const theme of [listPageTheme, systemListPageTheme]) {
    expect(theme.token).toMatchObject({ colorPrimary: '#1b2144', controlHeight: 44, borderRadius: 6 });
  }
});

function* sources(directory: string): Generator<string> {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory() && !entry.name.startsWith('.')) yield* sources(path);
    if (entry.isFile() && /\.tsx?$/.test(path)) yield path;
  }
}

function violations(file: string, code: string) {
  const errors: string[] = [];
  const page = file.startsWith('pages/');
  const source = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true);
  function visit(node: ts.Node) {
    if (ts.isImportDeclaration(node) && node.importClause?.isTypeOnly) return;
    if (ts.isExportDeclaration(node) && node.isTypeOnly) return;
    if (ts.isImportTypeNode(node)) return;
    if (ts.isStringLiteralLike(node) || ts.isTemplateHead(node)) {
      const spec = node.text;
      const target = spec.startsWith('.') ? posix.join(posix.dirname(file), spec) : spec.replace(/^@\//, '');
      const bindings = ts.isImportDeclaration(node.parent) && node.parent.importClause?.namedBindings;
      const names = bindings && ts.isNamedImports(bindings)
        ? bindings.elements.filter(item => !item.isTypeOnly).map(item => (item.propertyName ?? item.name).text)
        : null;
      const direct = /^shared\/api\/client(?:\.ts)?$/.test(target) && (!names || names.includes('apiRequest'));
      if (page && (spec.startsWith('/admin-api/') || direct || spec === 'axios' ||
          (spec === '@umijs/max' && names?.includes('request'))))
        errors.push(file + ' 应通过领域服务访问接口');
      if (/^echarts(?:-for-react)?(?:\/|$)/.test(spec) && file !== 'domains/finance/charts/ChartRenderer.tsx')
        errors.push(file + ' 图表运行时仅在异步渲染器中加载');
      if (/(^|\/)ChartRenderer(\.tsx?)?$/.test(target) && !(ts.isCallExpression(node.parent) && node.parent.expression.kind === ts.SyntaxKind.ImportKeyword))
        errors.push(file + ' 应异步加载图表渲染器');
    }
    if (page && ts.isCallExpression(node)) {
      const callee = node.expression.getText(source);
      if (['fetch', 'window.fetch', 'globalThis.fetch'].includes(callee))
        errors.push(file + ' 应通过领域服务访问接口');
    }
    ts.forEachChild(node, visit);
  }
  ts.forEachChild(source, visit);
  return errors;
}

it('页面不直连接口，图表库不进入同步依赖', () => {
  expect(violations('pages/Demo.tsx', "import { apiRequest } from '../shared/api/client'; fetch('/admin-api/x');")).toHaveLength(3);
  expect(violations('pages/Demo.tsx', "import { isApiError } from '@/shared/api/client';")).toEqual([]);
  expect(violations('app.tsx', "import 'echarts'; import './ChartRenderer';")).toHaveLength(2);
  expect(violations('app.tsx', "import type { X } from 'echarts'; import('./ChartRenderer');")).toEqual([]);
  const errors = [...sources('src')].flatMap(file => violations(relative('src', file).split(sep).join('/'), readFileSync(file, 'utf8')));
  expect(errors).toEqual([]);
});
