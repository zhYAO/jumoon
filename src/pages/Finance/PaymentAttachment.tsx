import { Button, Image, message } from 'antd';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { fileBlob, requests, saveFile, type PaymentFilePurpose } from '@/domains/finance/requests';
import { isApiError } from '@/shared/api/client';
import { usePreviewTrigger } from './previewEscape';
import styles from './index.less';

type Props = { id: number; purpose: PaymentFilePurpose; children: ReactNode; size?: 'small' };

export default function PaymentAttachment({ id, purpose, children, size }: Props) {
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<{ url: string; name: string }>();
  const clearPreview = useCallback(() => setPreview(undefined), []);
  const { trigger, close: closePreview } = usePreviewTrigger(!!preview, clearPreview);
  const pending = useRef<Promise<unknown>>();
  useEffect(() => () => { pending.current = undefined; }, [id, purpose]);
  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview.url);
  }, [preview]);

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
      if (pending.current !== request || (isApiError(error) && error.code === 401)) return;
      message.error(isApiError(error) && [403, 404].includes(error.code)
        ? error.message : '附件读取失败，请重试');
    } finally {
      if (pending.current === request) {
        pending.current = undefined;
        setLoading(false);
      }
    }
  }

  return <>
    <Button ref={trigger} size={size} type="link" className={styles.fileButton}
      aria-busy={loading} loading={loading && { delay: 160 }} onClick={open}>
      <span className={styles.fileLabel}>{children}</span>
    </Button>
    {preview && <Image wrapperStyle={{ display: 'none' }} src={preview.url} alt={preview.name}
      onError={() => { closePreview(); message.error('图片无法预览，请检查文件'); }}
      preview={{ visible: true, onVisibleChange: visible => { if (!visible) closePreview(); } }} />}
  </>;
}
