import type { ReactNode } from 'react';
import { PageHeader } from '@/shared/components/PageHeader';

type PageLayoutProps = {
  title: string;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
};

export function PageLayout({ title, actions, className, children }: PageLayoutProps) {
  return (
    <section className={className}>
      <PageHeader title={title} actions={actions} />
      {children}
    </section>
  );
}
