// The homepage (/) is the standalone river scene in home/index.html. After the
// Vite build, the app's own page moves to spa.html (vercel.json sends /app,
// /try, /login, /explore there) and the river scene becomes dist/index.html.
import { copyFileSync, renameSync } from 'node:fs'

renameSync('dist/index.html', 'dist/spa.html')
copyFileSync('home/index.html', 'dist/index.html')
console.log('homepage: dist/index.html = home/index.html, app = dist/spa.html')
