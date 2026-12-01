import { expect, test } from 'vitest'
import { formatDate, formatMoney, fromMinor, toMinor } from './format'

test('formatMoney groups INR in lakhs and other currencies in thousands', () => {
  expect(formatMoney('118000.00', 'INR')).toBe('₹1,18,000.00')
  expect(formatMoney('7350.5', 'GBP')).toBe('£7,350.50')
  expect(formatMoney('4000', 'USD')).toBe('$4,000.00')
  expect(formatMoney('9200.00', 'EUR')).toBe('€9,200.00')
})

test('formatDate keeps the calendar date', () => {
  expect(formatDate('2026-09-19')).toBe('19 Sep 2026')
  expect(formatDate('2026-12-01')).toBe('1 Dec 2026')
})

test('minor units round-trip without float drift', () => {
  expect(toMinor('0.10') + toMinor('0.20')).toBe(30)
  expect(fromMinor(toMinor('53100.00') - toMinor('5000'))).toBe('48100.00')
  expect(toMinor('abc')).toBeNaN()
  expect(toMinor('-5')).toBeNaN()
})
