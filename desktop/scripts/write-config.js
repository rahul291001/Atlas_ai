// Records where the ATLAS project (backend, data) lives, for the packaged app.
const fs = require('node:fs')
const path = require('node:path')

const projectRoot = path.resolve(__dirname, '..', '..')
const out = path.join(__dirname, '..', 'build-resources')
fs.mkdirSync(out, { recursive: true })
fs.writeFileSync(path.join(out, 'atlas-config.json'), JSON.stringify({ projectRoot }, null, 2))
console.log('ATLAS project root:', projectRoot)
