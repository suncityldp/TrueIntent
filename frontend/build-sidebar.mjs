// Package the same Xhs workbench for Manifest V3 without remote scripts or eval.
import {build} from 'vite'
import {fileURLToPath} from 'node:url'
const here = path => fileURLToPath(new URL(path, import.meta.url))
await build({
  root: here('./'), base: './', configFile: false, publicDir:false,
  build: {
    outDir: here('../extensions/chrome-sidebar/xhs-ui'),
    emptyOutDir: false,
    rollupOptions: {
      input: here('./xhs-sidebar.html'),
      output: {entryFileNames: 'notes.js', assetFileNames:'[name][extname]'}
    }
  }
})
