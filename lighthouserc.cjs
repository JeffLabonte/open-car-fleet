module.exports = {
  ci: {
    collect: {
      startServerCommand: 'poetry run python src/manage.py runserver 127.0.0.1:8000 --noreload',
      startServerReadyPattern: 'Starting development server at',
      url: ['http://127.0.0.1:8000/login/'],
      numberOfRuns: 1,
      settings: {
        chromeFlags: ['--no-sandbox', '--disable-dev-shm-usage'],
      },
      budgets: ['./lighthouse-budget.json'],
    },
    assert: {
      assertions: {
        'categories:performance': ['error', { minScore: 0.75 }],
        'largest-contentful-paint': ['error', { maxNumericValue: 2500 }],
        'cumulative-layout-shift': ['error', { maxNumericValue: 0.1 }],
        'interactive': ['error', { maxNumericValue: 3500 }],
      },
    },
    upload: {
      target: 'filesystem',
      outputDir: './.lighthouseci',
    },
  },
};
