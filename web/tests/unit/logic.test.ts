import { readFileSync } from 'node:fs'
import { colorSchemeScript, format } from 'strata-react'
import { describe, expect, it } from 'vite-plus/test'
import type { ConceptDetail } from '../../src/api'
import { describeChoice, namesOf } from '../../src/screens/ConceptScreen'
import { orMissing, requestProblem, stateWord, statusWord } from '../../src/api'
import { detailOf, facetsOf, initialPictures, initialRequests, systemNearlyFull, systemStatus } from '../../src/mocks/fixtures'
import { picturePage, requestPage } from '../../src/mocks/handlers'
import { describeLibrary } from '../../src/screens/LibraryScreen'
import { describePicture } from '../../src/screens/PictureScreen'
import { describeDisk, homeDisk, ofSize } from '../../src/screens/SystemScreen'

describe('api helpers', () => {
  it("says what is wrong with a request's name or note, in the server's words, and nothing otherwise", () => {
    expect(requestProblem('name', 'cat')).toBeUndefined()
    expect(requestProblem('name', '  ')).toBe('Say what the picture should show.')
    expect(requestProblem('name', `  ${'x'.repeat(120)}  `)).toBeUndefined()
    expect(requestProblem('name', 'x'.repeat(121))).toBe('Use at most 120 characters for the name; this is 121.')
    expect(requestProblem('note', '')).toBeUndefined()
    expect(requestProblem('note', 'n'.repeat(301))).toBe('Use at most 300 characters for the note; this is 301.')
  })
})

describe('the words for states', () => {
  it("uses the app's words, and the server's own for one it does not know", () => {
    expect(statusWord('approved')).toBe('Approved')
    expect(statusWord('candidate')).toBe('Not approved')
    expect(statusWord('retired')).toBe('retired')
    expect(stateWord('open')).toBe('No picture yet')
    expect(stateWord('answered')).toBe('Answered')
    expect(stateWord('mystery')).toBe('mystery')
    expect(orMissing('  ')).toBeNull()
    expect(orMissing('pet')).toBe('pet')
  })
})

describe('the Library finding', () => {
  it('counts the pictures and those still to approve', () => {
    const facets = facetsOf(initialPictures)
    expect(describeLibrary(facets)).toBe(`${format.count(8, 'picture')} in the library. 1 still to approve.`)
    expect(describeLibrary(facetsOf(initialPictures.filter(p => p.status === 'approved')))).toMatch(/All are approved\.$/)
    expect(describeLibrary(facetsOf([]))).toMatch(/^The library is empty/)
  })

  it('counts by look, category and status, by name', () => {
    expect(facetsOf(initialPictures).looks).toEqual([
      { name: 'lucide', count: 1 },
      { name: 'noto', count: 7 },
    ])
  })
})

describe('the Picture finding', () => {
  it('says the decision, and when it was made', () => {
    const p = detailOf(initialPictures[0])
    expect(describePicture(p)).toBe('Approved: imported with the library, no decision made here yet.')
    expect(describePicture({ ...p, status: 'candidate', decided: '2026-12-20T12:00:00Z' })).toBe(
      `Not approved on ${format.dateTime('2026-12-20T12:00:00Z')}.`,
    )
  })
})

describe('the System finding', () => {
  it("reads the home folder's disk and names the threshold crossed", () => {
    expect(homeDisk(systemStatus)).toEqual({ size: 512e9, used: 512e9 - 210.4e9, free: 210.4e9 })
    expect(
      homeDisk({
        ...systemStatus,
        folders: [{ name: 'home', path: '/x', exists: false, free_bytes: null, total_bytes: null }],
      }),
    ).toBeUndefined()
    expect(ofSize(301.6e9, 512e9)).toBe(`${format.bytes(301.6e9, 'GB')} of ${format.bytes(512e9, 'GB')}`)
    expect(describeDisk(systemStatus)).toBe(`Everything is running. The data disk is 59% full, with ${format.bytes(210.4e9)} free.`)
    expect(describeDisk(systemNearlyFull)).toMatch(/^The data disk is 96% full, .* Free space before pictures stop saving\.$/)
    const filling = {
      ...systemStatus,
      folders: [{ name: 'home', path: '/x', exists: true, total_bytes: 100, free_bytes: 15 }],
    }
    expect(describeDisk(systemStatus, false)).toBe(
      `The server is not answering. When last read, the data disk was 59% full, with ${format.bytes(210.4e9)} free.`,
    )
    expect(describeDisk(filling)).toBe(`The data disk is 85% full, with ${format.bytes(15)} free. Nothing needs doing yet.`)
    const unread = { ...systemStatus, folders: [] }
    expect(describeDisk(unread)).toBe('Everything is running. The data disk could not be read.')
    expect(describeDisk(unread, false)).toBe('The server is not answering.')
  })
})

describe('the mock server', () => {
  const url = (q: string) => `http://x/api/pictures?${q}`

  it("pages the library after a cursor with the server's own next, as library.search does", () => {
    expect(picturePage(url('limit=3'), initialPictures)).toEqual({ items: initialPictures.slice(0, 3), next: '3', total: null })
    expect(picturePage(url('after=6&limit=3'), initialPictures)).toEqual({ items: initialPictures.slice(6), next: null, total: null })
  })

  it('narrows by words, status, look and category', () => {
    const names = (q: string) => picturePage(url(q), initialPictures).items.map(p => p.name)
    expect(names('q=ele')).toEqual(['elephant'])
    expect(names('status=candidate')).toEqual(['banana'])
    expect(names('look=lucide')).toEqual(['house'])
    expect(names('category=food-drink')).toEqual(['apple', 'banana'])
  })

  it('pages the requests newest first after the last id held', () => {
    const at = (q: string) => `http://x/api/requests?${q}`
    expect(requestPage(at('limit=2'), initialRequests)).toEqual({ items: initialRequests.slice(0, 2), next: '2', total: null })
    expect(requestPage(at('after=2'), initialRequests)).toEqual({ items: initialRequests.slice(2), next: null, total: null })
  })
})

describe('index.html', () => {
  it('inlines the colour-scheme script ThemeProvider expects, so a dark page does not flash light', () => {
    const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
    expect(html).toContain(`<script>${colorSchemeScript()}</script>`)
  })
})

describe('namesOf', () => {
  it('lists the merged names, then the everyday words', () => {
    expect(namesOf({ also: ['cell phone'], words: ['phone'] } as unknown as ConceptDetail)).toBe('also called cell phone, phone')
    expect(namesOf({ also: [], words: [] } as unknown as ConceptDetail)).toBe('')
  })
})

describe('describeChoice', () => {
  it('says when a concept has no pictures', () => {
    expect(describeChoice({ pictures: [] } as unknown as ConceptDetail)).toBe('No pictures yet.')
  })
})
