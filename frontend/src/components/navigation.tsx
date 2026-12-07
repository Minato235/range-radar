import { ArrowUpRight, Moon, Radar, Search, Sun } from "lucide-react"
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { Button } from "./ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "./ui/dropdown-menu"
import { Input } from "./ui/input"
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover"
import { routeTo, themeChoices, type Member, type Theme } from "@/lib/radar"

const pages = [
  ["overview", "Overview"], ["scanner", "Market Scanner"], ["stock", "Stock Analysis"],
  ["watchlist", "Watchlist"], ["simulator", "Trade Simulator"], ["learn", "Learn"], ["research", "Research"],
] as const

export function Navigation({ page, members, theme, setTheme, dark, symbol }: {
  page: string; members: Member[]; theme: Theme; setTheme: (theme: Theme) => void; dark: boolean; symbol: string
}) {
  const navigation = useRef<HTMLElement>(null)
  useEffect(() => {
    const nav = navigation.current
    const selected = nav?.querySelector('[aria-current="page"]')
    if (!nav || !selected) return
    const viewport = nav.getBoundingClientRect()
    const link = selected.getBoundingClientRect()
    if (link.left < viewport.left) nav.scrollLeft += link.left - viewport.left
    if (link.right > viewport.right) nav.scrollLeft += link.right - viewport.right
  }, [page])
  return <header className="app-header">
    <div className="header-top">
      <a className="brand" href={routeTo("scanner")} aria-label="Range Radar scanner"><span><Radar size={24} color="#10b981" strokeWidth={1.7} aria-hidden="true" /></span>Range Radar</a>
      <div className="header-actions">
        <GlobalSearch members={members} />
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="outline" size="icon" aria-label="Color theme">{dark ? <Moon size={16} /> : <Sun size={16} />}</Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuRadioGroup value={theme} onValueChange={value => setTheme(value as Theme)}>
              {themeChoices.map(choice => <DropdownMenuRadioItem key={choice} value={choice}>{choice}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
    <nav ref={navigation} className="app-nav" aria-label="Main navigation">
      {pages.map(([id, label]) => <a key={id} href={id === "stock" && symbol ? routeTo(id, symbol) : routeTo(id)}
        aria-current={page === id ? "page" : undefined}>{label}</a>)}
    </nav>
  </header>
}

function GlobalSearch({ members }: { members: Member[] }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState("")
  const [active, setActive] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const id = useId()
  const matches = useMemo(() => {
    const query = text.trim().toUpperCase()
    const rows = members.filter(row => row.symbol.includes(query) || row.name.toUpperCase().includes(query))
    if (query) rows.sort((a, b) => Number(b.symbol.startsWith(query)) - Number(a.symbol.startsWith(query)))
    return rows.slice(0, 9)
  }, [members, text])

  useEffect(() => {
    function shortcut(event: globalThis.KeyboardEvent) {
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault()
        setOpen(value => !value)
      }
    }
    window.addEventListener("keydown", shortcut)
    return () => window.removeEventListener("keydown", shortcut)
  }, [])

  function choose(symbol: string) {
    setOpen(false)
    setText("")
    setActive(0)
    window.location.hash = routeTo("stock", symbol)
  }

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault()
      setActive(value => Math.max(0, Math.min(matches.length - 1, value + (event.key === "ArrowDown" ? 1 : -1))))
    }
    if (event.key === "Enter" && matches[active]) {
      event.preventDefault()
      choose(matches[active].symbol)
    }
  }

  return <Popover open={open} onOpenChange={setOpen}>
    <PopoverTrigger asChild><Button variant="outline" className="search-trigger" aria-label="Search stocks">
      <Search size={16} /><span>Search stocks</span><kbd>{navigator.platform.includes("Mac") ? "⌘" : "Ctrl "}K</kbd>
    </Button></PopoverTrigger>
    <PopoverContent className="search-popover" align="end" onOpenAutoFocus={event => { event.preventDefault(); input.current?.focus() }}>
      <Input ref={input} value={text} role="combobox" aria-expanded="true" aria-controls={id} aria-label="Symbol or company name"
        aria-activedescendant={matches[active] ? id + "-" + active : undefined} placeholder="Symbol or company name"
        onChange={event => {setText(event.target.value); setActive(0)}} onKeyDown={onKey} />
      <div role="listbox" id={id} aria-label="Matching stocks">
        {matches.map((row, index) => <button key={row.symbol} id={id + "-" + index} type="button" role="option"
          aria-selected={index === active} onMouseEnter={() => setActive(index)} onClick={() => choose(row.symbol)}>
          <b>{row.symbol}</b><span>{row.name}</span><ArrowUpRight size={14} />
        </button>)}
      </div>
      {!matches.length && <p className="muted">{members.length ? "No matches in the local universe." : "Run a market scan to load the local universe."}</p>}
    </PopoverContent>
  </Popover>
}
