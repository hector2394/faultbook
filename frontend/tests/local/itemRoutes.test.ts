import { expect, it } from 'vitest'
import { itemHref, reviewHref, readLocalRoute, versionHref } from '@/local/itemRoutes'

it('opens an exact version in its project and execution', () => {
  const link = versionHref('project', 'current-item', 'old version')
  expect(readLocalRoute(link, 'project')).toEqual({
    kind: 'version',
    id: 'current-item',
    entry: 'old version',
  })
  expect(readLocalRoute(link, 'other-project')).toEqual({ kind: 'unavailable' })
})

it('preserves ordinary item bookmarks and isolates the review route', () => {
  expect(readLocalRoute(itemHref('project', 'item-1'), 'project')).toEqual({
    kind: 'execution',
    id: 'item-1',
  })
  expect(readLocalRoute(reviewHref('project', 'item-1'), 'project')).toEqual({
    kind: 'review',
    id: 'item-1',
  })
})

it.each([
  '#/items/project/item/versions',
  '#/items/project/item/versions/',
  '#/items/project/item/versions/%XY',
  '#/items/project/item/versions/one/two',
  '#/items/project/item/versions/%2F',
  '#/items/project/item/review/extra',
])('rejects malformed or inexact version and review links without fallback: %s', (hash) => {
  expect(readLocalRoute(hash, 'project')).toEqual({ kind: 'unavailable' })
})

it('opens only the exact approved item route in read-only mode', () => {
  const localItem = itemHref('project', 'sample')
  expect(readLocalRoute(localItem, 'project', 'read-only')).toEqual({
    kind: 'execution',
    id: 'sample',
  })
  expect(readLocalRoute('#/items', 'project', 'read-only')).toEqual({ kind: 'items' })
  expect(readLocalRoute('#/report', 'project', 'read-only')).toEqual({ kind: 'report' })
  expect(readLocalRoute('#/report', 'project')).toEqual({ kind: 'unavailable' })
  for (const hash of [
    '#/import',
    reviewHref('project', 'sample'),
    versionHref('project', 'sample', 'version'),
    itemHref('other-project', 'sample'),
  ]) {
    expect(readLocalRoute(hash, 'project', 'read-only')).toEqual({ kind: 'unavailable' })
  }
})
