import type { ReactNode } from 'react';
import { PageHeader } from '@/shared/components/PageHeader';

type PageLayoutProps = {
  title?: string;
  as?: 'section' | 'main' | 'div';
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
};

export function PageLayout({ title, actions, className, children, as: Root = 'section' }: PageLayoutProps) {
  return (
    <Root className={className}>
      {title && <PageHeader title={title} actions={actions} />}
      {children}
    </Root>
  );
}
