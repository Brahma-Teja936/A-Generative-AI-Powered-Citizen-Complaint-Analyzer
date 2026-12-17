import React, { createContext, useContext, useState, useEffect } from 'react';

const ThemeContext = createContext(null);

const THEME_STORAGE_KEY = 'civicai_theme_mode';
const LEGACY_DEPT_THEME_KEY = 'civicai_dept_color_mode';

const applyDocumentTheme = (mode) => {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  root.dataset.theme = mode;
  if (mode === 'dark') {
    root.classList.add('dark');
    root.classList.remove('light');
  } else {
    root.classList.add('light');
    root.classList.remove('dark');
  }
};

export const ThemeProvider = ({ children }) => {
  const [colorMode, setColorMode] = useState(() => {
    const saved =
      localStorage.getItem(THEME_STORAGE_KEY) ||
      localStorage.getItem(LEGACY_DEPT_THEME_KEY);
    const initial = saved === 'dark' || saved === 'light' ? saved : 'light';
    applyDocumentTheme(initial);
    return initial;
  });

  useEffect(() => {
    localStorage.setItem(THEME_STORAGE_KEY, colorMode);
    localStorage.setItem(LEGACY_DEPT_THEME_KEY, colorMode);
    applyDocumentTheme(colorMode);
  }, [colorMode]);

  const toggleColorMode = () => {
    setColorMode((prev) => (prev === 'dark' ? 'light' : 'dark'));
  };

  return (
    <ThemeContext.Provider
      value={{
        colorMode,
        isLight: colorMode === 'light',
        isDark: colorMode === 'dark',
        setColorMode,
        toggleColorMode,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = () => {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return {
      colorMode: 'light',
      isLight: true,
      isDark: false,
      setColorMode: () => {},
      toggleColorMode: () => {},
    };
  }
  return ctx;
};
