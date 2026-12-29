const englishMessages = {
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
  fleets: 'Fleets',
  fleet: 'Fleet',
  cars: 'Cars',
  addFleet: 'Add fleet',
  addCar: 'Add car',
  edit: 'Edit',
  save: 'Save',
  cancel: 'Cancel',
  name: 'Name',
  description: 'Description',
  make: 'Make',
  model: 'Model',
  colour: 'Colour',
  year: 'Year',
  vin: 'VIN',
  licensePlate: 'License plate',
  mileage: 'Mileage',
  usualName: 'Usual name',
  saved: 'Saved.',
  noFleets: 'No fleets yet.',
  noCars: 'No cars yet.',
  required: 'This field is required.',
};

const frenchValues = [
  'Open Car Fleet',
  'Tableau de bord',
  'Se connecter',
  'Connectez-vous pour gérer votre flotte.',
  'Chargement…',
  'Il n’y a encore rien à afficher.',
  'Impossible de charger cette page. Réessayez.',
  'Réessayer',
  'Thème',
  'Langue',
  'Clair',
  'Sombre',
  'Anglais',
  'Français',
  'Passer au contenu principal',
  'Flottes',
  'Flotte',
  'Véhicules',
  'Ajouter une flotte',
  'Ajouter un véhicule',
  'Modifier',
  'Enregistrer',
  'Annuler',
  'Nom',
  'Description',
  'Marque',
  'Modèle',
  'Couleur',
  'Année',
  'NIV',
  'Plaque',
  'Kilométrage',
  'Nom usuel',
  'Enregistré.',
  'Aucune flotte.',
  'Aucun véhicule.',
  'Ce champ est requis.',
];

const messages = {
  'en-CA': englishMessages,
  'fr-CA': Object.fromEntries(Object.keys(englishMessages).map((key, index) => [key, frenchValues[index]])),
};

export function normaliseLocale(value) {
  return value?.toLowerCase().startsWith('fr') ? 'fr-CA' : 'en-CA';
}

export function createTranslator(locale) {
  const selected = messages[normaliseLocale(locale)];
  return (key) => selected[key] || messages['en-CA'][key] || key;
}

export { messages };
