import React, { createContext, useContext, useState, useEffect, useMemo } from 'react';
import { getDepartmentTheme, buildDepartmentCssVars } from '../config/departmentThemes';
import { useTheme } from './ThemeContext';

const DepartmentThemeContext = createContext(null);

export const DepartmentThemeProvider = ({ department, children }) => {
  const { colorMode, isLight, isDark, setColorMode, toggleColorMode } = useTheme();
  const [selectedDepartment, setSelectedDepartment] = useState(department || '');

  useEffect(() => {
    if (department) {
      setSelectedDepartment(department);
    }
  }, [department]);

  const baseTheme = useMemo(
    () => getDepartmentTheme(selectedDepartment || department),
    [selectedDepartment, department]
  );

  const theme = useMemo(
    () => ({
      ...baseTheme,
      accent: colorMode === 'light' ? baseTheme.accent : (baseTheme.darkAccent || baseTheme.accent),
    }),
    [baseTheme, colorMode]
  );

  const palette = colorMode === 'light' ? theme.light : theme.dark;
  const cssVars = useMemo(() => buildDepartmentCssVars(baseTheme, colorMode), [baseTheme, colorMode]);

  return (
    <DepartmentThemeContext.Provider
      value={{
        theme,
        palette,
        colorMode,
        isLight,
        isDark,
        setColorMode,
        toggleColorMode,
        setDepartment: setSelectedDepartment,
        cssVars,
      }}
    >
      {children}
    </DepartmentThemeContext.Provider>
  );
};

export const useDepartmentTheme = () => {
  const ctx = useContext(DepartmentThemeContext);
  const globalTheme = useTheme();
  if (!ctx) {
    const fallback = getDepartmentTheme(null);
    const mode = globalTheme.colorMode || 'light';
    return {
      theme: {
        ...fallback,
        accent: mode === 'light' ? fallback.accent : (fallback.darkAccent || fallback.accent),
      },
      palette: mode === 'light' ? fallback.light : fallback.dark,
      colorMode: mode,
      isLight: mode === 'light',
      isDark: mode === 'dark',
      setColorMode: globalTheme.setColorMode,
      toggleColorMode: globalTheme.toggleColorMode,
      setDepartment: () => {},
      cssVars: buildDepartmentCssVars(fallback, mode),
    };
  }
  return ctx;
};
