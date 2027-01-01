import { build } from 'vite'
import config from './vite.settings.mjs'

// Load the settings directly without a second esbuild pass for the config file.
await build({ ...config, configFile: false })
