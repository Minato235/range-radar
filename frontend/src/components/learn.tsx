import { BookOpen } from "lucide-react"
import { useEffect } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { routeTo, type Docs } from "@/lib/radar"
import { Loading } from "./shared"

const slug = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

export default function Learn({ docs, documentId, sectionId }: { docs: Docs; documentId?: string; sectionId?: string }) {
  const selected = documentId && documentId in docs ? documentId : Object.keys(docs)[0]
  const document = docs[selected]

  useEffect(() => {
    if (document && sectionId) window.document.getElementById("doc-" + sectionId)?.scrollIntoView({ block: "start" })
  }, [document, sectionId])

  if (!document) return <Loading label="Loading Knowledge Base" />
  return <section>
    <div className="page-heading"><div><h1>Learn</h1><p>Trading rules, methodology, and Range Radar documentation.</p></div></div>
    <div className="learn-layout">
      <aside aria-label="Knowledge Base documents">
        <div className="section-title"><BookOpen size={17} /><h2>Knowledge Base</h2></div>
        {Object.entries(docs).map(([key, entry]) =>
          <a key={key} href={routeTo("learn", key)} aria-current={key === selected ? "page" : undefined}>{entry.title}</a>)}
        <details><summary>On this page</summary>{Object.entries(document.sections).map(([key, entry]) => <a key={key} href={routeTo("learn", selected, key)}>{entry.title}</a>)}</details>
      </aside>
      <article className="markdown">
        <h2>{document.title}</h2>
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
          h2: ({ children }) => <h3 id={"doc-" + slug(String(children))}>{children}</h3>,
          a: ({ href = "", children }) => {
            if (href.startsWith("?learn=")) {
              const query = new URLSearchParams(href)
              return <a href={routeTo("learn", query.get("learn") || selected, query.get("section") || "")}>{children}</a>
            }
            if (href.startsWith("#")) return <a href={routeTo("learn", selected, decodeURIComponent(href.slice(1)))}>{children}</a>
            const external = href.startsWith("http://") || href.startsWith("https://")
            return <a href={href} target={external ? "_blank" : undefined} rel={external ? "noreferrer" : undefined}>{children}</a>
          },
          table: ({ children }) => <div className="markdown-table"><table>{children}</table></div>,
        }}>{document.markdown}</ReactMarkdown>
      </article>
    </div>
  </section>
}
