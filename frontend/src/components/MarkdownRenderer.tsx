import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export function MarkdownRenderer({ content }: { content: string }) {
  return (
    <div className="prose prose-sm max-w-none break-words leading-relaxed text-zinc-800 dark:prose-invert dark:text-zinc-100">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children, ...props }) {
            const isBlock = Boolean(className?.includes('language-')) || String(children).includes('\n');
            if (isBlock) {
              return (
                <pre className="my-2 overflow-x-auto rounded-lg border border-zinc-200 bg-zinc-100 p-3 text-xs text-zinc-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200">
                  <code className={className} {...props}>
                    {children}
                  </code>
                </pre>
              );
            }
            return (
              <code
                className="rounded bg-zinc-200/80 px-1.5 py-0.5 text-xs text-indigo-700 dark:bg-slate-800 dark:text-sky-300"
                {...props}
              >
                {children}
              </code>
            );
          },
          a({ href, children }) {
            const safeHref = href && /^https?:\/\//i.test(href) ? href : undefined;
            return (
              <a
                href={safeHref}
                target="_blank"
                rel="noopener noreferrer"
                className="text-indigo-600 underline hover:text-indigo-500 dark:text-sky-400 dark:hover:text-sky-300"
              >
                {children}
              </a>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
