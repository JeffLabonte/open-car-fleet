export const themes = ['light', 'dark'];

export function normaliseTheme(value) {
  return themes.includes(value) ? value : 'light';
}

export function applyTheme(theme) {
  const selected = normaliseTheme(theme);
  document.documentElement.dataset.theme = selected;
  localStorage.setItem('theme', selected);
  return selected;
}

export function loadTheme() {
  return normaliseTheme(localStorage.getItem('theme'));
}
