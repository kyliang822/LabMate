import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
// The source is plain JS-compatible TypeScript; compile with the actual TypeScript compiler.
import ts from '../../web/node_modules/typescript/lib/typescript.js'
const source = await readFile(new URL('../../web/src/apiSession.ts', import.meta.url), 'utf8')
const js = ts.transpile(source, {target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022})
const { invalidatesSession } = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
assert.equal(invalidatesSession(401, '/devices', 'old', 'old'), true)
assert.equal(invalidatesSession(401, '/devices', 'old', 'new'), false)
assert.equal(invalidatesSession(401, '/auth/login', 'old', 'old'), false)
assert.equal(invalidatesSession(403, '/devices', 'old', 'old'), false)
assert.equal(invalidatesSession(401, '/devices', '', ''), false)
console.log('Session invalidation policy: PASS (5 cases)')
