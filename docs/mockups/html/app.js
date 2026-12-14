/* Portfolio Planner: static clickable mock-up.
   Every name, project, posting and comment below is fictional. Nothing leaves the browser:
   there are no network, model or backend calls. Changes are kept in localStorage when
   the browser allows it, and "Reset the example" clears them. */
(() => {
  'use strict';

  const STORE_KEY = 'portfolio-planner-mockup-v1';
  const SCHEMA = 1;
  const ROUTES = ['projects', 'evidence', 'plan', 'review'];
  const TITLES = { projects: 'Project library', evidence: 'Role and evidence', plan: 'Portfolio plan', review: 'Review and revisions' };
  const STUDENT = 'Riley';

  /* ---------------- Fictional data ---------------- */

  const PROJECTS = [
    {
      id: 'p1', name: 'Course Planner API', kind: 'Course project, team of 3', origin: 'Uploaded files',
      readme: { purpose: true, role: true, tech: true, results: true, run: true },
      files: [
        { name: 'README.md', status: 'used' },
        { name: 'docs/design.md', status: 'used' },
        { name: 'docs/test-report.md', status: 'used' },
        { name: 'requirements.txt', status: 'manifest' },
        { name: 'config/secrets.yaml', status: 'excluded', reason: 'Looks like a secrets file' }
      ],
      facts: ['fastapi 0.115', 'sqlalchemy 2.0', 'pymysql 1.1', 'pytest 8.3'],
      commits: null, team: true,
      contributions: [
        { id: 'c1', text: 'Enrollment and waitlist endpoints', mark: 'mine' },
        { id: 'c2', text: 'pytest suite for the enrollment rules', mark: 'mine' },
        { id: 'c3', text: 'Database schema for courses and sections', mark: 'shared' },
        { id: 'c4', text: 'Load test and caching experiment', mark: 'unsure' }
      ]
    },
    {
      id: 'p2', name: 'Raft Key-Value Store', kind: 'Course project, pair', origin: 'Uploaded files',
      readme: { purpose: true, role: true, tech: true, results: true, run: false },
      files: [
        { name: 'README.md', status: 'used' },
        { name: 'final-report.pdf', status: 'used', note: 'text PDF, 9 pages' },
        { name: 'go.mod', status: 'manifest' },
        { name: 'raft-diagram.png', status: 'excluded', reason: 'Images are not read' }
      ],
      facts: ['Go 1.22, no third-party modules'],
      commits: null, team: true,
      contributions: [
        { id: 'c5', text: 'Leader election', mark: 'mine' },
        { id: 'c6', text: 'Log replication', mark: 'mine' },
        { id: 'c7', text: 'Snapshotting', mark: 'shared' }
      ]
    },
    {
      id: 'p3', name: 'Campus Bike Rack Map', kind: 'Personal project, solo', origin: 'Public GitHub import (extension)',
      readme: { purpose: true, role: true, tech: true, results: false, run: true },
      files: [
        { name: 'README.md', status: 'used' },
        { name: 'package.json', status: 'manifest' },
        { name: 'docker-compose.yml', status: 'manifest' },
        { name: 'node_modules/', status: 'excluded', reason: 'Vendored dependencies' },
        { name: 'src/ source files', status: 'excluded', reason: 'Source code is not indexed' }
      ],
      facts: ['react 18.3', 'typescript 5.6', 'leaflet 1.9', 'Compose services: web, api'],
      commits: { count: 64, branch: 'main' }, team: false, contributions: []
    },
    {
      id: 'p4', name: 'Dorm Energy Dashboard', kind: 'Course project, team of 4', origin: 'Uploaded files',
      readme: { purpose: true, role: false, tech: true, results: false, run: false },
      files: [
        { name: 'README.md', status: 'used' },
        { name: 'analysis.ipynb', status: 'excluded', reason: 'Notebooks are not supported yet' }
      ],
      facts: [], commits: null, team: true,
      contributions: [
        { id: 'c8', text: 'Data cleaning script', mark: 'unmarked' },
        { id: 'c9', text: 'PostgreSQL schema and queries', mark: 'unmarked' },
        { id: 'c10', text: 'Dashboard charts', mark: 'unmarked' }
      ]
    },
    {
      id: 'p5', name: 'Study Group Bot', kind: 'Personal project, solo', origin: 'Project statement, no README',
      readme: null, files: [], facts: [], commits: null, team: false, contributions: [],
      statement: {
        purpose: 'A Discord bot that schedules study sessions for a class server.',
        did: 'I wrote the whole bot in Python: a /schedule command and reminders stored in SQLite.',
        tech: 'Python, discord.py, SQLite',
        results: ''
      }
    }
  ];

  const POSTING = [
    'Northwind Freight (fictional) is hiring a Backend Software Engineering Intern for summer 2027.',
    '',
    'You will build REST APIs in Python for our shipment-tracking platform and work with relational databases and SQL. We expect you to write automated tests for the code you ship and to work in a team that uses code review.',
    '',
    'Nice to have: packaging services with Docker, distributed systems concepts such as replication and consensus, and deploying services on Kubernetes.',
    '',
    'Applicants must be authorized to work in the United States.'
  ].join('\n');

  const REQUIREMENTS = [
    { id: 'R1', text: 'Build REST APIs in Python', kind: 'Required', status: 'confirmed' },
    { id: 'R2', text: 'Work with relational databases and SQL', kind: 'Required', status: 'confirmed' },
    { id: 'R3', text: 'Write automated tests for the code you ship', kind: 'Required', status: 'confirmed' },
    { id: 'R4', text: 'Package services with Docker', kind: 'Preferred', status: 'confirmed' },
    { id: 'R5', text: 'Distributed systems concepts such as replication and consensus', kind: 'Preferred', status: 'confirmed' },
    { id: 'R6', text: 'Deploy services on Kubernetes', kind: 'Preferred', status: 'confirmed' },
    { id: 'R7', text: 'Work in a team that uses code review', kind: 'Required', status: 'confirmed' },
    { id: 'R8', text: 'Be authorized to work in the United States', kind: 'Required', status: 'na',
      hint: 'Project materials cannot show this, so it is usually marked not applicable.' }
  ];

  // Retrieved passages per requirement. "who" comes from the student's own contribution marks.
  const EVIDENCE = {
    R1: [
      { project: 'p1', file: 'README.md', loc: 'My role, lines 14–19', level: 'self', who: 'mine', score: 0.84,
        excerpt: 'My part: I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites.',
        mark: 'I designed and implemented the /enroll and /waitlist endpoints in FastAPI' },
      { project: 'p5', file: 'Project statement', loc: 'What you did', level: 'self', who: 'solo', score: 0.71,
        excerpt: 'I wrote the whole bot in Python: a /schedule command and reminders stored in SQLite.',
        mark: 'I wrote the whole bot in Python' }
    ],
    R2: [
      { project: 'p1', file: 'README.md', loc: 'My role, lines 14–19', level: 'self', who: 'mine', score: 0.79,
        excerpt: 'My part: I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites.',
        mark: 'including the SQL queries that check seat limits and prerequisites' },
      { project: 'p1', file: 'docs/design.md', loc: 'Schema, lines 5–9', level: 'self', who: 'team', score: 0.77,
        excerpt: 'The three of us designed the courses, sections and enrollments tables together in week 2, then reviewed the schema with the TA.',
        mark: 'The three of us designed the courses, sections and enrollments tables together' },
      { project: 'p4', file: 'README.md', loc: 'Data, lines 8–10', level: 'self', who: 'unmarked', score: 0.74,
        excerpt: 'Readings are stored in PostgreSQL and queried by building and by hour.',
        mark: 'Readings are stored in PostgreSQL',
        missing: 'You have not marked your part in this team project, so it can only support team wording.' }
    ],
    R3: [
      { project: 'p1', file: 'docs/test-report.md', loc: 'Coverage, lines 3–8', level: 'self', who: 'mine', score: 0.86,
        excerpt: 'I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and waitlist order. Our GitLab CI ran the whole suite on every merge request.',
        mark: 'I wrote 42 pytest tests for the enrollment rules' },
      { project: 'p2', file: 'final-report.pdf', loc: 'page 6, Results', level: 'self', who: 'team', score: 0.73,
        excerpt: 'We ran a 3-node cluster. Our final implementation passed all 18 failure-injection tests provided by the course.',
        mark: 'Our final implementation passed all 18 failure-injection tests' }
    ],
    R4: [
      { project: 'p3', file: 'README.md', loc: 'About, lines 1–6', level: 'self', who: 'solo', score: 0.82,
        excerpt: 'A solo project: a React and TypeScript map of 120 bike racks on campus. The web app and its small API both start with docker compose up.',
        mark: 'The web app and its small API both start with docker compose up' }
    ],
    R5: [
      { project: 'p2', file: 'final-report.pdf', loc: 'page 3, Implementation', level: 'self', who: 'mine', score: 0.88,
        excerpt: 'My part was leader election and log replication; my partner implemented snapshotting.',
        mark: 'My part was leader election and log replication' },
      { project: 'p2', file: 'README.md', loc: 'About, lines 1–3', level: 'self', who: 'project', score: 0.76,
        excerpt: 'A Raft-based replicated key-value store written in Go for a distributed systems course.',
        mark: 'A Raft-based replicated key-value store' }
    ],
    R6: [],
    R7: [
      { project: 'p1', file: 'README.md', loc: 'Team process, lines 31–33', level: 'self', who: 'team', score: 0.75,
        excerpt: 'Every merge request needed one approval from a teammate before it could be merged.',
        mark: 'Every merge request needed one approval from a teammate',
        missing: 'This describes the team’s process. To make a personal claim, add what you reviewed or how your code changed after review.' }
    ]
  };

  // Facts parsed by code from manifests. A clue, never proof of personal skill.
  const FACTS = {
    R1: [{ project: 'p1', text: 'requirements.txt declares fastapi 0.115' }],
    R2: [{ project: 'p1', text: 'requirements.txt declares sqlalchemy 2.0 and pymysql 1.1' }],
    R3: [{ project: 'p1', text: 'requirements.txt declares pytest 8.3' }],
    R4: [{ project: 'p3', text: 'docker-compose.yml declares 2 services: web, api' }]
  };

  const PLAN_PROJECTS = {
    p1: { angle: 'A Python REST backend with a real test suite', stack: 'fastapi, sqlalchemy, pymysql, pytest (requirements.txt)' },
    p2: { angle: 'Distributed systems fundamentals in Go', stack: '' },
    p3: { angle: 'A containerized app built and shipped alone', stack: 'react, typescript, leaflet; 2 Compose services (package.json, docker-compose.yml)' }
  };

  const HIGHLIGHTS = [
    { id: 'h1', project: 'p1', reqs: ['R1', 'R2'], level: 'self', who: 'mine', locked: true,
      text: 'Built the enrollment and waitlist endpoints of a FastAPI service, including the SQL queries that check seat limits and prerequisites.',
      file: 'README.md', loc: 'My role, lines 14–19', excerpt: EVIDENCE.R1[0].excerpt,
      mark: 'I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites' },
    { id: 'h2', project: 'p1', reqs: ['R3'], level: 'self', who: 'mine', locked: false,
      text: 'Wrote 42 pytest tests for the enrollment rules, run by the team’s CI on every merge request.',
      file: 'docs/test-report.md', loc: 'Coverage, lines 3–8', excerpt: EVIDENCE.R3[0].excerpt,
      mark: 'I wrote 42 pytest tests for the enrollment rules' },
    { id: 'h3', project: 'p1', reqs: ['R2'], level: 'self', who: 'team', locked: false,
      text: 'Designed the courses, sections and enrollments tables together with two teammates.',
      file: 'docs/design.md', loc: 'Schema, lines 5–9', excerpt: EVIDENCE.R2[1].excerpt, mark: EVIDENCE.R2[1].mark },
    { id: 'h4', project: 'p2', reqs: ['R5'], level: 'self', who: 'mine', locked: false,
      text: 'Implemented leader election and log replication for a Raft key-value store in Go.',
      file: 'final-report.pdf', loc: 'page 3, Implementation', excerpt: EVIDENCE.R5[0].excerpt, mark: EVIDENCE.R5[0].mark },
    { id: 'h5', project: 'p2', reqs: ['R3', 'R5'], level: 'self', who: 'team', locked: false,
      text: 'Team result: our 3-node cluster passed all 18 failure-injection tests provided by the course.',
      file: 'final-report.pdf', loc: 'page 6, Results', excerpt: EVIDENCE.R3[1].excerpt,
      mark: 'We ran a 3-node cluster. Our final implementation passed all 18 failure-injection tests provided by the course.' },
    { id: 'h6', project: 'p3', reqs: ['R4'], level: 'self', who: 'solo', locked: false,
      text: 'Built a React and TypeScript map of 120 campus bike racks on my own; the web app and its API start with Docker Compose.',
      file: 'README.md', loc: 'About, lines 1–6', excerpt: EVIDENCE.R4[0].excerpt,
      mark: 'A solo project: a React and TypeScript map of 120 bike racks on campus. The web app and its small API both start with docker compose up.' }
  ];

  const DROPPED = [
    { text: 'Cut API response time by 40% with a query cache.',
      why: 'The cited passage (docs/test-report.md, Load test) reports a 40% cache hit rate, not a faster response. You also marked this work “Not sure”.' },
    { text: 'Led a team of four to build the Dorm Energy Dashboard.',
      why: 'No passage says you led the team, and you have not marked your part in this project.' }
  ];

  const REVISED_H2 = 'Wrote 42 pytest tests for seat limits, prerequisites and waitlist order, run by the team’s CI on every merge request.';

  const COMMENTS = [
    { id: 'm1', target: 'h2', author: 'Morgan', when: 'Tuesday 09:05', text: 'Say what the tests checked, not only how many.' },
    { id: 'm2', target: 'h3', author: 'Morgan', when: 'Tuesday 09:07', text: 'Good that this says it was a team design. Keep that wording.' },
    { id: 'm3', target: 'plan', author: 'Morgan', when: 'Tuesday 09:10', text: 'For a backend role I would lead with the Raft project. Your call.' }
  ];

  const VERSIONS = [
    { v: 1, label: 'Generated from 7 confirmed requirements', when: 'Monday 10:12' },
    { v: 2, label: 'Your edits: locked one highlight', when: 'Monday 10:31' }
  ];

  const REVIEWERS = { Morgan: 'Morgan, TA (demo account)', Sam: 'Sam, career advisor (demo account)' };

  /* ---------------- State ---------------- */

  const clone = value => JSON.parse(JSON.stringify(value));

  function initialState() {
    return {
      schema: SCHEMA, role: 'student', project: 'p1', req: 'R1',
      projects: clone(PROJECTS), posting: POSTING, limits: { projects: 3, highlights: 3 },
      requirements: clone(REQUIREMENTS), editingReq: null,
      order: ['p1', 'p2', 'p3'], highlights: clone(HIGHLIGHTS),
      scenario: 'normal', planError: '', busy: '',
      versions: clone(VERSIONS), version: 2,
      reviewer: 'Morgan', assigned: true, reviewStatus: 'changes',
      comments: clone(COMMENTS), useComments: ['m1', 'm3'], tighter: false, proposal: null, commentDraftFor: null
    };
  }

  function loadState() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORE_KEY));
      if (saved && saved.schema === SCHEMA && Array.isArray(saved.projects) && Array.isArray(saved.highlights) &&
          Array.isArray(saved.requirements) && Array.isArray(saved.comments) && Array.isArray(saved.order)) {
        saved.busy = '';
        return saved;
      }
    } catch { /* Storage can be blocked for local files or private windows. */ }
    return initialState();
  }

  function save() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch { /* Keep working for this tab only. */ }
  }

  let state = loadState();
  let swipeNext = false;

  /* ---------------- Helpers ---------------- */

  const $ = selector => document.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const project = id => state.projects.find(p => p.id === id);
  const requirement = id => state.requirements.find(r => r.id === id);
  const highlight = id => state.highlights.find(h => h.id === id);
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  function route() {
    const name = location.hash.slice(1).split('?')[0];
    return ROUTES.includes(name) ? name : 'projects';
  }

  function toast(message) {
    const el = $('#toast');
    el.textContent = message;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 2800);
  }

  function now() {
    const d = new Date();
    return `Today ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  function addVersion(label) {
    state.version = Math.max(...state.versions.map(v => v.v)) + 1;
    state.versions.push({ v: state.version, label, when: now() });
  }

  const LEVELS = { self: ['Self-reported', 'chip-self'], observed: ['Code-observed', 'chip-observed'] };
  const WHO = {
    mine: ['Marked as your work', 'chip-mine'],
    solo: ['Solo project', 'chip-mine'],
    team: ['Shared team work', 'chip-team'],
    unsure: ['Not sure who did it', 'chip-unmarked'],
    unmarked: ['Your part not marked', 'chip-unmarked'],
    project: ['Describes the project', 'chip-unmarked']
  };
  const chip = ([text, cls]) => `<span class="chip ${cls}">${esc(text)}</span>`;
  const levelChip = level => chip(LEVELS[level]);
  const whoChip = who => chip(WHO[who]);
  const reqTags = ids => ids.map(id => `<span class="req-tag" title="${esc(requirement(id)?.text || '')}">${esc(id)}</span>`).join(' ');

  function quote(excerpt, mark) {
    const i = mark ? excerpt.indexOf(mark) : -1;
    if (i < 0) return esc(excerpt);
    return `${esc(excerpt.slice(0, i))}<mark>${esc(mark)}</mark>${esc(excerpt.slice(i + mark.length))}`;
  }

  function slip(item, withProject = true) {
    return `<figure class="slip">
      <figcaption class="src"><code>${esc(item.file)}</code>, ${esc(item.loc)}${withProject ? `, ${esc(project(item.project).name)}` : ''}</figcaption>
      <blockquote class="quote">${quote(item.excerpt, item.mark)}</blockquote>
    </figure>`;
  }

  /* The rule for a student's own edit (proposal: "Edited claims are rechecked").
     Code can check that every number still appears in the cited passage and can flag
     personal wording on a team source. It cannot confirm meaning, so any other edit is
     shown as needing the student's review, never as verified. */
  function recheckEdit(text, h) {
    const numbers = text.match(/\d+(?:[.,]\d+)?%?/g) || [];
    const missing = numbers.filter(n => !h.excerpt.includes(n));
    if (missing.length) {
      return { state: 'bad', note: `Not in the cited passage: ${missing.join(', ')}. Fix the number or cite a source that has it.` };
    }
    const personal = /\b(I|my|led|single-handedly)\b/i.test(text);
    const teamWording = /\b(team|we|our|together|with)\b/i.test(text);
    if (h.who === 'team' && personal && !teamWording) {
      return { state: 'bad', note: 'The cited passage describes team work. Keep team wording, or cite a passage about your part.' };
    }
    return { state: 'review', note: 'Edited by you. Check that the cited passage still supports the new wording.' };
  }

  function evidenceFor(r) {
    return r.custom ? [] : (EVIDENCE[r.id] || []);
  }

  function coverage(r) {
    if (r.status === 'na') return { cls: 'is-na', text: 'Not applicable' };
    const hs = state.highlights.filter(h => h.reqs.includes(r.id));
    if (hs.length) return { cls: '', text: plural(hs.length, 'highlight', 'highlights') };
    if (evidenceFor(r).length) return { cls: 'is-unused', text: 'Evidence found, not used yet' };
    return { cls: 'is-gap', text: 'Open gap' };
  }

  function trimToLimit(highlights, order, limit) {
    const ops = [];
    let result = highlights.slice();
    for (const pid of order) {
      let own = result.filter(h => h.project === pid);
      while (own.length > limit) {
        const drop = [...own].reverse().find(h => !h.locked);
        if (!drop) {
          ops.push({ type: 'blocked', project: pid });
          break;
        }
        ops.push({ type: 'drop', h: drop });
        result = result.filter(h => h.id !== drop.id);
        own = result.filter(h => h.project === pid);
      }
    }
    return { result, ops };
  }

  /* ---------------- Screen 1: project library ---------------- */

  function projectRow(p) {
    const parts = [];
    parts.push(p.readme ? `README: ${Object.values(p.readme).filter(Boolean).length} of 5 sections` : 'No README: project statement');
    if (p.team) {
      const unmarked = p.contributions.filter(c => c.mark === 'unmarked').length;
      parts.push(unmarked ? `<span class="warn">Your part is not marked yet</span>` : 'Your part is marked');
    }
    return `<button type="button" class="project-row" data-action="select-project" data-id="${p.id}" aria-current="${state.project === p.id}">
      <strong>${esc(p.name)}</strong>
      <span>${esc(p.kind)}</span>
      ${parts.map(t => `<span>${t}</span>`).join('')}
    </button>`;
  }

  function fileRow(f) {
    let status;
    if (f.status === 'used') status = `<span class="file-status used">Used as evidence${f.note ? `, ${esc(f.note)}` : ''}</span>`;
    else if (f.status === 'manifest') status = '<span class="file-status">Read by code for facts</span>';
    else if (f.status === 'indexing') status = '<span class="file-status indexing">Indexing…</span>';
    else status = `<span class="file-status">Not used: ${esc(f.reason)}</span>`;
    return `<li><code>${esc(f.name)}</code>${status}</li>`;
  }

  function contributionRow(p, c) {
    const options = [['mine', 'Mine'], ['shared', 'Shared'], ['unsure', 'Not sure']];
    return `<li>
      <span>${esc(c.text)}</span>
      <span class="seg" role="radiogroup" aria-label="Who did: ${esc(c.text)}">
        ${options.map(([value, label]) => `<label><input type="radio" name="contrib-${c.id}" value="${value}" data-change="contrib" data-project="${p.id}" data-id="${c.id}" ${c.mark === value ? 'checked' : ''}>${label}</label>`).join('')}
      </span>
    </li>`;
  }

  function projectDetail(p) {
    const sections = [];
    if (p.readme) {
      sections.push(`<section class="sheet-section">
        <h3>Files</h3>
        <ul class="files">${p.files.map(fileRow).join('')}</ul>
        <p class="note">Saved as snapshot 1. Uploading again creates snapshot 2; existing plans keep citing the snapshot they used.</p>
      </section>`);
      const items = [['purpose', 'Purpose'], ['role', 'Your role'], ['tech', 'Technology choices'], ['results', 'Results'], ['run', 'How to run']];
      sections.push(`<section class="sheet-section">
        <h3>README checklist</h3>
        <ul class="checklist">${items.map(([key, label]) => `<li class="${p.readme[key] ? 'yes' : 'no'}">${label}${p.readme[key] ? '' : ': missing'}</li>`).join('')}</ul>
        <p class="note">This checks completeness only. It never judges whether the project is good or whether its claims are true, and a missing section never blocks you.</p>
      </section>`);
    } else {
      const s = p.statement;
      sections.push(`<section class="sheet-section">
        <h3>Project statement</h3>
        <p class="note">This project has no README. Answer what you can. Saved answers are labeled self-reported wherever they are cited, and blank fields are never filled in for you.</p>
        <div class="statement">
          <label class="field">What the project does<textarea rows="2" data-input="statement" data-key="purpose">${esc(s.purpose)}</textarea></label>
          <label class="field">What you did yourself<textarea rows="2" data-input="statement" data-key="did">${esc(s.did)}</textarea></label>
          <label class="field">Technologies<input data-input="statement" data-key="tech" value="${esc(s.tech)}"></label>
          <label class="field">Results, if any<textarea rows="2" data-input="statement" data-key="results" placeholder="Leave blank if there is nothing to report">${esc(s.results)}</textarea></label>
          <button type="button" class="btn primary" data-action="save-statement" style="justify-self:start">Save statement</button>
        </div>
      </section>`);
      if (p.files.length) sections.push(`<section class="sheet-section"><h3>Files</h3><ul class="files">${p.files.map(fileRow).join('')}</ul></section>`);
    }

    if (p.team) {
      sections.push(`<section class="sheet-section">
        <h3>Your part in this team project</h3>
        <p class="note">Personal highlights only come from work you mark as yours. Shared work keeps team wording, and work marked “Not sure” is never used for a personal claim.</p>
        <ul class="contrib">${p.contributions.map(c => contributionRow(p, c)).join('')}</ul>
      </section>`);
    } else {
      sections.push(`<section class="sheet-section"><h3>Your part</h3><p class="note">Solo project: claims from its materials are treated as your own work.</p></section>`);
    }

    const facts = p.facts.length
      ? `<ul class="facts">${p.facts.map(f => `<li>${levelChip('observed')} ${esc(f)}</li>`).join('')}</ul>`
      : '<p class="note">No dependency files uploaded.</p>';
    const commits = p.commits
      ? `${p.commits.count} commits on ${esc(p.commits.branch)}. Context only: commit counts are never turned into a share of the work.`
      : 'Commit history: not available for uploaded files. This is not the same as zero commits.';
    sections.push(`<section class="sheet-section">
      <h3>Facts read by code</h3>
      ${facts}
      <p class="note">A declared dependency is a clue. It does not show that you worked on that part or how well you know the tool.</p>
      <p class="note">${commits}</p>
    </section>`);

    return `<header class="detail-head"><h2>${esc(p.name)}</h2><p>${esc(p.kind)}. Source: ${esc(p.origin)}.</p></header>${sections.join('')}`;
  }

  function viewProjects() {
    const p = project(state.project);
    return `
      <header class="page-head"><div>
        <h1>Project library</h1>
        <p class="lede">Add projects once and reuse them for every role. One project is enough to start a portfolio; you can add the rest later.</p>
      </div></header>
      <section class="upload" aria-labelledby="upload-title">
        <div>
          <h2 id="upload-title">Add material to ${esc(p.name)}</h2>
          <p>Markdown, plain text or text-based PDF. Reports and notes count, not only READMEs.</p>
        </div>
        <div class="upload-actions">
          <button type="button" class="btn primary" data-action="upload">Choose files</button>
          <button type="button" class="btn" disabled>Import from GitHub</button>
          <span class="tag-ext">Should-have extension</span>
        </div>
      </section>
      <div class="library">
        <nav class="project-list" aria-label="Your projects">
          ${state.projects.map(projectRow).join('')}
          <button type="button" class="btn ghost" data-action="new-project">New project</button>
        </nav>
        <article class="sheet">${projectDetail(p)}</article>
      </div>
      <div class="next-bar">
        <p>${plural(state.projects.length, 'project', 'projects')} in your library.</p>
        <a class="btn primary" href="#evidence">Start a portfolio for a role</a>
      </div>`;
  }

  /* ---------------- Screen 2: role and evidence ---------------- */

  function reqRow(r) {
    const hits = evidenceFor(r);
    let sub;
    if (r.status === 'na') sub = 'Not applicable to this portfolio';
    else if (r.status === 'unconfirmed') sub = r.hint ? esc(r.hint) : 'Check this requirement';
    else if (hits.length) sub = `${plural(hits.length, 'passage', 'passages')} retrieved`;
    else sub = '<span class="gap">No supporting evidence retrieved</span>';
    if (r.edited && r.status !== 'na') sub += '. Edited by you';

    const body = state.editingReq === r.id
      ? `<div class="req-edit">
           <input id="req-input" value="${esc(r.text)}" maxlength="140" aria-label="Requirement text">
           <button type="button" class="btn small primary" data-action="save-req" data-id="${r.id}">Save</button>
           <button type="button" class="btn small" data-action="cancel-req">Cancel</button>
         </div>`
      : `<div class="req-actions">
           <button type="button" class="btn small" data-action="confirm-req" data-id="${r.id}" aria-pressed="${r.status === 'confirmed'}">${r.status === 'confirmed' ? 'Confirmed' : 'Confirm'}</button>
           <button type="button" class="btn small" data-action="na-req" data-id="${r.id}" aria-pressed="${r.status === 'na'}">Not applicable</button>
           <button type="button" class="btn small" data-action="edit-req" data-id="${r.id}">Edit</button>
         </div>`;

    return `<li class="req is-${r.status}" aria-current="${state.req === r.id}">
      <button type="button" class="req-pick" data-action="select-req" data-id="${r.id}">
        <span class="req-tag">${esc(r.id)}</span><strong>${esc(r.text)}</strong>
        <span class="req-sub">${esc(r.kind)}. ${sub}</span>
      </button>
      ${body}
    </li>`;
  }

  function evidencePanel(r) {
    if (!r) return '<p class="hint">Choose a requirement to see its evidence.</p>';
    const head = `<header class="panel-head">
      <h2><span class="req-tag">${esc(r.id)}</span> ${esc(r.text)}</h2>
      ${r.edited ? '<p class="hint">You edited this requirement. In the app, editing runs retrieval again for the new wording; this mock-up keeps the sample passages.</p>' : ''}
    </header>`;

    if (r.status === 'na') {
      return `${head}<div class="gap-block"><h3>Not applicable to this portfolio</h3>
        <p>It will not be used for planning and will not be listed as a gap.</p>
        <div class="gap-actions"><button type="button" class="btn" data-action="na-req" data-id="${r.id}">Use it again</button></div></div>`;
    }

    const passages = evidenceFor(r);
    const facts = r.custom ? [] : (FACTS[r.id] || []);
    if (!passages.length) {
      return `${head}<div class="gap-block">
        <h3>No supporting evidence retrieved in the current materials</h3>
        <p>This says nothing about whether you have the skill. No passage in your ${plural(state.projects.length, 'project', 'projects')} passed the match threshold for this requirement. If you have done this, add a document that describes what you did.</p>
        <div class="gap-actions">
          <a class="btn primary" href="#projects">Add supporting material</a>
          <button type="button" class="btn" data-action="na-req" data-id="${r.id}">Mark not applicable</button>
          <button type="button" class="btn" data-action="keep-gap">Keep as an open gap</button>
        </div>
      </div>`;
    }

    return `${head}
      <p class="hint">Up to 3 passages from your own projects above the match threshold (0.70). A match score only finds candidates; read the passage to judge whether it supports the requirement.</p>
      <div class="passages ${swipeNext ? 'swipe' : ''}">
        ${passages.map(e => `<article class="passage">
          <div class="passage-head"><strong>${esc(project(e.project).name)}</strong>${levelChip(e.level)}${whoChip(e.who)}<span class="score">match ${e.score.toFixed(2)}</span></div>
          ${slip(e, false)}
          ${e.missing ? `<p class="missing">${esc(e.missing)}</p>` : ''}
        </article>`).join('')}
      </div>
      ${facts.length ? `<section>
        <h3>Facts read by code</h3>
        <ul class="facts">${facts.map(f => `<li>${levelChip('observed')} ${esc(f.text)} (${esc(project(f.project).name)})</li>`).join('')}</ul>
        <p class="note">Declared by the project. A clue, not proof that you used it.</p>
      </section>` : ''}`;
  }

  function viewEvidence() {
    const reqs = state.requirements;
    const unconfirmed = reqs.filter(r => r.status === 'unconfirmed').length;
    const confirmed = reqs.filter(r => r.status === 'confirmed');
    const gaps = confirmed.filter(r => !evidenceFor(r).length).length;
    const na = reqs.filter(r => r.status === 'na').length;
    const busy = state.busy === 'extract';
    return `
      <header class="page-head"><div>
        <h1>Role and evidence</h1>
        <p class="lede">Paste a job posting and check the requirements pulled out of it. Then see which passages in your own projects support each one.</p>
      </div></header>
      <section class="sheet">
        <div class="posting-grid">
          <label class="field">Job posting
            <textarea rows="9" data-input="posting">${esc(state.posting)}</textarea>
          </label>
          <div class="limits">
            <label class="field">Most projects to show<input type="number" min="1" max="6" value="${state.limits.projects}" data-input="limit" data-key="projects"></label>
            <label class="field">Most highlights per project<input type="number" min="1" max="6" value="${state.limits.highlights}" data-input="limit" data-key="highlights"></label>
            <button type="button" class="btn primary" data-action="extract" ${busy ? 'disabled' : ''}>Extract requirements</button>
            <p class="hint">The posting is only the question. It is never used as evidence about you.</p>
          </div>
        </div>
      </section>
      ${busy ? '<p class="banner banner-busy">Reading the posting and listing its requirements…</p>' : ''}
      <div class="evidence">
        <section class="req-list" aria-labelledby="req-title">
          <div class="section-head">
            <h2 id="req-title">Requirements</h2>
            <p>${confirmed.length - gaps} with evidence, ${plural(gaps, 'open gap', 'open gaps')}, ${na} not applicable${unconfirmed ? `, ${unconfirmed} to check` : ''}.</p>
          </div>
          <ol>${reqs.map(reqRow).join('')}</ol>
          <button type="button" class="btn ghost" data-action="add-req">Add a requirement</button>
        </section>
        <section class="sheet evidence-panel" aria-live="polite">${evidencePanel(requirement(state.req))}</section>
      </div>
      <div class="next-bar">
        <p>${unconfirmed ? `${plural(unconfirmed, 'requirement still needs', 'requirements still need')} your check before planning.` : 'Every requirement is checked.'}</p>
        <button type="button" class="btn primary" data-action="generate" ${unconfirmed || state.busy ? 'disabled' : ''}>Generate portfolio plan</button>
      </div>`;
  }

  /* ---------------- Screen 3: portfolio plan ---------------- */

  function editNote(h) {
    if (!h.check) return '';
    return `<p class="hl-note ${h.check.state === 'bad' ? 'bad' : ''}">${chip(h.check.state === 'bad' ? ['Check failed', 'chip-bad'] : ['Needs your review', 'chip-review'])} ${esc(h.check.note)}</p>`;
  }

  function hlComments(h) {
    const list = state.comments.filter(c => c.target === h.id);
    if (!list.length) return '';
    return `<ul class="hl-comments">${list.map(c => `<li><strong>${esc(c.author)}:</strong> ${esc(c.text)}</li>`).join('')}</ul>`;
  }

  function highlightRow(h, mode) {
    let actions = '';
    if (mode === 'student') {
      actions = `<div class="hl-actions">
        <button type="button" class="btn small" data-action="edit-hl" data-id="${h.id}" ${h.locked ? 'disabled title="Unlock to edit"' : ''}>Edit</button>
        <button type="button" class="btn small" data-action="lock-hl" data-id="${h.id}" aria-pressed="${h.locked}">${h.locked ? 'Locked' : 'Lock'}</button>
      </div>`;
    } else if (mode === 'reviewer') {
      actions = state.commentDraftFor === h.id
        ? commentForm(h.id)
        : `<div class="hl-actions"><button type="button" class="btn small" data-action="comment-on" data-id="${h.id}">Comment on this highlight</button></div>`;
    }
    return `<li class="hl ${h.locked ? 'is-locked' : ''}">
      <div class="hl-main">
        <p class="hl-text">${esc(h.text)}</p>
        <div class="hl-meta">${levelChip(h.level)}${whoChip(h.who)}${h.locked ? chip(['Locked', 'chip-lock']) : ''} ${reqTags(h.reqs)}</div>
        ${editNote(h)}
        ${mode === 'reviewer' ? hlComments(h) : ''}
        ${actions}
      </div>
      ${slip(h)}
    </li>`;
  }

  function planProject(pid, index, mode) {
    const p = project(pid);
    const info = PLAN_PROJECTS[pid];
    const hs = state.highlights.filter(h => h.project === pid);
    const reqs = [...new Set(hs.flatMap(h => h.reqs))].sort();
    return `<li class="plan-project">
      <div class="pp-head"><span class="pp-rank" aria-label="Position ${index + 1}">${index + 1}</span><div>
        <h2>${esc(p.name)}</h2>
        <p class="angle">Angle: ${esc(info.angle)}</p>
        <p class="why">Supports ${reqTags(reqs)}</p>
      </div></div>
      ${info.stack ? `<p class="stack">${levelChip('observed')} Declared stack: ${esc(info.stack)}</p>` : ''}
      <ul class="highlights">${hs.map(h => highlightRow(h, mode)).join('')}</ul>
    </li>`;
  }

  function excludedSection() {
    const p4 = project('p4');
    const p4Marked = p4.contributions.some(c => c.mark === 'mine');
    const p4Reason = p4Marked
      ? 'You have now marked your part. Regenerate to let the plan consider it.'
      : 'Team project, and you have not marked which parts were yours; its README does not state your role either. <a href="#projects" data-action="goto-project" data-id="p4">Mark your part</a> to make it eligible.';
    return `<section class="sheet excluded">
      <h2>Not included</h2>
      <ul>
        <li><strong>Dorm Energy Dashboard.</strong> ${p4Reason}</li>
        <li><strong>Study Group Bot.</strong> It supports only R1, through a self-reported statement, and Course Planner API supports R1 with more detail. Your limit is ${state.limits.projects} projects.</li>
      </ul>
    </section>`;
  }

  function viewPlan() {
    const busy = state.busy === 'generate';
    const errorBanner = state.planError
      ? `<div class="banner banner-error" role="alert"><strong>${esc(state.planError)}</strong><div class="actions"><button type="button" class="btn small" data-action="regenerate">Try again</button><button type="button" class="btn small" data-action="dismiss-error">Keep editing by hand</button></div></div>`
      : '';
    const reviewerName = REVIEWERS[state.reviewer];
    return `
      <header class="page-head">
        <div>
          <h1>Portfolio plan</h1>
          <p class="lede">Version ${state.version}, up to ${state.limits.projects} projects with ${state.limits.highlights} highlights each. Every highlight cites a passage from your own material, shown beside it.</p>
        </div>
        <div class="head-actions">
          <button type="button" class="btn" data-action="regenerate" ${busy ? 'disabled' : ''}>Regenerate unlocked highlights</button>
          <button type="button" class="btn" disabled>Export Markdown</button><span class="tag-ext">Should-have extension</span>
        </div>
      </header>
      ${busy ? '<p class="banner banner-busy">Planning with your confirmed requirements and retrieved passages. Locked highlights stay as they are…</p>' : ''}
      ${errorBanner}
      <section class="banner checks">
        <p><strong>When version 1 was generated, the model proposed 8 highlights. 6 passed the checks and 2 were dropped.</strong>
        The checks confirm that each citation opens your own source snapshot, that the quote matches it and that every number appears in it. They cannot prove meaning, so read each source passage too.</p>
        <details><summary>Show the 2 dropped highlights</summary>
          <ul class="dropped">${DROPPED.map(d => `<li><s>${esc(d.text)}</s><span>${esc(d.why)}</span></li>`).join('')}</ul>
        </details>
      </section>
      <section aria-labelledby="cov-title">
        <h2 id="cov-title" class="visually-hidden">Requirement coverage</h2>
        <ul class="coverage">${state.requirements.filter(r => r.status !== 'unconfirmed').map(r => {
          const c = coverage(r);
          return `<li class="${c.cls}" title="${esc(r.text)}"><span class="req-tag">${esc(r.id)}</span>${esc(c.text)}</li>`;
        }).join('')}</ul>
      </section>
      <ol class="plan-projects">${state.order.map((pid, i) => planProject(pid, i, 'student')).join('')}</ol>
      ${excludedSection()}
      <section class="sheet">
        <h2>Ask for a review</h2>
        <p>Your reviewer sees this plan and the passages it cites. They do not see the rest of your library.</p>
        <div class="assign-row">
          <label class="field">Reviewer
            <select id="reviewer-select">${Object.entries(REVIEWERS).map(([key, label]) => `<option value="${key}" ${state.reviewer === key ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select>
          </label>
          <button type="button" class="btn primary" data-action="assign">${state.assigned ? 'Reassign' : 'Send for review'}</button>
          ${state.assigned ? `<a class="btn" href="#review">Open the review</a>` : ''}
        </div>
        ${state.assigned ? `<p class="note">Assigned to ${esc(reviewerName)}.</p>` : ''}
      </section>
      <details class="scenarios">
        <summary>Prototype scenarios</summary>
        <fieldset>
          <legend class="hint">Choose what the model does the next time you regenerate.</legend>
          ${[['normal', 'Answers normally'], ['timeout', 'Times out'], ['invalid', 'Returns output that fails the format check']].map(([value, label]) =>
            `<label><input type="radio" name="scenario" value="${value}" data-change="scenario" ${state.scenario === value ? 'checked' : ''}>${label}</label>`).join('')}
        </fieldset>
      </details>`;
  }

  function runGeneration(label) {
    if (state.busy) return;
    state.busy = 'generate';
    state.planError = '';
    render();
    setTimeout(() => {
      state.busy = '';
      if (state.scenario === 'timeout') {
        state.planError = `The model did not answer within 30 seconds. Nothing changed: version ${state.version} is still your plan. Try again, or keep editing by hand.`;
      } else if (state.scenario === 'invalid') {
        state.planError = `The model’s answer did not match the plan format, even after one retry. Nothing changed: version ${state.version} is still your plan.`;
      } else {
        const rebuilt = HIGHLIGHTS.map(sample => {
          const current = highlight(sample.id);
          return current && current.locked ? current : { ...clone(sample), locked: false };
        });
        state.highlights = trimToLimit(rebuilt, state.order, state.limits.highlights).result;
        addVersion(label);
        toast(`Saved as version ${state.version}. Locked highlights were kept.`);
      }
      save();
      if (route() === 'plan') render();
    }, 1100);
  }

  /* ---------------- Screen 4: review and revisions ---------------- */

  function commentTarget(c) {
    if (c.target === 'plan') return 'On the whole plan';
    const h = highlight(c.target);
    if (!h) return 'On a highlight that is no longer in the plan';
    const short = h.text.length > 72 ? `${h.text.slice(0, 70)}…` : h.text;
    return `On “${short}” (${project(h.project).name})`;
  }

  function computeProposal() {
    const ops = [];
    let order = state.order.slice();
    let highlights = clone(state.highlights);
    for (const id of state.useComments) {
      const c = state.comments.find(x => x.id === id);
      if (!c) continue;
      if (id === 'm1') {
        const h = highlights.find(x => x.id === 'h2');
        if (!h) ops.push({ type: 'none', comment: c, note: 'The highlight is no longer in the plan.' });
        else if (h.locked) ops.push({ type: 'locked', comment: c, h });
        else if (h.text === REVISED_H2) ops.push({ type: 'none', comment: c, note: 'The highlight already says this.' });
        else {
          ops.push({ type: 'rewrite', comment: c, before: h.text, after: REVISED_H2, h });
          h.text = REVISED_H2;
          h.check = null;
        }
      } else if (id === 'm2') {
        ops.push({ type: 'none', comment: c, note: 'The comment asks to keep the wording, so nothing changes.' });
      } else if (id === 'm3') {
        if (order[0] === 'p2') ops.push({ type: 'none', comment: c, note: 'Raft Key-Value Store is already first.' });
        else {
          const before = order.slice();
          order = ['p2', ...order.filter(p => p !== 'p2')];
          ops.push({ type: 'reorder', comment: c, before, after: order.slice() });
        }
      } else {
        ops.push({ type: 'none', comment: c, note: 'In the app the model would propose a change for this comment. This mock-up only has preset changes for the sample comments.' });
      }
    }
    if (state.tighter) {
      const trimmed = trimToLimit(highlights, order, 2);
      highlights = trimmed.result;
      ops.push(...trimmed.ops);
    }
    return { ops, order, highlights, limit: state.tighter ? 2 : state.limits.highlights };
  }

  function opView(op) {
    const from = op.comment ? `<p class="why-op">From ${esc(op.comment.author)}: “${esc(op.comment.text)}”</p>` : '';
    switch (op.type) {
      case 'rewrite':
        return `<li>${from}<p><del>${esc(op.before)}</del></p><p><ins>${esc(op.after)}</ins></p>
          <p class="why-op">Same citation: <code>${esc(op.h.file)}</code>, ${esc(op.h.loc)}. Every number appears in that passage.</p></li>`;
      case 'reorder':
        return `<li>${from}<div class="order-pair">
          <div><h4>Before</h4><ol>${op.before.map(p => `<li>${esc(project(p).name)}</li>`).join('')}</ol></div>
          <div><h4>After</h4><ol>${op.after.map(p => `<li>${esc(project(p).name)}</li>`).join('')}</ol></div>
        </div></li>`;
      case 'locked':
        return `<li>${from}<p class="kept">Not changed: you locked “${esc(op.h.text)}”.</p></li>`;
      case 'drop':
        return `<li><p class="why-op">To meet the new limit of 2 highlights per project</p><p><del>${esc(op.h.text)}</del></p><p class="why-op">Removed from the plan. It stays in earlier versions.</p></li>`;
      case 'blocked':
        return `<li><p class="kept">Cannot meet the limit of 2 for ${esc(project(op.project).name)}: its locked highlights already exceed it. Unlock one or keep the current limit.</p></li>`;
      default:
        return `<li>${from}<p class="kept">${esc(op.note)}</p></li>`;
    }
  }

  function proposalView() {
    const pr = state.proposal;
    if (!pr) return '';
    const changes = pr.ops.filter(op => ['rewrite', 'reorder', 'drop'].includes(op.type)).length;
    const blocked = pr.ops.some(op => op.type === 'blocked');
    const unchanged = state.highlights.filter(h => pr.highlights.some(x => x.id === h.id && x.text === h.text)).length;
    return `<section class="sheet proposal" aria-labelledby="proposal-title">
      <h2 id="proposal-title">Proposed revision, not saved</h2>
      <p>${plural(changes, 'change', 'changes')}. ${plural(unchanged, 'highlight stays', 'highlights stay')} exactly as it is. Locked highlights are never changed.</p>
      <ul class="diff">${pr.ops.map(opView).join('')}</ul>
      <p class="checks-line">Checks passed: citations open the same source snapshots, numbers appear in their passages, locked highlights are unchanged.</p>
      <div class="actions">
        <button type="button" class="btn primary" data-action="accept" ${changes && !blocked ? '' : 'disabled'}>Accept and save as version ${Math.max(...state.versions.map(v => v.v)) + 1}</button>
        <button type="button" class="btn" data-action="reject">Reject</button>
      </div>
    </section>`;
  }

  function versionsView() {
    return `<aside class="sheet versions" aria-labelledby="versions-title">
      <h2 id="versions-title">Versions</h2>
      <ol>${state.versions.slice().reverse().map(v => `<li class="${v.v === state.version ? 'current' : ''}">
        <strong>Version ${v.v}</strong><span>${esc(v.label)}</span><span>${esc(v.when)}</span>
      </li>`).join('')}</ol>
      <p class="note">Each version keeps the requirements and source snapshots it cited, so older versions stay readable after you upload new files.</p>
    </aside>`;
  }

  function commentForm(target) {
    return `<div class="comment-form">
      <label class="field">Your comment<textarea id="comment-text-${target}" rows="3" maxlength="400"></textarea></label>
      <div class="actions">
        <button type="button" class="btn small primary" data-action="add-comment" data-id="${target}">Add comment</button>
        ${target === 'plan' ? '' : '<button type="button" class="btn small" data-action="cancel-comment">Cancel</button>'}
      </div>
    </div>`;
  }

  function verdictLine() {
    const name = REVIEWERS[state.reviewer];
    if (state.reviewStatus === 'pending') return `<div class="verdict">Waiting for ${esc(name)} to review this plan.</div>`;
    const label = state.reviewStatus === 'ready' ? 'Ready' : 'Needs changes';
    return `<div class="verdict ${state.reviewStatus}">${esc(name)} marked this plan <strong>${label}</strong>. This is feedback, not a grade or a gate.</div>`;
  }

  function viewReviewStudent() {
    if (!state.assigned) {
      return `<header class="page-head"><div><h1>Review and revisions</h1></div></header>
        <section class="sheet blocked"><h2>No reviewer yet</h2><p>Assign a reviewer at the bottom of your portfolio plan. They will see the plan and the passages it cites.</p><a class="btn primary" href="#plan">Open the plan</a></section>`;
    }
    const comments = state.comments;
    return `
      <header class="page-head"><div>
        <h1>Review and revisions</h1>
        <p class="lede">Choose which comments to act on and ask for a revision. Only those parts change, and nothing is saved until you accept.</p>
      </div></header>
      <div class="review">
        <div class="review-main">
          ${verdictLine()}
          <section class="sheet" aria-labelledby="comments-title">
            <h2 id="comments-title">Comments</h2>
            <ul class="comments">${comments.map(c => `<li class="comment">
              <input type="checkbox" id="use-${c.id}" data-change="use-comment" data-id="${c.id}" ${state.useComments.includes(c.id) ? 'checked' : ''}>
              <label for="use-${c.id}"><span class="comment-on">${esc(commentTarget(c))}</span><br><span class="comment-text">${esc(c.text)}</span><br><span class="comment-by">${esc(c.author)}, ${esc(c.when)}</span></label>
            </li>`).join('')}</ul>
          </section>
          <section class="sheet">
            <h2>Ask for a revision</h2>
            <p>Uses the ${plural(state.useComments.length, 'comment', 'comments')} you ticked. To change the target role, edit the posting on <a href="#evidence">Role and evidence</a>.</p>
            <label class="option"><input type="checkbox" data-change="tighter" ${state.tighter ? 'checked' : ''}> Also lower the limit to 2 highlights per project</label>
            <button type="button" class="btn primary" data-action="propose" ${state.useComments.length || state.tighter ? '' : 'disabled'}>Propose a revision</button>
          </section>
          ${proposalView()}
        </div>
        ${versionsView()}
      </div>`;
  }

  function viewReviewReviewer() {
    if (!state.assigned) {
      return `<header class="page-head"><div><h1>Assigned to you</h1></div></header>
        <section class="sheet blocked"><h2>No plans assigned</h2><p>When a student assigns you a plan, it appears here.</p></section>`;
    }
    const overall = state.comments.filter(c => c.target === 'plan');
    return `
      <header class="page-head"><div>
        <h1>Review ${STUDENT}’s plan</h1>
        <p class="lede">Assigned to you for Backend Software Engineering Intern. You can see this plan and the passages it cites, not ${STUDENT}’s whole project library.</p>
      </div></header>
      <ol class="plan-projects">${state.order.map((pid, i) => planProject(pid, i, 'reviewer')).join('')}</ol>
      <section class="sheet">
        <h2>Comments on the whole plan</h2>
        ${overall.length ? `<ul class="hl-comments" style="margin:10px 0">${overall.map(c => `<li><strong>${esc(c.author)}:</strong> ${esc(c.text)}</li>`).join('')}</ul>` : ''}
        ${commentForm('plan')}
      </section>
      <section class="sheet">
        <h2>Your verdict</h2>
        <p>${STUDENT} decides what to change. Your status is feedback, not a grade or a gate.</p>
        <div class="radio-row" role="radiogroup" aria-label="Verdict">
          <label><input type="radio" name="verdict" value="ready" ${state.reviewStatus === 'ready' ? 'checked' : ''}> Ready</label>
          <label><input type="radio" name="verdict" value="changes" ${state.reviewStatus === 'changes' ? 'checked' : ''}> Needs changes</label>
        </div>
        <button type="button" class="btn primary" data-action="save-status">Save status</button>
      </section>`;
  }

  function viewBlocked(name) {
    return `<header class="page-head"><div><h1>${esc(TITLES[name])}</h1></div></header>
      <section class="sheet blocked">
        <h2>Only the student can open this</h2>
        <p>Reviewers see the plans assigned to them and the passages those plans cite. A student’s project library, postings and drafts stay private. In the app, the server checks this on every request; here it is only a preview switch.</p>
        <a class="btn primary" href="#review">Open the assigned plan</a>
      </section>`;
  }

  /* ---------------- Render ---------------- */

  function navStatus(name) {
    if (state.role === 'reviewer' && name !== 'review') return 'Student only';
    switch (name) {
      case 'projects': return plural(state.projects.length, 'project', 'projects');
      case 'evidence': {
        const open = state.requirements.filter(r => r.status === 'unconfirmed').length;
        if (open) return `${open} to check`;
        const gaps = state.requirements.filter(r => r.status === 'confirmed' && !evidenceFor(r).length).length;
        return plural(gaps, 'open gap', 'open gaps');
      }
      case 'plan': return `Version ${state.version}`;
      default:
        if (!state.assigned) return 'No reviewer yet';
        return { ready: 'Ready', changes: 'Needs changes', pending: 'Waiting for review' }[state.reviewStatus];
    }
  }

  function render() {
    const name = route();
    const reviewer = state.role === 'reviewer';
    document.title = `${TITLES[name]}: Portfolio Planner mock-up`;

    $('#rail-who').innerHTML = reviewer
      ? `Signed in as <strong>${esc(REVIEWERS[state.reviewer])}</strong>`
      : `Signed in as <strong>${STUDENT}</strong>, demo student`;

    document.querySelectorAll('.steps a').forEach(a => {
      const r = a.dataset.route;
      if (r === name) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
      a.classList.toggle('is-closed', reviewer && r !== 'review');
      a.querySelector('.step-status').textContent = navStatus(r);
    });
    document.querySelectorAll('[data-action="role"]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.role === state.role)));

    let html;
    if (reviewer && name !== 'review') html = viewBlocked(name);
    else if (name === 'projects') html = viewProjects();
    else if (name === 'evidence') html = viewEvidence();
    else if (name === 'plan') html = viewPlan();
    else html = reviewer ? viewReviewReviewer() : viewReviewStudent();

    $('#main').innerHTML = html;
    swipeNext = false;
  }

  // Re-rendering replaces the buttons, so give keyboard focus back to the same control.
  function renderKeepingFocus() {
    const a = document.activeElement;
    const key = a && a.dataset ? { action: a.dataset.action, id: a.dataset.id, change: a.dataset.change, value: a.value } : null;
    render();
    if (!key) return;
    let selector = null;
    if (key.action) selector = `[data-action="${key.action}"]${key.id ? `[data-id="${key.id}"]` : ''}`;
    else if (key.change) selector = `[data-change="${key.change}"]${key.id ? `[data-id="${key.id}"]` : ''}${key.value ? `[value="${key.value}"]` : ''}`;
    try {
      const target = selector && document.querySelector(selector);
      if (target) target.focus();
    } catch { /* An unusual value made the selector invalid; focus simply stays on the page. */ }
  }

  function update() { save(); renderKeepingFocus(); }

  /* ---------------- Actions ---------------- */

  const actions = {
    reset() {
      state = initialState();
      try { localStorage.removeItem(STORE_KEY); } catch { /* ignore */ }
      if (route() !== 'projects') location.hash = '#projects'; else render();
      toast('The example is back to its starting state.');
    },
    role(el) {
      state.role = el.dataset.role;
      state.commentDraftFor = null;
      update();
      toast(state.role === 'reviewer' ? `Previewing as ${state.reviewer}, the assigned reviewer.` : `Previewing as ${STUDENT}, the student.`);
    },
    'select-project'(el) { state.project = el.dataset.id; update(); },
    'goto-project'(el) { state.project = el.dataset.id; save(); },
    'new-project'() { toast('In this mock-up the five sample projects are fixed.'); },
    upload() {
      const p = project(state.project);
      const n = p.files.filter(f => f.name.startsWith('notes-')).length + 1;
      const file = { name: `notes-${n}.md`, status: 'indexing' };
      p.files.push(file);
      update();
      toast(`Added ${file.name}. Indexing runs in the background.`);
      setTimeout(() => {
        const f = project(p.id).files.find(x => x.name === file.name);
        if (f) { f.status = 'used'; save(); if (route() === 'projects') renderKeepingFocus(); }
      }, 1500);
    },
    'save-statement'() { save(); toast('Statement saved. It will be labeled self-reported wherever it is cited.'); },

    extract() {
      state.busy = 'extract';
      render();
      setTimeout(() => {
        state.busy = '';
        state.requirements = clone(REQUIREMENTS).map(r => ({ ...r, status: 'unconfirmed' }));
        state.req = 'R1';
        state.editingReq = null;
        save();
        if (route() === 'evidence') render();
        toast('8 requirements extracted. Confirm, edit or mark each one.');
      }, 900);
    },
    'select-req'(el) { state.req = el.dataset.id; swipeNext = true; update(); },
    'confirm-req'(el) {
      const r = requirement(el.dataset.id);
      r.status = r.status === 'confirmed' ? 'unconfirmed' : 'confirmed';
      state.req = r.id;
      update();
    },
    'na-req'(el) {
      const r = requirement(el.dataset.id);
      r.status = r.status === 'na' ? 'unconfirmed' : 'na';
      state.req = r.id;
      update();
    },
    'edit-req'(el) {
      state.editingReq = el.dataset.id;
      state.req = el.dataset.id;
      render();
      $('#req-input')?.focus();
    },
    'save-req'(el) {
      const value = ($('#req-input')?.value || '').trim();
      if (!value) { toast('A requirement needs some text.'); return; }
      const r = requirement(el.dataset.id);
      if (value !== r.text) { r.text = value; r.edited = true; }
      r.status = 'confirmed';
      state.editingReq = null;
      update();
    },
    'cancel-req'() { state.editingReq = null; update(); },
    'add-req'() {
      const n = state.requirements.length + 1;
      const id = `R${n}`;
      state.requirements.push({ id, text: 'New requirement', kind: 'Required', status: 'unconfirmed', custom: true });
      state.editingReq = id;
      state.req = id;
      render();
      $('#req-input')?.select();
    },
    'keep-gap'() { toast('Kept. The plan will list it as an open gap.'); },
    generate() {
      if (state.requirements.some(r => r.status === 'unconfirmed')) return;
      location.hash = '#plan';
      runGeneration('Generated from your confirmed requirements');
    },

    regenerate() { runGeneration('Regenerated unlocked highlights'); },
    'dismiss-error'() { state.planError = ''; update(); },
    'edit-hl'(el) {
      const h = highlight(el.dataset.id);
      if (!h || h.locked) return;
      $('#edit-form').dataset.id = h.id;
      $('#edit-text').value = h.text;
      $('#edit-source').textContent = `Cites ${h.file}, ${h.loc} (${project(h.project).name}).`;
      $('#edit-dialog').showModal();
    },
    'close-dialog'() { $('#edit-dialog').close(); },
    'lock-hl'(el) {
      const h = highlight(el.dataset.id);
      h.locked = !h.locked;
      update();
      toast(h.locked ? 'Locked. Regeneration and revisions will not change it.' : 'Unlocked. You can edit it, and regeneration may replace it.');
    },
    assign() {
      const picked = $('#reviewer-select').value;
      if (picked !== state.reviewer || !state.assigned) state.reviewStatus = 'pending';
      state.reviewer = picked;
      state.assigned = true;
      update();
      toast(`Sent to ${REVIEWERS[state.reviewer]}.`);
    },

    propose() { state.proposal = computeProposal(); update(); $('#proposal-title')?.scrollIntoView({ behavior: 'smooth', block: 'start' }); },
    accept() {
      const pr = state.proposal;
      if (!pr) return;
      state.order = pr.order;
      state.highlights = pr.highlights;
      state.limits.highlights = pr.limit;
      state.proposal = null;
      addVersion(`Revision from ${state.useComments.length ? 'reviewer comments' : 'a tighter limit'}`);
      state.useComments = [];
      state.tighter = false;
      update();
      toast(`Accepted and saved as version ${state.version}. Earlier versions are unchanged.`);
    },
    reject() {
      state.proposal = null;
      update();
      toast(`Rejected. Version ${state.version} is unchanged.`);
    },
    'comment-on'(el) { state.commentDraftFor = el.dataset.id; render(); $(`#comment-text-${el.dataset.id}`)?.focus(); },
    'cancel-comment'() { state.commentDraftFor = null; update(); },
    'add-comment'(el) {
      const text = ($(`#comment-text-${el.dataset.id}`)?.value || '').trim();
      if (!text) { toast('Write a comment first.'); return; }
      state.comments.push({ id: `m${Date.now()}`, target: el.dataset.id, author: state.reviewer, when: now(), text });
      state.commentDraftFor = null;
      update();
      toast(`Comment added. ${STUDENT} will see it next to the item.`);
    },
    'save-status'() {
      const picked = document.querySelector('input[name="verdict"]:checked');
      if (!picked) return;
      state.reviewStatus = picked.value;
      update();
      toast(`Status saved: ${picked.value === 'ready' ? 'Ready' : 'Needs changes'}.`);
    }
  };

  document.addEventListener('click', event => {
    const el = event.target.closest('[data-action]');
    if (!el || el.disabled) return;
    const handler = actions[el.dataset.action];
    if (!handler) return;
    if (el.tagName === 'A' && el.dataset.action !== 'goto-project') event.preventDefault();
    handler(el, event);
  });

  document.addEventListener('change', event => {
    const el = event.target;
    switch (el.dataset.change) {
      case 'contrib': {
        const c = project(el.dataset.project).contributions.find(x => x.id === el.dataset.id);
        c.mark = el.value;
        update();
        break;
      }
      case 'scenario': state.scenario = el.value; save(); break;
      case 'use-comment':
        state.useComments = el.checked ? [...state.useComments, el.dataset.id] : state.useComments.filter(id => id !== el.dataset.id);
        state.proposal = null;
        update();
        break;
      case 'tighter': state.tighter = el.checked; state.proposal = null; update(); break;
      default: break;
    }
  });

  document.addEventListener('input', event => {
    const el = event.target;
    if (el.dataset.input === 'posting') state.posting = el.value;
    else if (el.dataset.input === 'limit') {
      const n = Math.round(Number(el.value));
      if (Number.isFinite(n) && n >= 1 && n <= 6) state.limits[el.dataset.key] = n;
    } else if (el.dataset.input === 'statement') project('p5').statement[el.dataset.key] = el.value;
    else return;
    save();
  });

  document.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target.id === 'req-input') {
      event.preventDefault();
      document.querySelector('[data-action="save-req"]')?.click();
    } else if (event.key === 'Escape' && event.target.id === 'req-input') {
      actions['cancel-req']();
    }
  });

  $('#edit-form').addEventListener('submit', event => {
    event.preventDefault();
    const h = highlight(event.currentTarget.dataset.id);
    const text = $('#edit-text').value.trim();
    if (h && text && text !== h.text) {
      h.text = text;
      h.check = recheckEdit(text, h);
      save();
      render();
      toast(h.check.state === 'bad' ? 'Saved, but a check failed. See the note under the highlight.' : 'Saved. Marked for your review.');
    }
    $('#edit-dialog').close();
  });

  window.addEventListener('hashchange', () => {
    render();
    $('#main h1')?.setAttribute('tabindex', '-1');
    $('#main h1')?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  });

  // ?as=reviewer opens the reviewer preview directly (handy for walkthroughs).
  const as = new URLSearchParams(location.search).get('as');
  if (as === 'reviewer' || as === 'student') state.role = as;
  render();
})();
