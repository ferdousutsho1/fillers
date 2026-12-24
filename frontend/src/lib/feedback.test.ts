import { describe, expect, it } from 'vitest';
import bug from '../../../.github/ISSUE_TEMPLATE/bug.yml?raw';
import feature from '../../../.github/ISSUE_TEMPLATE/feature.yml?raw';
import { issueLink, systemText } from './feedback';

const system = systemText({ version: '1.2.0', windows: 'Windows 11 Pro (build 26300)', graphics: 'RTX 5060 Ti' }, 'crisperwhisper');
const templates = { bug, feature };

describe('issueLink', () => {
  it('fills in the form', () => {
    const { url, copy } = issueLink({ kind: 'bug', title: ' Crash & burn #1 ', details: 'It says "no".\nThen 100% stops', system });
    const q = new URL(url).searchParams;
    expect(copy).toBeNull();
    expect(url).toMatch(/^https:\/\/github\.com\/ferdousutsho1\/fillers\/issues\/new\?/);
    expect([q.get('title'), q.get('details'), q.get('system')]).toEqual(['Crash & burn #1', 'It says "no".\nThen 100% stops', system]);
  });
  it('leaves the PC out of feature requests', () => {
    expect(issueLink({ kind: 'feature', title: 'a', details: 'b', system }).url).not.toContain('Windows');
  });
  it('asks to paste what a link cannot hold', () => {
    const details = 'ö'.repeat(1500);
    const { url, copy } = issueLink({ kind: 'bug', title: 'é'.repeat(100), details, system });
    expect(copy).toBe(details);
    expect(url.length).toBeLessThanOrEqual(1900);
  });
  it('uses the names in the GitHub forms', () => {
    for (const kind of ['bug', 'feature'] as const) {
      const { url } = issueLink({ kind, title: 't', details: 'd', system });
      for (const key of new URL(url).searchParams.keys()) {
        if (key !== 'template' && key !== 'title') expect(templates[kind]).toMatch(new RegExp(`id: ${key}\\r?\\n`));
      }
    }
  });
});
