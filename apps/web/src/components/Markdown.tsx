import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function Markdown({ text }: { text: string }) {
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
            <a href={href} target="_blank" rel="noreferrer" className="text-indigo underline underline-offset-2">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
