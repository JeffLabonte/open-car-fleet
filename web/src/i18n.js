const messages = {
  'en-CA': {
    appName: 'Open Car Fleet',
    dashboard: 'Dashboard',
    signIn: 'Sign in',
    signInRequired: 'Sign in to manage your fleet.',
    loading: 'Loading…',
    empty: 'There is nothing to show yet.',
    unavailable: 'We could not load this page. Try again.',
    retry: 'Try again',
    theme: 'Theme',
    language: 'Language',
    light: 'Light',
    dark: 'Dark',
    english: 'English',
    french: 'French',
    skip: 'Skip to main content',
  },
  'fr-CA': {
    appName: 'Open Car Fleet',
    dashboard: 'Tableau de bord',
    signIn: 'Se connecter',
    signInRequired: 'Connectez-vous pour gérer votre flotte.',
    loading: 'Chargement…',
    empty: 'Il n’y a encore rien à afficher.',
    unavailable: 'Impossible de charger cette page. Réessayez.',
    retry: 'Réessayer',
    theme: 'Thème',
    language: 'Langue',
    light: 'Clair',
    dark: 'Sombre',
    english: 'Anglais',
    french: 'Français',
    skip: 'Passer au contenu principal',
  },
};

export function normaliseLocale(value) {
  return value?.toLowerCase().startsWith('fr') ? 'fr-CA' : 'en-CA';
}

export function createTranslator(locale) {
  const selected = messages[normaliseLocale(locale)];
  return (key) => selected[key] || messages['en-CA'][key] || key;
}

export { messages };
