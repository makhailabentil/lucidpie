import React from 'react';
import { createRoot } from 'react-dom/client';
import Preview from './Preview';
import 'katex/dist/katex.min.css';

const rootEl = document.getElementById('editor');
if (rootEl) {
  const root = createRoot(rootEl);
  root.render(<Preview />);
  window.__reactPreviewMounted = true;
}
