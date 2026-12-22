import { safeNext } from '@/auth/Guards';
import { fmtBytes, fmtDate, fmtMs, ruleLabel, shortHash } from './format';

describe('format helpers', () => {
  it('formats dates without shifting the day', () => {
    expect(fmtDate('2025-06-30')).toBe('30 Jun 2025');
    expect(fmtDate(null)).toBe('unknown');
  });
  it('formats durations, sizes and hashes', () => {
    expect(fmtMs(742)).toBe('742 ms');
    expect(fmtMs(1500)).toBe('1.5 s');
    expect(fmtBytes(2048)).toBe('2 KB');
    expect(shortHash('abcdef0123456789')).toBe('abcdef0123');
  });
  it('turns rule codes into words', () => {
    expect(ruleLabel('effective_date')).toBe('Latest effective date');
    expect(ruleLabel('something_new')).toBe('something new');
  });
});

describe('safeNext', () => {
  it('only lets the demo link go to a path inside the app', () => {
    expect(safeNext('/questions/Q-1', '/')).toBe('/questions/Q-1');
    expect(safeNext('//evil.example', '/')).toBe('/');
    expect(safeNext('https://evil.example', '/')).toBe('/');
    expect(safeNext('javascript:alert(1)', '/')).toBe('/');
    expect(safeNext(null, '/admin')).toBe('/admin');
  });
});
