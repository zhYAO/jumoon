import { CloudUploadOutlined, ExpandOutlined, UploadOutlined } from '@ant-design/icons';
import { Button, Image, Spin, message } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';
import { fileBlob, requests, type RequestDetail } from '@/domains/finance/requests';
import { usePreviewTrigger } from './previewEscape';
import styles from './paymentForm.less';

export type ScreenshotValue = File | { requestId: number; name: string };

export function storedScreenshot(detail?: RequestDetail) {
  const image = detail?.files.find(file => file.purpose === 'cooperation' && ['image/png', 'image/jpeg'].includes(file.type));
  return image && detail ? { requestId: detail.id, name: image.name } : undefined;
}

function useScreenshot(value?: ScreenshotValue) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ source: ScreenshotValue; url?: string }>();
  useEffect(() => {
    if (!value) return;
    let active = true;
    let url: string | undefined;
    async function load(source: ScreenshotValue) {
      try {
        const blob = 'requestId' in source ? fileBlob(await requests.file(source.requestId, 'cooperation')) : source;
        if (active) {
          url = URL.createObjectURL(blob);
          setResult({ source, url });
        }
      } catch {
        if (active) setResult({ source });
      }
    }
    void load(value);
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [value, attempt]);
  return { image: result?.source === value ? result : undefined, retry: () => { setResult(undefined); setAttempt(n => n + 1); } };
}

type ScreenshotProps = {
  id?: string;
  value?: ScreenshotValue;
  onChange?: (file?: File) => void;
  disabled?: boolean;
};

export function CooperationScreenshot({ id, value, onChange, disabled }: ScreenshotProps) {
  const input = useRef<HTMLInputElement>(null);
  const [visible, setVisible] = useState(false);
  const hidePreview = useCallback(() => setVisible(false), []);
  const { trigger, close } = usePreviewTrigger(visible, hidePreview);
  const [dragging, setDragging] = useState(false);
  const [failedPreview, setFailedPreview] = useState<string>();
  const { image, retry } = useScreenshot(value);
  const preview = image?.url && image.url !== failedPreview ? image.url : undefined;
  const editable = !!onChange;
  function select(file?: File) {
    if (!file || disabled) return;
    if (!/\.(png|jpe?g)$/i.test(file.name) || (file.type && !['image/png', 'image/jpeg'].includes(file.type))) {
      message.error('请上传 PNG、JPG 或 JPEG 图片');
      return;
    }
    onChange?.(file);
  }

  return <>
    {editable && <input hidden type="file" accept=".png,.jpg,.jpeg" aria-label="选择达人合作截图" ref={input} disabled={disabled}
      onChange={event => { select(event.target.files?.[0]); event.target.value = ''; }} />}
    {!value && editable && <button type="button" id={id} className={styles.drop} disabled={disabled}
      data-dragging={dragging}
      onClick={() => input.current?.click()}
      onDragOver={event => { event.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => {
        event.preventDefault();
        setDragging(false);
        if (event.dataTransfer.files.length > 1) message.error('每次只能上传一张合作截图');
        else select(event.dataTransfer.files[0]);
      }}>
      <CloudUploadOutlined /><span><strong>点击上传截图</strong> 或将图片拖到这里<small>支持 PNG、JPG、JPEG 格式</small></span>
    </button>}
    {value && <div className={styles.screenshot}>
      {!image ? <Spin size="small" /> : preview && <div className={styles.thumbnail}>
        <Image width={66} height={81} src={preview} alt={value.name}
          onError={() => { setVisible(false); setFailedPreview(preview); }}
          preview={{ visible, onVisibleChange: open => open ? setVisible(true) : close(), mask: <ExpandOutlined /> }} />
      </div>}
      <div>
        <div className={styles.filename}><strong>{value.name}</strong>{editable && <small>PNG、JPG 或 JPEG</small>}</div>
        <div className={styles.links}>
          {preview && <Button ref={trigger} type="link" onClick={() => setVisible(true)}>预览大图</Button>}
          {image?.url && !preview && <span role="alert">{editable ? '截图无法预览，请替换' : '截图无法预览'}</span>}
          {image && !image.url && <Button type="link" onClick={retry}>重新加载截图</Button>}
          {editable && <>
            <Button type="link" id={id} disabled={disabled} onClick={() => input.current?.click()}>替换</Button>
            <Button type="link" danger disabled={disabled} onClick={() => onChange?.()}>移除</Button>
          </>}
        </div>
      </div>
    </div>}
  </>;
}

export function ReceiptField({ value, onChange, disabled }: {
  value?: File; onChange: (file?: File) => void; disabled: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  return <div className={styles.receipt}>
    <input type="file" hidden aria-label="选择付款凭证" accept=".png,.jpg,.jpeg,.pdf" ref={input} disabled={disabled}
      onChange={event => {
        const file = event.target.files?.[0];
        if (file) onChange(file);
        event.target.value = '';
      }} />
    <Button icon={<UploadOutlined />} disabled={disabled} onClick={() => input.current?.click()}>{value ? '替换凭证' : '添加凭证'}</Button>
    {value && <span>{value.name}<Button type="link" disabled={disabled} danger onClick={() => onChange()}>移除</Button></span>}
  </div>;
}
