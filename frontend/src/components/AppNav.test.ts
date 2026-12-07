import { describe, it, expect } from 'vitest'
import { mountWithI18n } from '../tests/i18n'
import AppNav from './AppNav.vue'

describe('AppNav.vue', () => {
  it('renders the DB admin link in the right-hand nav group', () => {
    const wrapper = mountWithI18n(AppNav)
    const right = wrapper.find('.nav-right')

    expect(wrapper.find('.nav-links [to="/db-admin"]').exists()).toBe(false)
    expect(right.find('[to="/db-admin"]').exists()).toBe(true)
  })

  it('orders the right-hand links as DB admin, logs, settings', () => {
    const wrapper = mountWithI18n(AppNav)
    const links = wrapper.findAll('.nav-right > *')

    expect(links.map((link) => link.attributes('to'))).toEqual([
      '/db-admin',
      '/logs',
      '/settings',
    ])
  })
})
