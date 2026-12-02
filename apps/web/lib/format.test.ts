import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { date, instant, label, money } from './format.ts';

// ---------------------------------------------------------------------------------------------------------
// Characterization of the four formatters moved from lib/api.ts (NFR-13). These pin the behavior the
// application already had. Expected strings were worked out by hand from the rules (Indian grouping puts a
// comma after the last three digits and then after every two; Asia/Kolkata is UTC+05:30 all year).
// ---------------------------------------------------------------------------------------------------------

// ICU may use a no-break space before "am"/"pm" in other Node builds, so compare with spaces normalized.
const tidy = (text: string) => text.replace(/\s+/g, ' ');

describe('money (characterization)', () => {
  test('returns the dash for missing, empty and unparseable input', () => {
    for (const value of [null, undefined, '', 'abc', '1,000', '12.', '.5', 'NaN', '1e3', true, {}, NaN, Infinity]) {
      assert.equal(money(value), '—', `money(${String(value)})`);
    }
  });

  test('keeps zero and small amounts without grouping', () => {
    assert.equal(money(0), '₹0');
    assert.equal(money('0'), '₹0');
    assert.equal(money('7'), '₹7');
    assert.equal(money('999'), '₹999');
  });

  test('groups digits the Indian way (last three, then pairs)', () => {
    assert.equal(money('1000'), '₹1,000');
    assert.equal(money('12345'), '₹12,345');
    assert.equal(money('100000'), '₹1,00,000');
    assert.equal(money('9876543210'), '₹9,87,65,43,210');
    assert.equal(money('500000000'), '₹50,00,00,000');
    assert.equal(money(500000000), '₹50,00,00,000');
  });

  test('groups amounts beyond Number precision without losing digits', () => {
    assert.equal(money('1234567890123456789012'), '₹1,23,45,67,89,01,23,45,67,89,012');
  });

  test('puts the minus sign before the rupee sign', () => {
    assert.equal(money('-1234567.8'), '-₹12,34,567.8');
    assert.equal(money('-500'), '-₹500');
    assert.equal(money('-100000'), '-₹1,00,000');
  });

  test('trims trailing zeros in the fraction', () => {
    assert.equal(money('1.50'), '₹1.5');
    assert.equal(money('1.5'), '₹1.5');
    assert.equal(money('2.00'), '₹2');
    assert.equal(money('2.0'), '₹2');
    assert.equal(money('0.10'), '₹0.1');
    assert.equal(money('500000000.00'), '₹50,00,00,000');
    assert.equal(money('1234.56'), '₹1,234.56');
  });

  test('truncates (does not round) three or more decimals to two', () => {
    assert.equal(money('1.999'), '₹1.99');
    assert.equal(money('0.019'), '₹0.01');
    assert.equal(money('3.14159'), '₹3.14');
    assert.equal(money('1.005'), '₹1');
  });
});

describe('label (characterization)', () => {
  test('returns the dash for null and undefined only', () => {
    assert.equal(label(null), '—');
    assert.equal(label(undefined), '—');
    assert.equal(label(''), '');
  });

  test('turns snake_case into title case words', () => {
    assert.equal(label('snake_case_value'), 'Snake Case Value');
    assert.equal(label('tender_open'), 'Tender Open');
    assert.equal(label('changes_requested'), 'Changes Requested');
  });

  test('capitalizes each word and leaves existing capitals alone', () => {
    assert.equal(label('already Title'), 'Already Title');
    assert.equal(label('hello world'), 'Hello World');
    assert.equal(label('UNDER_REVIEW'), 'UNDER REVIEW');
    assert.equal(label('ACTIVE'), 'ACTIVE');
  });

  test('stringifies non-string input', () => {
    assert.equal(label(123), '123');
    assert.equal(label(true), 'True');
  });
});

describe('date (characterization)', () => {
  test('returns the dash for empty input', () => {
    for (const value of [null, undefined, '', 0, false]) {
      assert.equal(date(value), '—', `date(${String(value)})`);
    }
  });

  test('returns unparseable text unchanged', () => {
    assert.equal(date('garbage'), 'garbage');
    assert.equal(date('to be decided'), 'to be decided');
  });

  test('formats a date-only ISO string as the same calendar day', () => {
    assert.equal(date('2026-10-16'), '16 Oct 2026');
    assert.equal(date('2026-01-01'), '01 Jan 2026');
    assert.equal(date('2026-12-31'), '31 Dec 2026');
  });

  test('uses a two-digit day', () => {
    assert.equal(date('2026-06-03'), '03 Jun 2026');
  });

  test('shows the Asia/Kolkata day: a late UTC instant is already the next IST day', () => {
    // 20:00 UTC on 15 Oct is 01:30 IST on 16 Oct.
    assert.equal(date('2026-10-15T20:00:00Z'), '16 Oct 2026');
    // 18:29:59 UTC is 23:59:59 IST, still 15 Oct; one second later it is 16 Oct.
    assert.equal(date('2026-10-15T18:29:59Z'), '15 Oct 2026');
    assert.equal(date('2026-10-15T18:30:00Z'), '16 Oct 2026');
    // The year rolls over in IST first.
    assert.equal(date('2026-12-31T20:00:00Z'), '01 Jan 2027');
  });

  test('honours an explicit offset', () => {
    assert.equal(date('2026-10-16T00:00:00+05:30'), '16 Oct 2026');
  });

  test('accepts a Date object', () => {
    assert.equal(date(new Date(Date.UTC(2026, 9, 15, 20, 0))), '16 Oct 2026');
  });
});

describe('instant (characterization)', () => {
  test('returns the dash for empty input and unparseable text unchanged', () => {
    for (const value of [null, undefined, '', 0]) assert.equal(instant(value), '—');
    assert.equal(instant('garbage'), 'garbage');
  });

  test('shows IST wall-clock time with an IST suffix', () => {
    assert.equal(tidy(instant('2026-10-15T20:00:00Z')), '16 Oct 2026, 01:30 am IST');
    assert.equal(tidy(instant('2026-10-16T00:00:00+05:30')), '16 Oct 2026, 12:00 am IST');
  });

  test('moves to the next IST calendar day exactly at 18:30 UTC', () => {
    assert.equal(tidy(instant('2026-10-15T18:29:59Z')), '15 Oct 2026, 11:59 pm IST');
    assert.equal(tidy(instant('2026-10-15T18:30:00Z')), '16 Oct 2026, 12:00 am IST');
  });

  test('treats a date-only string as midnight UTC, which is 05:30 IST', () => {
    assert.equal(tidy(instant('2026-10-16')), '16 Oct 2026, 05:30 am IST');
  });

  test('uses a 12-hour clock', () => {
    assert.equal(tidy(instant('2026-10-15T09:15:00Z')), '15 Oct 2026, 02:45 pm IST');
  });
});
