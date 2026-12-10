import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Lets the dev server answer when it is shared over a Tailscale tailnet (*.ts.net).
  server: { allowedHosts: ['.ts.net'] },
})
