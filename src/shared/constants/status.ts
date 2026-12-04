/** 与后端约定：0 正常 / 1 停用 */
export const STATUS = {
  ENABLE: 0,
  DISABLE: 1,
} as const;

export type StatusValue = (typeof STATUS)[keyof typeof STATUS];

