import { useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import cursorIcon from '../assets/cursor.png'
import vscodeIcon from '../assets/vscode.png'
import { INSTALL, REPO, SKILLS } from '../lib/data'
import { AppIcon } from './Mascot'
import { ButtonLink, CopyButton, Reveal, buttonClass } from './ui'

const methods = [
  { label: 'Terminal', command: INSTALL, note: 'Installs the CLI and MCP server on Mac or Linux. Setup adds agent skills and a Codex rule if you use Codex.' },
  { label: 'Homebrew', command: 'brew install ognjenadzic28/tap/hush', note: 'Installs the CLI and MCP server. Run hush setup if you want agent skills.' },
  { label: 'With Voice', command: INSTALL + ' -s -- --voice', note: 'Adds the menu bar app and local English transcription on macOS 15 or later. Updating? Quit Hush Voice and move the old app aside first.' },
  { label: 'Skills', command: SKILLS, note: 'Choose which agents get the skill. Install the CLI first.' },
]

const server = { command: 'hush', args: ['mcp'] }
const cursor = 'cursor://anysphere.cursor-deeplink/mcp/install?name=hush&config=' +
  encodeURIComponent(btoa(JSON.stringify(server)))
const code = 'vscode:mcp/install?' + encodeURIComponent(JSON.stringify({ name: 'hush', type: 'stdio', ...server }))
const claude = REPO + '/releases/download/v0.9.2/hush-macos.mcpb'

export function Closing() {
  const [method, select] = useState(methods[0])
  const reduced = useReducedMotion()
  return (
    <section id="install" className="scroll-mt-16 px-(--inset) pt-[clamp(56px,7vw,110px)]">
      <Reveal className="flex flex-wrap items-center gap-7 max-sm:justify-between max-sm:gap-5">
        <AppIcon size={64} track />
        <h2 className="min-w-[min(280px,100%)] flex-1 text-display max-sm:order-last max-sm:basis-full">Your agent drives. You keep working.</h2>
        <ButtonLink variant="soft" href={REPO + '#install'}>Docs</ButtonLink>
      </Reveal>
      <div role="group" aria-label="Install method" className="mt-10 flex flex-wrap gap-x-5 gap-y-1 max-sm:gap-x-3 max-[370px]:grid max-[370px]:grid-cols-2">
        {methods.map(item => (
          <button key={item.label} aria-pressed={item === method} onClick={() => select(item)}
            className="relative min-h-11 text-body text-mute transition-colors hover:text-ink aria-pressed:text-ink max-sm:text-caption">
            {item.label}
            {item === method && <motion.span layoutId={reduced ? undefined : 'install-method'}
              transition={{ type: 'spring', stiffness: 480, damping: 39 }}
              className="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-accent" />}
          </button>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-3 rounded-[14px] bg-paper py-3.5 pl-5 pr-3.5 font-mono text-code max-sm:pl-3 max-sm:gap-2">
        <span className="select-none text-soft">$</span>
        <code key={method.label} className="min-w-0 flex-1 [overflow-wrap:anywhere]">{method.command}</code>
        <CopyButton key={method.command} text={method.command} className={buttonClass('dark') + ' shrink-0 font-sans'} />
      </div>
      <p aria-live="polite" className="mt-3 text-caption text-mute">{method.note}</p>
      <div className="mt-8 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
        <div>
          <p className="text-body">Connect your editor</p>
          <p className="mt-1 text-caption text-mute">Install the CLI, restart your editor, then choose it here to confirm the connection.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <ButtonLink variant="soft" className="gap-1.5 pl-3" href={cursor}>
            <img src={cursorIcon} alt="" width="26" height="26" />
            Cursor
          </ButtonLink>
          <ButtonLink variant="soft" className="gap-1.5 pl-3" href={code}>
            <img src={vscodeIcon} alt="" width="26" height="26" />
            VS Code
          </ButtonLink>
        </div>
      </div>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
        <div>
          <p className="text-body">Claude Desktop for Mac</p>
          <p className="mt-1 text-caption text-mute">Open the extension in Claude and confirm. It includes the server.</p>
        </div>
        <ButtonLink variant="soft" href={claude}>Download .mcpb</ButtonLink>
      </div>
    </section>
  )
}
