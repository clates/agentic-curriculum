#!/usr/bin/env node
/**
 * Fails on decoration docs/reference/design-rules.md keeps out. Scans what lint-copy.mjs scans plus
 * the admin screens, line by line. Opt out with `design-rules: allow <reason>` on the line or above.
 */
import { readFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { targetFiles, walk } from './lint-copy.mjs';

const root = resolve(fileURLToPath(import.meta.url), '..', '..');

/** Each rule: what it catches, and the rule number in design-rules.md. */
const RULES = [
  {
    re: /\banimate-(pulse|ping|bounce)\b/,
    why: 'pulsing or bouncing decoration (rule 3: motion only for work in progress)',
  },
  {
    re: /\b(bg-(gradient|linear|radial|conic)-|from-[a-z]+-\d|via-[a-z]+-\d)/,
    why: 'gradient (rule 4: flat colour)',
  },
  { re: /\b(backdrop-blur|blur-(sm|md|lg|xl|2xl|3xl))\b/, why: 'blur (rule 4)' },
  {
    re: /\b(bg|text|border|ring|from|to|fill|stroke)-(indigo|violet|purple|fuchsia)-\d/,
    why: 'purple accent (rule 4: the palette is slate, cream, ochre, river blue, danger, success)',
  },
  {
    re: /\bhover:(-?translate-|scale-|shadow-(lg|xl|2xl))/,
    why: 'hover lift (rule 4: hover changes colour, not position)',
  },
  {
    re: /\bshadow-(lg|xl|2xl|inner)\b/,
    why: 'heavy shadow (rule 5: separate with space and rules)',
  },
  {
    re: /\b(uppercase|tracking-(wide|wider|widest|\[0\.[2-9]))/,
    why: 'uppercase or letter-spaced eyebrow (rule 1)',
  },
  {
    re: /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}]/u,
    why: 'emoji or pictograph in the interface (rule 6)',
  },
];

const EXTRA = ['components/admin', 'app/admin'];

function files() {
  const admin = EXTRA.flatMap((t) => walk(join(root, t)).filter((f) => /\.tsx?$/.test(f)));
  return [...new Set([...targetFiles(), ...admin])];
}

function main() {
  const problems = [];
  const list = files();
  for (const file of list) {
    const lines = readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, i) => {
      if (/design-rules: allow/.test(line) || /design-rules: allow/.test(lines[i - 1] ?? ''))
        return;
      for (const { why } of RULES.filter((r) => r.re.test(line)))
        problems.push(`${relative(root, file)}:${i + 1}: ${why}\n    ${line.trim()}`);
    });
  }
  if (problems.length) {
    console.error(`Design-rule problems found:\n${problems.join('\n')}`);
    console.error('See docs/reference/design-rules.md.');
    process.exit(1);
  }
  console.log(`lint-ui: ${list.length} files clean (${RULES.length} rules)`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) main();
