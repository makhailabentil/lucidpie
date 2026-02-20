import React, { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';

const PLACEHOLDER = 'Start typing or upload documents to generate notes with AI...';

export default function Preview() {
  const [content, setContent] = useState('');

  useEffect(() => {
    const handler = (e) => {
      const c = e.detail?.content;
      setContent(typeof c === 'string' ? c : '');
    };
    window.addEventListener('preview-update', handler);
    return () => window.removeEventListener('preview-update', handler);
  }, []);

  if (!content || !content.trim()) {
    return <p className="placeholder-text">{PLACEHOLDER}</p>;
  }

  const cleaned = content.replace(/^##\s+FILE:\s+.+$/gm, '');

  return (
    <div className="markdown-preview">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { strict: false }]]}
      >
        {cleaned}
      </ReactMarkdown>
    </div>
  );
}
