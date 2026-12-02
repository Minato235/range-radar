import { BookOpen, ChevronDown, CircleHelp, Info, Radar } from "lucide-react"
import { createContext, useContext, useId, type ReactNode } from "react"
import { Badge } from "./ui/badge"
import { Button } from "./ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible"
import { Input } from "./ui/input"
import { Label } from "./ui/label"
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover"
import { Skeleton } from "./ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip"
import { downloaded, routeTo, type Docs, type Field, type Rules, type Source, type Status } from "@/lib/radar"

export const DocsContext = createContext<Docs>({})

export function Help({ topic }: { topic: string }) {
  const docs = useContext(DocsContext)
  const [document, slug] = topic.split("/")
  const section = docs[document]?.sections[slug]
  if (!section) return null
  return (
    <Popover>
      <Tooltip>
        <TooltipTrigger asChild>
          <PopoverTrigger asChild>
            <button className="help-icon" type="button" aria-label={section.title + " definition"}><CircleHelp size={13} /></button>
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipContent>{section.title}</TooltipContent>
      </Tooltip>
      <PopoverContent className="help-content" align="start">
        <strong>{section.title}</strong>
        <p>{section.definition}</p>
        <a href={routeTo("learn", document, slug)}><BookOpen size={14} /> Read in Learn</a>
      </PopoverContent>
    </Popover>
  )
}

export function StatusBadge({ status }: { status: Status }) {
  return <Badge variant="outline" className={"status status-" + status.toLowerCase()}><span />{status}</Badge>
}

export function SourceStrip({ source }: { source: Source }) {
  return <div className="source-strip" aria-label="Market data source">
    <span className="source-provider"><span className="live-dot" />{source.provider}</span>
    <span>Latest session <b>{source.latest_session ?? "—"}</b></span>
    <span>Last download <b>{downloaded(source.downloaded_at, source.timezone)}</b></span>
    <span>{source.source}</span>
    <span className={source.freshness === "Current" ? "positive" : "conditional"}>{source.freshness}</span>
    <Help topic="glossary/data-source" />
  </div>
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><Radar size={24} aria-hidden="true" /><strong>{title}</strong>{children && <div>{children}</div>}</div>
}

export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return <div className={"notice" + (error ? " notice-error" : "")} role={error ? "alert" : undefined}><Info size={16} aria-hidden="true" /><div>{children}</div></div>
}

export function Fold({ title, children, initiallyOpen = false }: { title: string; children: ReactNode; initiallyOpen?: boolean }) {
  return <Collapsible defaultOpen={initiallyOpen} className="fold">
    <CollapsibleTrigger asChild><Button variant="ghost" type="button" className="fold-trigger"><span>{title}</span><ChevronDown size={15} /></Button></CollapsibleTrigger>
    <CollapsibleContent className="fold-content">{children}</CollapsibleContent>
  </Collapsible>
}

export function SettingsFields({ fields, values, onChange }: { fields: Field[]; values: Rules; onChange: (key: string, value: number) => void }) {
  return <div className="settings-fields">{fields.map(field => <Setting key={field.key} field={field} value={values[field.key]} onChange={onChange} />)}</div>
}

function Setting({ field, value, onChange }: { field: Field; value: number; onChange: (key: string, value: number) => void }) {
  const id = useId()
  return <div className="setting">
    <div><Label htmlFor={id}>{field.label}</Label><Help topic={field.topic} /></div>
    <Input id={id} type="number" step={field.step === 1 ? 1 : "any"} min={field.min}
      max={field.max ?? undefined} required value={Number.isNaN(value) ? "" : value}
      onChange={event => onChange(field.key, event.currentTarget.valueAsNumber)} />
  </div>
}

export function Loading({ label }: { label: string }) {
  return <div className="loading-stack" role="status" aria-label={label}>
    <Skeleton className="h-4 w-1/4 motion-reduce:animate-none" />
    <Skeleton className="h-7 w-1/2 motion-reduce:animate-none" />
    <Skeleton className="h-28 motion-reduce:animate-none" />
  </div>
}
