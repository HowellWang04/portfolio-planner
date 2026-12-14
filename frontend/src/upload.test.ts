import { describe, expect, it } from 'vitest';
import { classifyUpload, MAX_UPLOAD_BYTES } from './upload';

const file = (name: string, size = 100) => ({ name, size });

describe('classifyUpload', () => {
  it.each([
    ['README.md', 'readme'],
    ['readme.txt', 'readme'],
    ['final-report.pdf', 'report'],
    ['slides.pdf', 'report'],
    ['test-report.md', 'report'],
    ['design-notes.md', 'notes'],
    ['requirements.txt', 'manifest'],
    ['package.json', 'manifest'],
    ['go.mod', 'manifest'],
    ['docker-compose.yml', 'manifest'],
  ])('reads %s as %s', (name, kind) => {
    expect(classifyUpload(file(name))).toEqual({ ok: true, kind });
  });

  it.each(['diagram.png', 'analysis.ipynb', 'main.py', 'secrets.yaml', 'Makefile'])('refuses %s', name => {
    const result = classifyUpload(file(name));
    expect(result.ok).toBe(false);
  });

  it('refuses an empty file', () => {
    expect(classifyUpload(file('README.md', 0))).toEqual({ ok: false, message: 'README.md is empty.' });
  });

  it('refuses a file over the size limit and accepts one at it', () => {
    expect(classifyUpload(file('report.pdf', MAX_UPLOAD_BYTES + 1)).ok).toBe(false);
    expect(classifyUpload(file('report.pdf', MAX_UPLOAD_BYTES)).ok).toBe(true);
  });

  it('uses only the base name of a path', () => {
    expect(classifyUpload(file('docs/README.md'))).toEqual({ ok: true, kind: 'readme' });
  });
});
