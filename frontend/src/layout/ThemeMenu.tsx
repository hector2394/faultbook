import { Check, Monitor, Moon, Sun } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { useState } from 'react'
import { Button } from '@/components/ui/button'

const options = [
  { id: 'system', label: 'System', icon: Monitor },
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
]

export function ThemeMenu() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme ?? 'system')
  const Icon = theme === 'dark' ? Moon : theme === 'light' ? Sun : Monitor
  function select(mode: string) {
    document.documentElement.dataset.theme = mode
    setTheme(mode)
  }
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Theme, ${theme}`} title="Theme">
          <Icon className="size-[18px]" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          className="z-50 min-w-36 rounded-lg border bg-background p-1 shadow-md"
        >
          <DropdownMenu.RadioGroup value={theme} onValueChange={select}>
            {options.map(({ id, label, icon: Symbol }) => (
              <DropdownMenu.RadioItem
                key={id}
                value={id}
                className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[13px] data-[highlighted]:bg-hover"
              >
                <Symbol className="size-4" />
                {label}
                <DropdownMenu.ItemIndicator className="ml-auto">
                  <Check className="size-4" />
                </DropdownMenu.ItemIndicator>
              </DropdownMenu.RadioItem>
            ))}
          </DropdownMenu.RadioGroup>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
