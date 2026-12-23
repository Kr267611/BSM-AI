import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Kept while its text stays the same: a new answer redraws many times a second, the ones above it need not. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="prose-bsm">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table: ({ children }) => (
            <div className="scroll-thin overflow-x-auto">
              <table>{children}</table>
            </div>
          ),
          td: ({ children }) => {
            const text = typeof children === "string" ? children : Array.isArray(children) ? children.join("") : "";
            return <td className={/^[\s₹\d,.%+-]+$/.test(text) && /\d/.test(text) ? "num" : undefined}>{children}</td>;
          },
          a: ({ children, href }) => (
            <a href={href} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});
