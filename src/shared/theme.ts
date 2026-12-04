import type { ThemeConfig } from 'antd';

const primaryColor = '#1b2144';
const optionHoverBackground = 'var(--jumoon-option-hover-bg)';

export const appTheme: ThemeConfig = {
  components: {
    Select: {
      optionSelectedColor: 'var(--jumoon-option-selected-color)',
      optionSelectedBg: 'var(--jumoon-option-selected-bg)',
      optionActiveBg: optionHoverBackground,
    },
    DatePicker: {
      colorPrimary: primaryColor,
      cellHoverBg: optionHoverBackground,
      cellActiveWithRangeBg: '#eee7f6',
    },
  },
};

export const listButtonConfig = { autoInsertSpace: false };

export const listPageTheme: ThemeConfig = {
  token: {
    colorPrimary: primaryColor,
    colorBorder: '#dde2eb',
    controlHeight: 44,
    borderRadius: 6,
    fontFamily: 'inherit',
  },
};

export const systemListPageTheme: ThemeConfig = {
  token: { ...listPageTheme.token, colorText: '#253047', colorLink: '#665282' },
};
