// ESLint for the web app: JavaScript's recommended rules plus React's hooks
// rules (hooks called in the right order, effect dependencies listed).
import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'

export default defineConfig([
  globalIgnores(['dist', 'public/foliate']),
  {
    files: ['**/*.{js,jsx}'],
    extends: [js.configs.recommended, reactHooks.configs.flat.recommended],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser },
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      // JSX uses components through <Name />, which this rule can't see without
      // the React plugin; names starting with a capital letter count as used.
      'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]', argsIgnorePattern: '^_' }],
      // Rules written for the React Compiler. Bookend doesn't use the compiler,
      // and the places these flag work as they are; changing them changes how
      // pages load, so they show as warnings to tidy up later, not failures.
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/refs': 'warn',
      'react-hooks/immutability': 'warn',
    },
  },
  {
    files: ['**/*.test.{js,jsx}', 'src/test-setup.js'],
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
  },
  {
    files: ['vite.config.js', 'scripts/**/*.js'],
    languageOptions: { globals: { ...globals.node } },
  },
])
