import { DownloadOutlined, UploadOutlined } from '@ant-design/icons';
import { useAccess } from '@umijs/max';
import { Button, Space } from 'antd';
import { Suspense, useState } from 'react';
import type { ExportFilters } from '@/domains/finance/excel';
import { PaymentExcelDialog } from './dialogs';

export function ExcelActions({ filters, project, saved, disabled }: {
  filters: ExportFilters; project?: string; saved: () => void; disabled?: boolean;
}) {
  const { canImportPayments, canExportPayments } = useAccess();
  const [mode, setMode] = useState<'import' | 'export'>();
  if (!canImportPayments && !canExportPayments) return null;
  return <>
    <Space wrap size={10}>
      {canImportPayments && <Button icon={<UploadOutlined />} disabled={disabled} onClick={() => setMode('import')}>导入 Excel</Button>}
      {canExportPayments && <Button icon={<DownloadOutlined />} disabled={disabled} onClick={() => setMode('export')}>导出 Excel</Button>}
    </Space>
    {mode && <Suspense fallback={null}><PaymentExcelDialog mode={mode} filters={filters} project={project}
      close={() => setMode(undefined)} saved={saved} /></Suspense>}
  </>;
}
