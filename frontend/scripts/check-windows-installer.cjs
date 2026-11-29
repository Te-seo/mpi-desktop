const {execFileSync} = require('node:child_process')
const {dirname, join, resolve} = require('node:path')
const {readFileSync} = require('node:fs')
module.exports = async (result) => {
  const windows = [...result.platformToTargets.keys()].some(p => p.name === 'windows')
  if (!windows) return []
  const exe = result.artifactPaths.filter(path => path.toLowerCase().endsWith('.exe'))
  if (exe.length !== 1) throw new Error('Expected exactly one inspectable Windows NSIS installer')
  const repo = resolve(__dirname, '../..')
  execFileSync(process.execPath, [resolve(repo, 'scripts/check-windows-no-apk.mjs'), '--installer', exe[0]],
    {cwd: repo, stdio: 'inherit'})
  const {version} = require('../package.json')
  if (!/^\d{4}\.\d{1,2}\.\d{1,2}(?:-\d+)?$/.test(version)) throw new Error('Invalid Windows release version')
  const receipt = JSON.parse(readFileSync(join(repo, 'dist', 'engine-runtime-receipt.json'), 'utf8'))
  const archive = join(dirname(exe[0]), `mpi-desktop-source-${version}.zip`)
  execFileSync('git', ['archive', '--format=zip', '--output', archive, receipt.source_commit], {cwd: repo})
  return [archive]
}
