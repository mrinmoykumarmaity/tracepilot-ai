import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: [
    path.join(__dirname, 'index.html'),
    path.join(__dirname, 'src/**/*.{ts,tsx}'),
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        navy: 'var(--tp-text)',
        surface: 'var(--tp-canvas)',
        panel: 'var(--tp-panel)',
        elevated: 'var(--tp-panel-subtle)',
        line: 'var(--tp-border)',
        muted: 'var(--tp-text-muted)',
        cobalt: {
          DEFAULT: 'var(--tp-accent)',
          hover: 'var(--tp-accent-hover)',
          soft: 'var(--tp-accent-soft)',
        },
        indigo: {
          accent: 'var(--tp-indigo)',
        },
        teal: {
          DEFAULT: '#0F766E',
          soft: '#F0FDFA',
        },
        amber: {
          DEFAULT: '#B45309',
          soft: '#FFFBEB',
        },
      },
      boxShadow: {
        card: 'var(--tp-shadow-card)',
        elevated: 'var(--tp-shadow-elevated)',
      },
    },
  },
  plugins: [],
};
