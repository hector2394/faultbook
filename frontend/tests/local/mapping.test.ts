import { describe, expect, it } from 'vitest'
import { previewPointers, readMapping } from '@/local/mapping'

describe('local JSONL mapping', () => {
  it('finds ordered JSON Pointers without surfacing template values', () => {
    expect(previewPointers('{"a/b~c":[{"text":"fictional"}],"literal.dot":false}')).toEqual([
      '/a~1b~0c',
      '/a~1b~0c/0',
      '/a~1b~0c/0/text',
      '/literal.dot',
    ])
    expect(previewPointers('["not an execution object"]')).toEqual([])
  })

  it('requires explicit response confirmation and preserves the separate reference mapping', () => {
    const form = new FormData()
    form.set('template', '{"prompt":"p","actual":"a","reference":"r"}')
    form.set('input', '/prompt')
    form.set('response', '/actual')
    form.set('reference', '/reference')
    expect(readMapping(form)).toBeUndefined()
    form.set('confirmed', 'on')
    expect(readMapping(form)).toEqual({
      template: { prompt: 'p', actual: 'a', reference: 'r' },
      mapping: {
        input: '/prompt',
        response: '/actual',
        reference: '/reference',
        response_confirmed: true,
      },
    })
  })
})

it('submits each selected metadata path without template values in the mapping', () => {
  const form = new FormData()
  form.set('template', '{"input":"x","answer":"y","region":"north","rank":0}')
  form.set('input', '/input')
  form.set('response', '/answer')
  form.set('confirmed', 'on')
  form.append('metadata', '/region')
  form.append('metadata', '/rank')
  expect(readMapping(form)?.mapping).toMatchObject({ metadata: ['/region', '/rank'] })
})
