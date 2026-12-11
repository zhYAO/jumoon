import type { ReactNode } from 'react';

export function PageTitle({ children }: { children: string }) {
  return <h1 className="jumoon-page-title">{children}</h1>;
}

export function PageHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  return (
    <header className="jumoon-page-header">
      <PageTitle>{title}</PageTitle>
      {actions}
    </header>
  );
}
