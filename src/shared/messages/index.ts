import auth from './auth';
import common from './common';
import layout from './layout';
import system from './system';

const messages: Record<string, string> = { ...auth, ...common, ...layout, ...system };

export function t(id: string, values?: Record<string, string | number>): string {
  const text = messages[id] ?? id;
  if (!values) return text;
  return text.replace(/\{(\w+)\}/g, (placeholder, key: string) =>
    String(values[key] ?? placeholder),
  );
}
