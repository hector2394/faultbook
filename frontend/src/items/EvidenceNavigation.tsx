import { hasConflict, selectedVersion, type Evidence, type Item } from '@/ingest/display'
import { batchLink, itemLink } from '@/layout/navigation'

function versionLinks(item: Item, evidence: Evidence, disputed: boolean) {
  const { id } = item.trace
  if (disputed) {
    return [{ href: itemLink(id), label: evidence.batch ? 'Compare answers' : 'Compare mappings' }]
  }
  if (item.batchHistory) {
    return item.batchHistory.versions
      .filter(({ batch }) => batch !== evidence.batch)
      .map(({ batch }) => ({ href: batchLink(id, batch), label: 'View ' + batch }))
  }
  const version = evidence.projection?.version
  const links = (item.revisions ?? [])
    .filter((entry) => entry.version !== version)
    .map((entry) => ({
      href: itemLink(id, undefined, entry.version),
      label: 'View version ' + entry.version,
    }))
  if (version !== item.projection?.version)
    links.unshift({ href: itemLink(id), label: 'View latest mapping' })
  return links
}

function decisionStatus(item: Item, evidence: Evidence) {
  const chosen = selectedVersion(item)
  if (!chosen) return 'unresolved'
  return chosen === evidence ? 'selected' : 'other version'
}

export function EvidenceNavigation({ item, evidence }: { item: Item; evidence: Evidence }) {
  if (!item.revisions && !evidence.batch) return null
  const disputed = hasConflict(item)
  const status = disputed && decisionStatus(item, evidence)
  return (
    <nav
      aria-label="Evidence versions"
      className="flex flex-wrap items-center gap-3 border-b bg-muted px-5 py-2 text-[13px] lg:px-7"
    >
      <span className="font-medium">
        {evidence.batch ? 'OTLP · ' + evidence.batch : 'Mapping v' + evidence.projection?.version}
        {status && ' · ' + status}
      </span>
      {versionLinks(item, evidence, disputed).map(({ href, label }) => (
        <a key={href} className="font-medium text-link underline" href={href}>
          {label}
        </a>
      ))}
    </nav>
  )
}
