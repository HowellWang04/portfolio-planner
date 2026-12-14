/*
 * What the browser checks before it uploads a file. The backend checks again; this only saves
 * the student a round trip and explains the rule in plain words.
 */
import type { DocumentKind } from './api/types';

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

/** Files code reads for facts. They are never embedded or sent to the model. */
const MANIFESTS = new Set([
  'requirements.txt',
  'pyproject.toml',
  'package.json',
  'go.mod',
  'cargo.toml',
  'pom.xml',
  'build.gradle',
  'docker-compose.yml',
  'docker-compose.yaml',
  'compose.yml',
  'compose.yaml',
]);

const TEXT_EXTENSIONS = new Set(['md', 'markdown', 'txt', 'pdf']);

/** For the file picker's `accept`; the check below is what decides. */
export const UPLOAD_ACCEPT = '.md,.markdown,.txt,.pdf,.json,.toml,.mod,.xml,.gradle,.yml,.yaml';

export type UploadCheck = { ok: true; kind: DocumentKind } | { ok: false; message: string };

export function classifyUpload(file: { name: string; size: number }): UploadCheck {
  const name = file.name.split(/[\\/]/).pop() ?? file.name;
  const lower = name.toLowerCase();

  if (file.size === 0) return { ok: false, message: `${name} is empty.` };
  if (file.size > MAX_UPLOAD_BYTES) {
    return { ok: false, message: `${name} is larger than 5 MB. Upload the text part, such as the README or report.` };
  }
  if (MANIFESTS.has(lower)) return { ok: true, kind: 'manifest' };

  const extension = lower.includes('.') ? lower.slice(lower.lastIndexOf('.') + 1) : '';
  if (!TEXT_EXTENSIONS.has(extension)) {
    return {
      ok: false,
      message: `${name} cannot be read. Upload Markdown, plain text, a text-based PDF or a dependency file such as requirements.txt.`,
    };
  }
  if (/^readme(\.|$)/.test(lower)) return { ok: true, kind: 'readme' };
  if (/report/.test(lower) || extension === 'pdf') return { ok: true, kind: 'report' };
  return { ok: true, kind: 'notes' };
}
