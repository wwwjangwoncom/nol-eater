import { readFileSync, lstatSync, realpathSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const NODE = 'universe.registry_lod_sync.v1';
const base = dirname(fileURLToPath(import.meta.url));
const decoder = new TextDecoder('utf-8', { fatal: true });
const pins = Object.freeze({
  core: Object.freeze({
    name: 'registry_lod_sync.mjs',
    path: '../universe/preview/registry_lod_sync.mjs',
    sha256: '7ce1a0438c84ae814dbce122e3f63cee47f6975301bc720eec50eb31e78f5a09',
  }),
  dependency: Object.freeze({
    name: 'sha256_preview.mjs',
    path: '../universe/preview/sha256_preview.mjs',
    sha256: 'd08bcc684acd73778409f19a66efe83e210d9aa5fa5781791b08a8613d181678',
  }),
});

function integrity(message) {
  const error = new Error(message);
  error.code = 'INTEGRITY';
  return error;
}

function verifiedSource(pin) {
  try {
    const path = resolve(base, pin.path);
    const stat = lstatSync(path);
    if (!stat.isFile() || stat.isSymbolicLink() || realpathSync(path) !== path)
      throw integrity(`${pin.name}: invalid path`);
    if (stat.size >= 65536) throw integrity(`${pin.name}: too large`);
    const bytes = readFileSync(path);
    if (bytes.length >= 65536) throw integrity(`${pin.name}: too large`);
    const digest = createHash('sha256').update(bytes).digest('hex');
    if (digest !== pin.sha256) throw integrity(`${pin.name}: hash mismatch`);
    return decoder.decode(bytes);
  } catch (error) {
    if (error.code === 'INTEGRITY') throw error;
    throw integrity(`${pin.name}: verification failed`);
  }
}

const dependency = verifiedSource(pins.dependency);
const core = verifiedSource(pins.core);
const literal = "'./sha256_preview.mjs'";
if (core.split(literal).length !== 2)
  throw integrity('registry_lod_sync.mjs: dependency import mismatch');

const dependencyUrl = `data:text/javascript;base64,${Buffer.from(dependency, 'utf8').toString('base64')}`;
const transformed = core.replace(literal, JSON.stringify(dependencyUrl));
const coreUrl = `data:text/javascript;base64,${Buffer.from(transformed, 'utf8').toString('base64')}`;
const loaded = await import(coreUrl);
if (loaded.NODE !== NODE || typeof loaded.run !== 'function')
  throw integrity('registry_lod_sync.mjs: exports mismatch');

export const IDS = Object.freeze({ [NODE]: NODE });

export function describe(id) {
  if (id !== NODE) throw new Error(`Unknown node ID: ${id}`);
  return {
    id,
    source: { name: pins.core.name, sha256: pins.core.sha256 },
    dependency: { name: pins.dependency.name, sha256: pins.dependency.sha256 },
    advisory_only: true,
    capabilities: { network: false, llm: false, file: false },
    extra_llm_calls: 0,
  };
}

export function run(id, input) {
  if (id !== NODE) throw new Error(`Unknown node ID: ${id}`);
  return loaded.run(id, input);
}
