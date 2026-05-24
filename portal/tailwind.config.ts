import type { Config } from 'tailwindcss'

export default {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        'redact-high': '#EF4444',
        'redact-medium': '#F59E0B',
        'redact-low': '#6B7280',
      },
    },
  },
  plugins: [],
} satisfies Config
