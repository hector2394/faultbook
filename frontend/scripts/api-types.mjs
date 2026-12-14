import { execFileSync } from 'node:child_process'
import { readFile, writeFile } from 'node:fs/promises'
import process from 'node:process'
import { URL } from 'node:url'
import openapiTS, { astToString } from 'openapi-typescript'

const script = `
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from faultbook.api.app import create_app
from faultbook.ingest.project import Project

with TemporaryDirectory(prefix="faultbook-schema-") as home:
    project = Project("schema", home=Path(home).resolve())
    print(json.dumps(create_app(project, origin="http://127.0.0.1:4174", access_token="synthetic-schema").openapi()))
`
const schema = execFileSync('uv', ['run', '--offline', '--locked', 'python', '-c', script], {
  cwd: new URL('../../', import.meta.url),
  encoding: 'utf8',
  timeout: 30_000,
})
const types = astToString(await openapiTS(JSON.parse(schema), { alphabetize: true }))
const output = new URL('../src/local/openapi.d.ts', import.meta.url)
const generated = '// Generated from the local Faultbook OpenAPI schema. Do not edit.\n\n' + types
if (process.argv.includes('--check')) {
  if ((await readFile(output, 'utf8')) !== generated) {
    throw new Error('OpenAPI types are stale. Run npm run api:types.')
  }
} else {
  await writeFile(output, generated)
}
