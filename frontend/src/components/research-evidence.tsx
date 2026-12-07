import { ArrowUpRight } from "lucide-react"
import { useState } from "react"
import { artifactPath, artifactUrl, useLab, type Artifact, type Phase } from "@/lib/research-lab"
import { Fold, Loading, Notice } from "./shared"
import { Card } from "./ui/card"
import { Heading, Markdown, Picker, preferredMetrics, StatusBadge, TableExplorer } from "./research-lab-shared"

export function PhaseEvidence({ phase, showConfigurations = false, compact = false }: {
  phase: Phase; showConfigurations?: boolean; compact?: boolean
}) {
  const [view, setView] = useState("protocol")
  const notes = useLab<{ markdown: string; protocols: { title: string; markdown: string }[] }>(`/phase/${phase.id}`)
  const reports = phase.files.filter(item => item.type === "md")
  const tables = phase.files.filter(item => item.type === "csv")
  const views: [string, string][] = [["protocol", "Documented findings"], ...reports.map(item => [item.id, item.label] as [string, string])]
  const markdown = useLab<{ markdown: string }>(view === "protocol" ? null : `/report/${artifactPath(view)}`)
  const selected = view === "protocol" ? notes : markdown
  const [dataset, setDataset] = useState(showConfigurations ? phase.configurations ?? "" : "")
  const table = tables.find(item => item.id === dataset)
  return <div className="lab-stack">
    <Card className="research-panel">
      {!compact && <div className="lab-split"><Heading title={phase.title} detail={`Phase ${phase.id} · ${phase.date}`} /><StatusBadge status={phase.status} /></div>}
      {phase.summary_only && <Notice><strong>Summary-only evidence.</strong> Tracked aggregate results are available. Complete source artifacts and input verification are unavailable in this bundle.</Notice>}
      {!compact && <dl className="lab-phase-summary"><div><dt>Research question</dt><dd>{phase.question}</dd></div><div><dt>Recorded conclusion</dt><dd>{phase.conclusion}</dd></div></dl>}
      {reports.length > 0 && <Picker label="Research report" options={views} value={view} change={setView} />}
      {selected.pending && <Loading label="Loading the saved report" />}
      {selected.error && <Notice error>{selected.error}</Notice>}
      {selected.data?.markdown && <Markdown source={selected.data.markdown} />}
      {notes.data?.protocols.map(protocol => <Fold key={protocol.title} title={protocol.title}><Markdown source={protocol.markdown} /></Fold>)}
    </Card>
    {tables.length > 0 && <Card className="research-panel">
      <Heading title="Saved comparisons and data tables" detail="Filters preserve the original records and their sample definitions." />
      <Picker label="Research table" options={[["", "Select a table"], ...tables.map(item => [item.id, item.label] as [string, string])]} value={dataset} change={setDataset} />
      {table && <TableExplorer key={table.id} id={table.id} title={table.label} preferred={table.id === phase.configurations ? preferredMetrics : undefined} />}
    </Card>}
    {phase.files.length > 0 && <Card className="research-panel">
      <Heading title="Source artifacts" />
      <ul className="lab-artifacts">{phase.files.map(file => <ArtifactLink key={file.id} file={file} />)}</ul>
    </Card>}
  </div>
}

function ArtifactLink({ file }: { file: Artifact }) {
  const visual = file.type === "html"
  return <li><a href={artifactUrl(file.id)} className="text-link" target={visual ? "_blank" : undefined} rel={visual ? "noreferrer" : undefined}>
    {file.label} <ArrowUpRight size={12} className="lab-inline" aria-hidden />
  </a><span>{file.type.toUpperCase()} · {file.bytes < 1048576 ? Math.max(1, Math.round(file.bytes / 1024)) + " KB" : (file.bytes / 1048576).toFixed(1) + " MB"}</span></li>
}
