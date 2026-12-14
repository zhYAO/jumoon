import { Button, Image, message } from 'antd';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { fileBlob, requests, saveFile, type PaymentFilePurpose } from '@/domains/finance/requests';
import { isApiError } from '@/shared/api/client';
import { capturePreviewEscape } from './previewEscape';

type Props = { id: number; purpose: PaymentFilePurpose; children: ReactNode; size?: 'small' };

export default function PaymentAttachment({ id, purpose, children, size }: Props) {
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<{ url: string; name: string }>();
  const trigger = useRef<HTMLButtonElement>(null);
  const pending = useRef<Promise<unknown>>();
  useEffect(() => () => { pending.current = undefined; }, [id, purpose]);
  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview.url);
  }, [preview]);

  const closePreview = useCallback(() => {
    setPreview(undefined);
    trigger.current?.focus({ preventScroll: true });
  }, []);

  useLayoutEffect(() => {
    if (preview) return capturePreviewEscape(closePreview);
  }, [preview, closePreview]);

  async function open() {
    if (pending.current) return;
    const request = requests.file(id, purpose);
    pending.current = request;
    setLoading(true);
    try {
      const file = await request;
      if (pending.current !== request) return;
      if (file.type === 'image/png' || file.type === 'image/jpeg') {
        setPreview({ url: URL.createObjectURL(fileBlob(file)), name: file.name });
      } else {
        saveFile(file);
      }
    } catch (error) {
      if (pending.current === request && !isApiError(error)) message.error('附件读取失败，请重试');
    } finally {
      if (pending.current === request) {
        pending.current = undefined;
        setLoading(false);
      }
    }
  }

  return <>
    <Button ref={trigger} size={size} type="link" loading={loading} onClick={open}>{children}</Button>
    {preview && <Image wrapperStyle={{ display: 'none' }} src={preview.url} alt={preview.name}
      onError={() => { closePreview(); message.error('图片无法预览，请检查文件'); }}
      preview={{ visible: true, onVisibleChange: visible => { if (!visible) closePreview(); } }} />}
  </>;
}
