export default {
  theme: {
    extend: {
      colors: {
        paper: 'var(--c-paper)',
        surface: 'var(--c-surface)',
        line: 'var(--c-line)',
        ink: {
          DEFAULT: 'rgb(var(--c-ink) / <alpha-value>)',
          soft: 'rgb(var(--c-ink-soft) / <alpha-value>)',
          faint: 'rgb(var(--c-ink-faint) / <alpha-value>)',
        },
        brand: 'rgb(var(--c-brand) / <alpha-value>)',
        chinese: 'rgb(var(--c-chinese) / <alpha-value>)',
        math: 'rgb(var(--c-math) / <alpha-value>)',
        english: 'rgb(var(--c-english) / <alpha-value>)',
        success: 'rgb(var(--c-success) / <alpha-value>)',
        warn: 'rgb(var(--c-warn) / <alpha-value>)',
        danger: 'rgb(var(--c-danger) / <alpha-value>)',
      },
      fontFamily: {
        display: [
          '"Anthropic Serif"',
          'Georgia',
          '"Noto Serif SC"',
          '"Songti SC"',
          'STSong',
          'SimSun',
          'serif',
        ],
        body: [
          '"Anthropic Sans"',
          'ui-sans-serif',
          '-apple-system',
          '"Helvetica Neue"',
          'Arial',
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
          'sans-serif',
        ],
      },
      fontSize: {
        '2xs': ['13px', { lineHeight: '20px' }],
        xs: ['15px', { lineHeight: '22px' }],
        sm: ['16px', { lineHeight: '24px' }],
        base: ['18px', { lineHeight: '28px' }],
        lg: ['20px', { lineHeight: '28px' }],
        xl: ['22px', { lineHeight: '30px' }],
        '2xl': ['26px', { lineHeight: '34px' }],
        '3xl': ['30px', { lineHeight: '36px' }],
      },
      boxShadow: {
        card: '0 1px 2px rgb(20 20 19 / 0.05), 0 4px 16px rgb(20 20 19 / 0.07)',
        pop: '0 8px 28px rgb(20 20 19 / 0.13)',
      },
    },
  },
}
