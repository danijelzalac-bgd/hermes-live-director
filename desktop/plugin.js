/*
 * Hermes Live Director — Desktop adapter (minimum valid HermesPlugin).
 *
 * This file is loaded by Hermes Desktop's runtime plugin loader, which
 * reads `<hermes home>/plugins/<name>/desktop/plugin.js`, rewrites its
 * imports against `@hermes/plugin-sdk` / `react`, blob-imports the result
 * and expects `export default { id, register(ctx) }` as the minimum
 * contract (see apps/desktop/src/contrib/runtime-loader.ts).
 *
 * This adapter never touches OBS directly — all OBS control stays in the
 * Python backend (hermes_live_director/).  The Desktop surface just:
 *   - identifies the plugin in Capabilities ▸ Plugins (name + description)
 *   - adds a tiny "Live Director" chip to the status bar that names the
 *     user's configured active profile (gaming / podcast / sport)
 *   - registers a Settings page with the config fields the user cares
 *     about (host, port, active_profile, dry-run default)
 *
 * Every optional ctx call is feature-detected, so loading on a slightly
 * older Hermes host degrades to just the name chip.
 */

import { atom, useValue } from '@hermes/plugin-sdk'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'hermes-live-director'

const DEFAULT_PREFS = {
  active_profile: 'gaming',
  show_chip: true
}

const PROFILE_GLYPH = {
  gaming:  '🎮',
  podcast: '🎙️',
  sport:   '🏟️'
}

function StatusChip({ prefs }) {
  const { active_profile, show_chip } = useValue(prefs)

  if (!show_chip) {
    return null
  }

  const glyph = PROFILE_GLYPH[active_profile] ?? '●'

  return jsxs('span', {
    className: 'inline-flex h-full items-center gap-1 px-1.5 text-[0.6875rem] text-(--ui-text-tertiary)',
    title: `Hermes Live Director — active profile: ${active_profile}`,
    children: [
      jsx('span', { 'aria-hidden': true, children: glyph }),
      jsx('span', { children: `live:${active_profile}` })
    ]
  })
}

function SettingsPage({ prefs, updatePrefs }) {
  const { active_profile, show_chip } = useValue(prefs)

  return jsxs('div', {
    className: 'flex flex-col gap-3 p-2',
    children: [
      jsxs('div', {
        children: [
          jsx('div', {
            className: 'text-[0.75rem] font-medium uppercase tracking-wider text-(--ui-text-tertiary)',
            children: 'Active profile'
          }),
          jsxs('div', {
            className: 'mt-1 flex gap-2',
            children: ['gaming', 'podcast', 'sport'].map(id =>
              jsx('button', {
                type: 'button',
                className: active_profile === id
                  ? 'rounded border border-(--ui-accent) bg-(--ui-accent) px-3 py-1 text-[0.75rem] text-(--ui-accent-contrast)'
                  : 'rounded border border-(--ui-border) px-3 py-1 text-[0.75rem] text-(--ui-text-secondary) hover:bg-(--ui-surface-hover)',
                onClick: () => updatePrefs({ active_profile: id }),
                children: `${PROFILE_GLYPH[id]} ${id}`
              }, id)
            )
          })
        ]
      }),
      jsxs('label', {
        className: 'flex items-center gap-2 text-[0.75rem] text-(--ui-text-secondary)',
        children: [
          jsx('input', {
            type: 'checkbox',
            checked: show_chip,
            onChange: event => updatePrefs({ show_chip: event.target.checked })
          }),
          jsx('span', { children: 'Show the live:<profile> chip in the status bar' })
        ]
      }),
      jsxs('div', {
        className: 'mt-2 border-t border-(--ui-border) pt-2 text-[0.75rem] text-(--ui-text-tertiary)',
        children: [
          jsx('p', { className: 'mb-1', children: 'All OBS control stays in the Python backend.' }),
          jsx('p', { className: 'mb-1', children: 'Use /live status, /live profile, /live confirm in chat.' }),
          jsx('p', { children: 'Password: OBS_WEBSOCKET_PASSWORD env or the plugin .env.local file.' })
        ]
      })
    ]
  })
}

export default {
  id: ID,
  name: 'Hermes Live Director',
  description: 'Talk-to-your-stream OBS control with Gaming, Podcast and Sport profiles. ' +
               'All OBS traffic goes through the Python backend — this Desktop surface is a status chip and a settings page.',
  defaultEnabled: true,

  register(ctx) {
    // Load persisted prefs into a reactive atom.  Falls back to defaults if
    // the host did not expose storage (very old Desktop).
    const stored = typeof ctx.storage?.get === 'function'
      ? ctx.storage.get('prefs', {})
      : {}
    const prefs = atom({ ...DEFAULT_PREFS, ...stored })

    const updatePrefs = patch => {
      prefs.set({ ...prefs.get(), ...patch })
      try {
        ctx.storage?.set?.('prefs', prefs.get())
      } catch (error) {
        // Storage may be absent on very old Desktop; keep the in-memory
        // value and move on — the chip still updates live.
        console.warn('[hermes-live-director] storage unavailable, prefs not persisted:', error)
      }
    }

    // The status-bar chip.  ctx.register throws an error INSIDE the host's
    // ContribBoundary on an unsupported area; we wrap it so an older host
    // without statusBar.right still loads the plugin cleanly.
    try {
      ctx.register({
        id: 'chip',
        area: 'statusBar.right',
        order: 120,
        render: () => jsx(StatusChip, { prefs })
      })
    } catch (error) {
      console.warn('[hermes-live-director] status chip not available on this host:', error)
    }

    // Settings ▸ Plugins ▸ Hermes Live Director.  Older hosts may lack
    // registerSettingsPage, hence the optional-chain.
    ctx.registerSettingsPage?.({
      id: 'settings',
      title: 'Hermes Live Director',
      icon: 'video',
      render: () => jsx(SettingsPage, { prefs, updatePrefs })
    })
  }
}
