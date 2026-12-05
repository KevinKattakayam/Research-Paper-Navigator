import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';

type Props = { answer: string; citationIds: string[]; inspect: (id: string) => void };

export default function ResearchAnswer({ answer, citationIds, inspect }: Props) {
  const markdown = answer.replace(/\[([1-6])\](?!\()/g, (marker, index) =>
    citationIds[Number(index) - 1] ? `${marker}(#research-source-${index})` : marker);
  return <div className="answer-markdown">
    <Markdown skipHtml remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[[rehypeKatex, { output: 'mathml', trust: false, maxExpand: 100, maxSize: 20 }]]}
      components={{
        img: () => null,
        a: ({ href, children }) => {
          const index = Number(href?.match(/^#research-source-([1-6])$/)?.[1]);
          const id = citationIds[index - 1];
          return id ? <button className="claim-citation" type="button" aria-label={`Inspect evidence ${index}`}
            onClick={() => inspect(id)}>[{index}]</button> : <span>{children}</span>;
        },
        table: ({ children }) => <div className="answer-table"><table>{children}</table></div>,
      }}>{markdown}</Markdown>
  </div>;
}
