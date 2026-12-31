import { expect, test } from 'vitest'

import { oneDecimal } from '../src/format'

test('average group count rounds half to even', () => {
  expect(oneDecimal(12.15)).toBe('12.2')
  expect(oneDecimal(11.25)).toBe('11.2')
})
