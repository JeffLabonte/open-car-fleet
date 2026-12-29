import js from '@eslint/js';
import globals from 'globals';

export default [
  {
    ignores: ['src/shop/static/shop/js/vendor/**'],
  },
  {
    files: ['src/shop/static/shop/js/**/*.js', 'web/src/**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: globals.browser,
      parserOptions: {
        ecmaFeatures: { jsx: true },
      },
    },
    rules: js.configs.recommended.rules,
  },
];
