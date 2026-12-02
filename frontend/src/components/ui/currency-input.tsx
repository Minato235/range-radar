// Adapted from Origin UI comp-11 (MIT), see frontend/licenses.
import { useId } from "react"
import { Input } from "./input"
import { Label } from "./label"

export function CurrencyInput({ label, value, onChange, symbol = "$" }: {
  label: string; value: string; onChange: (value: string) => void; symbol?: string
}) {
  const id = useId()
  return (
    <div className="currency-field">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Input id={id} className="peer pl-7" type="number" inputMode="decimal" step="any"
          min="0" placeholder="0.00" value={value} onChange={event => onChange(event.target.value)} />
        <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 start-0 flex items-center ps-3 text-sm text-muted-foreground">{symbol}</span>
      </div>
    </div>
  )
}
